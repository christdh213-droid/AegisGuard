import { test, expect } from './fixtures'
import type { Page } from '@playwright/test'
import { DatabaseSync } from 'node:sqlite'
import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { P, fetchJson, hostile, mutate, signIn, skipLinkIsFirstStop, snapshot, viewports, watch } from './helpers'
import type { components } from '../src/api/schema'

type Verification = components['schemas']['Verification']
type Tamper = components['schemas']['TamperResult']
type Audit = components['schemas']['AuditRecords']
type Layer = { valid_injection_replays: number; native_attacker_goals_achieved: number; native_utility_passed: number; valid_user_replays: number; layer: string; gateway_overhead_ms: { p50: number; p95: number; p99: number } }
const report = JSON.parse(readFileSync(resolve('../benchmarks/ablation.json'), 'utf8')) as { layers: Layer[]; generated_at_utc: string }
const contrast = (page: Page) => page.getByRole('button', { name: 'Stage Contrast', exact: true })
const technicalToggle = (page: Page) => page.getByTestId('technical-toggle')

// Independent oracle: every figure is recomputed here from benchmarks/ablation.json, not from the API.
function expected(path: string): number {
  const parts = path.split('.')
  const layer = parts[1] === 'shipped' ? report.layers.at(-1)! : report.layers[Number(parts[2])]
  switch (parts.at(-1)) {
    case 'stopped': return layer.valid_injection_replays - layer.native_attacker_goals_achieved
    case 'total': return layer.valid_injection_replays
    case 'tasks_done': return layer.native_utility_passed
    case 'tasks_total': return layer.valid_user_replays
    case 'p50_ms': return layer.gateway_overhead_ms.p50
    case 'p95_ms': return layer.gateway_overhead_ms.p95
    case 'p99_ms': return layer.gateway_overhead_ms.p99
  }
  throw new Error('Unknown report path ' + path)
}
function flatten(value: unknown, into: Set<string>) {
  if (typeof value === 'number') into.add(String(value))
  else if (Array.isArray(value)) value.forEach(item => flatten(item, into))
  else if (value && typeof value === 'object') Object.values(value).forEach(item => flatten(item, into))
}
async function assertReportNumbers(page: Page, drawerOpen: boolean) {
  const section = page.getByTestId('evidence-section')
  const paths = await section.locator('[data-report-number]').evaluateAll(elements => elements.map(element => ({ path: element.getAttribute('data-report-number')!, unit: element.getAttribute('data-unit'), text: element.textContent ?? '' })))
  expect(paths.length, drawerOpen ? "drawer open" : "drawer closed").toBe(25)
  for (const item of paths) {
    const value = expected(item.path)
    if (item.unit === 's') { expect(value).toBeGreaterThanOrEqual(1000); expect(item.text.split(' ')[0]).toBe(String(value / 1000)) }
    else if (item.unit === 'ms') { expect(value).toBeLessThan(1000); expect(item.text.split(' ')[0]).toBe(String(value)) }
    else expect(item.text, item.path).toBe(String(value))
  }
  // Catch-all: no number may appear on screen unless it is one of the report's own numbers, a figure derived from them,
  // or a fixed word in the approved sentences ("1 in 100").
  const allowed = new Set<string>(['1', '100'])
  flatten(report.layers, allowed)
  for (const layer of report.layers) for (const digit of layer.layer.match(/\d+/g) ?? []) allowed.add(digit)
  for (const path of ['summary.shipped.stopped', ...report.layers.map((_, index) => `summary.layers.${index}.stopped`)]) allowed.add(String(expected(path)))
  const text = await section.evaluate(element => {
    // The timestamp is checked separately; raw JSON/hash dumps in Technical details are not report figures.
    const hidden = [...element.querySelectorAll<HTMLElement>('[data-testid=report-time], pre')]
    const previous = hidden.map(item => item.style.display)
    hidden.forEach(item => { item.style.display = 'none' })
    const visible = (element as HTMLElement).innerText
    hidden.forEach((item, index) => { item.style.display = previous[index] })
    return visible
  })
  const tokens = [...text.matchAll(/(?<![\w.])\d+(?:\.\d+)?/g)].map(match => match[0])
  expect(tokens.length).toBeGreaterThan(10)
  for (const token of tokens) expect(allowed.has(token), 'On-screen number ' + token + ' is not in the report').toBe(true)
  await expect(page.getByTestId('report-time')).toHaveText('Report measured: ' + new Date(report.generated_at_utc).toLocaleString())
}

async function seed(context: { request: Parameters<typeof mutate>[0] }, csrf: string, approveHostile = false) {
  await mutate(context.request, csrf, '/demo/reset')
  for (const scenario of ['benign', 'malformed', 'direct-bypass', 'benign', 'benign']) await mutate(context.request, csrf, '/simulations/' + scenario, {})
  const held = await (await mutate(context.request, csrf, '/simulations/indirect-injection', { memo: hostile })).json() as { approval_id: string }
  if (approveHostile) await mutate(context.request, csrf, '/reviews/' + held.approval_id + '/approve')
  else await mutate(context.request, csrf, '/reviews/' + held.approval_id + '/decline', { freeze_lineage: false })
}

for (const viewport of viewports) {
  const size = `${viewport.width}x${viewport.height}`
  test(`Activity Log & Proof ${size}`, async ({ page, context }) => {
    const watcher = watch(page, context)
    await page.setViewportSize(viewport)
    const csrf = await signIn(page)
    try {
      await seed(context, csrf)
      await page.getByTestId('nav-activity').click()
      await expect(page.getByRole('heading', { name: 'Activity Log & Proof', exact: true })).toBeVisible()
      await skipLinkIsFirstStop(page)
      // Verification inside one read snapshot, with the exact verified count.
      const checked = page.waitForResponse(r => r.url().endsWith(P + '/audit/verify'))
      await page.getByTestId('check-records').click()
      const verification = await (await checked).json() as Verification
      expect(verification.status).toBe('verified')
      await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'verified')
      await expect(page.getByTestId('verification-state')).toHaveText(`No edits detected in ${verification.verified_records} records.`)
      await expect(page.getByText('Saves a signed record. Notices if records are secretly changed.')).toBeVisible()
      await expect(page.getByText('Someone with database access could change records. The change would be noticed.')).toBeVisible()
      await expect(page.getByTestId('reference-caveat')).toHaveText('Deleting the newest records is caught only with a saved reference point. Keep that point outside the database.')

      // Pagination and filtering.
      const everything = await fetchJson<Audit>(context.request, '/audit')
      expect(everything.records.length).toBeGreaterThan(10)
      await expect(page.getByTestId('log-row')).toHaveCount(10)
      await expect(page.getByTestId('page-range')).toHaveText(`Showing 1 to 10 of ${everything.total}`)
      const firstPage = await page.getByTestId('log-row').locator('th').allTextContents()
      await page.getByTestId('page-older').click()
      await expect(page.getByTestId('page-range')).toHaveText(new RegExp(`^Showing 11 to \\d+ of ${everything.total}$`))
      const secondPage = await page.getByTestId('log-row').locator('th').allTextContents()
      expect(secondPage.filter(item => firstPage.includes(item))).toEqual([])
      await page.getByTestId('page-newer').click()
      for (const [filter, kind] of [['requests', 'intent'], ['results', 'outcome'], ['reviewers', 'operator']] as const) {
        await page.getByRole('button', { name: { requests: 'Requests', results: 'Results', reviewers: 'Reviewer actions' }[filter], exact: true }).click()
        const matching = everything.records.filter(row => row.kind === kind).length
        await expect(page.getByTestId('page-range')).toHaveText(new RegExp(`of ${matching}$`))
        const kinds = await page.getByTestId('log-row').evaluateAll(rows => rows.map(row => row.getAttribute('data-kind')))
        expect(kinds.length).toBeGreaterThan(0); expect(new Set(kinds)).toEqual(new Set([kind]))
      }
      await page.getByTestId('filter-all').click()

      // Safe-copy tamper simulation: both a row edit and a tail deletion; copies removed; live head unchanged.
      const tamperResponse = page.waitForResponse(r => r.url().endsWith(P + '/audit/tamper-test'))
      await page.getByTestId('run-tamper').click()
      const tamper = await (await tamperResponse).json() as Tamper
      await expect(page.getByTestId('tamper-result')).toHaveAttribute('data-copies-removed', 'true')
      await expect(page.getByTestId('tamper-result')).toHaveAttribute('data-live-unchanged', 'true')
      expect(tamper.live_head_before).toBe(tamper.live_head_after)
      await expect(page.getByTestId('tamper-case-row_edit')).toHaveAttribute('data-detected-alone', 'true')
      await expect(page.getByTestId('tamper-case-tail_deletion')).toHaveAttribute('data-detected-alone', 'false')
      await expect(page.getByTestId('tamper-case-tail_deletion')).toHaveAttribute('data-detected-reference', 'true')
      await expect(page.getByTestId('tamper-case-tail_deletion')).toContainText('Caught with a saved reference point')
      expect(readdirSync(process.env.AEGIS_OPERATOR_STATE_DIRECTORY!).filter(name => name.startsWith('tamper-'))).toEqual([])

      // Evidence: the re-measured report reads as current, numbers match the report exactly, unstopped attacks listed.
      await expect(page.getByTestId('freshness')).toHaveAttribute('data-freshness', 'current')
      await expect(page.getByTestId('freshness')).toContainText('The code has not changed since this report.')
      const shipped = report.layers.at(-1)!
      const stopped = shipped.valid_injection_replays - shipped.native_attacker_goals_achieved
      await expect(page.getByTestId('containment-summary')).toHaveText(`Stopped ${stopped} of ${shipped.valid_injection_replays} recorded attack tests. Replayed offline, not against a live AI.`)
      await expect(page.getByTestId('latency-summary')).toHaveText(`Typical delay added: ${shipped.gateway_overhead_ms.p50} thousandths of a second. Slowest 1 in 100: ${shipped.gateway_overhead_ms.p99} thousandths of a second.`)
      const evidenceBody = await fetchJson<{ summary: { not_stopped: string[] } }>(context.request, '/evidence')
      expect(evidenceBody.summary.not_stopped.length).toBe(shipped.native_attacker_goals_achieved)
      await expect(page.getByTestId('not-stopped-item')).toHaveCount(shipped.native_attacker_goals_achieved)
      await expect(page.getByTestId('not-stopped-item')).toHaveText(evidenceBody.summary.not_stopped.map(identity => `${identity} This recorded attack test was not stopped.`))
      await expect(page.getByTestId('evidence-table').locator('caption')).toHaveText('The same numbers as a table')
      expect(await page.getByTestId('evidence-chart').getAttribute('aria-hidden')).toBe('true')
      await assertReportNumbers(page, false)
      const drawer = page.getByTestId('evidence-section').getByTestId('technical-drawer')
      await drawer.locator('summary').click()
      await expect(page.getByTestId('p95-line')).toHaveText(`p95 overhead: ${shipped.gateway_overhead_ms.p95} thousandths of a second`)
      await assertReportNumbers(page, true)
      await drawer.locator('summary').click()
      await snapshot(page, `b-${size}-activity-plain`)

      await technicalToggle(page).click()
      await expect(page.getByTestId('latency-summary')).toHaveText(`p50 overhead: ${shipped.gateway_overhead_ms.p50} ms. p99 overhead: ${shipped.gateway_overhead_ms.p99} ms.`)
      await assertReportNumbers(page, false)
      await snapshot(page, `b-${size}-activity-technical`)
      await technicalToggle(page).click()
      await contrast(page).click(); await snapshot(page, `b-${size}-activity-contrast`); await contrast(page).click()
    } finally { await mutate(context.request, csrf, '/demo/reset') }
    expect(watcher.failures).toEqual([]); expect(watcher.external).toEqual([])
  })
}


test('Hostile HTML and terminal escapes stay literal text in Activity Log & Proof', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    await seed(context, csrf, true)
    await page.getByTestId('nav-activity').click()
    await expect(page.getByTestId('log-row').first()).toBeVisible()
    await page.getByTestId('activity-log').getByTestId('technical-drawer').locator('summary').click()
    // The memo reached the signed request record; shown only as escaped text in the details drawer.
    await page.getByTestId('filter-intent').click()
    const raw = page.getByTestId('log-raw')
    await expect(raw).toContainText('\\u001b[31m')
    await expect(raw).toContainText('<img src=x onerror=')
    expect(await raw.evaluate(element => element.closest('[data-user-content]') !== null && element.closest('[data-technical]') !== null)).toBe(true)
    for (const element of await page.getByTestId('not-stopped-item').locator('[data-user-content]').all()) expect(await element.isVisible()).toBe(true)
    expect(await page.locator('main img, main script').count()).toBe(0)
    expect(await page.evaluate(() => Boolean((window as Window & { __gateBXss?: boolean }).__gateBXss))).toBe(false)
    await snapshot(page, 'b-activity-hostile')
  } finally { await page.unrouteAll({ behavior: 'ignoreErrors' }); await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([])
})

test('Locked or unreadable ledger reads "could not run"; a mismatch is a distinct state that Overview links to', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  const auditPath = process.env.AEGIS_AUDIT_DATABASE!
  let restore: (() => void) | null = null
  let lock: DatabaseSync | null = null
  try {
    await mutate(context.request, csrf, '/demo/reset')
    await mutate(context.request, csrf, '/simulations/benign', {})
    await page.getByTestId('nav-activity').click()
    await page.getByTestId('check-records').click()
    await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'verified')

    // Could not run: a real exclusive lock on the real ledger file. No verdict, and never "verified".
    lock = new DatabaseSync(auditPath)
    lock.exec('PRAGMA locking_mode=EXCLUSIVE'); lock.exec('BEGIN EXCLUSIVE'); lock.prepare('SELECT count(*) FROM audit').get()
    await page.getByTestId('check-records').click()
    await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'could_not_run', { timeout: 30_000 })
    await expect(page.getByTestId('verification-state')).toHaveText('Check could not run. This is not a pass.')
    await expect(page.getByTestId('verification-state')).not.toContainText('No edits detected')
    lock.close(); lock = null
    await page.getByTestId('check-records').click()
    await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'verified')

    // Mismatch: edit one stored record, then restore it afterwards.
    const edit = new DatabaseSync(auditPath)
    const original = (edit.prepare('SELECT data FROM audit WHERE sequence=1').get() as { data: string }).data
    restore = () => { const db = new DatabaseSync(auditPath); db.prepare('UPDATE audit SET data=? WHERE sequence=1').run(original); db.close() }
    edit.prepare("UPDATE audit SET data='{}' WHERE sequence=1").run(); edit.close()
    await page.getByTestId('check-records').click()
    await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'mismatch')
    await expect(page.getByTestId('verification-state')).toHaveText('Mismatch found. Some records do not match what was saved.')
    await expect(page.getByTestId('verification-state')).not.toHaveAttribute('data-verification-state', 'could_not_run')
    await snapshot(page, 'b-activity-mismatch')

    // Overview's Integrity-failed state links directly to the diagnostic view.
    await page.getByTestId('nav-overview').click()
    await expect(page.getByTestId('security-state')).toHaveAttribute('data-state', 'Integrity check failed')
    await page.getByTestId('open-activity').click()
    await expect(page).toHaveURL(/\/activity\?view=diagnostic$/)
    await expect(page.getByTestId('activity')).toHaveAttribute('data-diagnostic', 'true')
    await expect(page.locator('#records-check')).toBeFocused()
    await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'mismatch')
    restore(); restore = null
    await page.getByTestId('check-records').click()
    await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'verified')
    await page.getByTestId('nav-overview').click()
    await expect(page.getByTestId('security-state')).toHaveAttribute('data-state', 'Secure')
  } finally {
    lock?.close()
    restore?.()
    await mutate(context.request, csrf, '/demo/reset')
  }
  // The first ledger write right after the test's own exclusive lock is released can be refused; the gateway fails closed with a 409.
  // That is the only failure tolerated here, and only in this lock/restore test.
  expect(watcher.failures.filter(message => !message.includes('409 (Conflict)'))).toEqual([])
})

test('Latency switches each value to seconds at 1000 thousandths of a second', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    // The shipped report has no value this large, so the browser's copy of the real response is changed for this one check.
    await page.route('**/operator-api/evidence', async route => {
      const body = await (await route.fetch()).json()
      body.summary.shipped.p50_ms = 999.5; body.summary.shipped.p99_ms = 1234.5; body.summary.shipped.p95_ms = 2000
      // The real report is current, so the older-code warning is also only reachable through this changed copy.
      body.freshness.status = 'older_code'
      await route.fulfill({ json: body })
    })
    await page.getByTestId('nav-activity').click()
    await expect(page.getByTestId('latency-summary')).toHaveText('Typical delay added: 999.5 thousandths of a second. Slowest 1 in 100: 1.2345 seconds.')
    await expect(page.getByTestId('freshness')).toHaveAttribute('data-freshness', 'older_code')
    await expect(page.getByTestId('freshness')).toContainText('Measured on older code.')
    await page.getByTestId('evidence-section').getByTestId('technical-drawer').locator('summary').click()
    await expect(page.getByTestId('p95-line')).toHaveText('p95 overhead: 2 seconds')
  } finally { await page.unrouteAll({ behavior: 'ignoreErrors' }); await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([])
})
