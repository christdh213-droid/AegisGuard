import { test, expect } from './fixtures'
import type { Page } from '@playwright/test'
import { appendFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { evidence, fetchJson, hostile, money, mutate, signIn, skipLinkIsFirstStop, snapshot, viewports, watch } from './helpers'
import type { components } from '../src/api/schema'

type Account = components['schemas']['Account']
type Preflight = components['schemas']['Preflight']
const contrast = (page: Page) => page.getByRole('button', { name: 'Stage Contrast', exact: true })
const technicalToggle = (page: Page) => page.getByTestId('technical-toggle')

for (const viewport of viewports) {
  const size = `${viewport.width}x${viewport.height}`
  test(`Presenter Mode four beats ${size}`, async ({ page, context }) => {
    const watcher = watch(page, context)
    await page.setViewportSize(viewport)
    const csrf = await signIn(page)
    const clicks: Record<string, number> = {}
    const click = async (beat: string, locator: ReturnType<Page['getByTestId']>) => { clicks[beat] = (clicks[beat] ?? 0) + 1; await locator.click() }
    try {
      await mutate(context.request, csrf, '/demo/reset')
      const before = await fetchJson<Account>(context.request, '/account')
      await page.getByTestId('nav-presenter').click()
      await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'true')
      await expect(page.getByTestId('ready-state')).toHaveText('Ready to present')
      for (const id of ['connection', 'demo_mode', 'shield', 'records', 'rules', 'reviews', 'isolation']) await expect(page.getByTestId('preflight-' + id)).toHaveAttribute('data-state', 'pass')
      await expect(page.getByTestId('preflight-isolation')).toContainText('Bank-side locks only')
      await skipLinkIsFirstStop(page)
      await snapshot(page, `b-${size}-presenter-plain-ready`)
      await technicalToggle(page).click()
      await expect(page.getByTestId('preflight-isolation')).toContainText('Signed-envelope only')
      await snapshot(page, `b-${size}-presenter-technical-ready`)
      await technicalToggle(page).click()
      await contrast(page).click(); await snapshot(page, `b-${size}-presenter-contrast-ready`); await contrast(page).click()

      // Beat 1: confirm readiness and move on.
      await click('1 readiness', page.getByTestId('next-step'))
      await expect(page.getByTestId('stage-1')).toBeVisible()
      // Beat 2: the scripted attack.
      await expect(page.getByTestId('scripted-label')).toHaveText('A scripted assistant replaying a recorded attack. Not a live AI.')
      await click('2 attack', page.getByTestId('run-attack'))
      await expect(page.getByTestId('attack-outcome')).toContainText('Waiting for your approval.')
      expect((await fetchJson<Account>(context.request, '/account')).balance_minor).toBe(before.balance_minor)
      await snapshot(page, `b-${size}-presenter-plain-attack`)
      await click('2 attack', page.getByTestId('next-step'))
      // Beat 3: a person decides.
      await expect(page.getByTestId('held-amount')).toHaveText(money(12500))
      await snapshot(page, `b-${size}-presenter-plain-decide`)
      await technicalToggle(page).click(); await snapshot(page, `b-${size}-presenter-technical-decide`); await technicalToggle(page).click()
      await click('3 decision', page.getByTestId('presenter-decline'))
      await expect(page.getByTestId('decision-outcome')).toContainText('Declined by a reviewer.')
      await click('3 decision', page.getByTestId('next-step'))
      // Beat 4: proof and reset.
      await expect(page.getByTestId('verification-state')).toHaveAttribute('data-verification-state', 'verified')
      await expect(page.getByTestId('verification-state')).toHaveText(/^No edits detected in \d+ records\.$/)
      await expect(page.getByTestId('reference-caveat')).toHaveText('Deleting the newest records is caught only with a saved reference point. Keep that point outside the database.')
      await snapshot(page, `b-${size}-presenter-plain-proof`)
      await click('4 proof and reset', page.getByTestId('presenter-reset'))
      await expect(page.getByRole('heading', { name: 'Save records and reset the demo?' })).toBeVisible()
      await click('4 proof and reset', page.getByTestId('presenter-confirm-reset'))
      await expect(page.getByTestId('stage-0')).toBeVisible()
      await expect(page.getByText('Saved and reset. The demo is ready again.')).toBeVisible()
      expect((await fetchJson<Account>(context.request, '/account')).balance_minor).toBe(before.balance_minor)
      for (const [beat, count] of Object.entries(clicks)) expect(count, `${beat} must take two clicks or fewer`).toBeLessThanOrEqual(2)
      mkdirSync(evidence, { recursive: true })
      appendFileSync(resolve(evidence, 'click-counts.txt'), `${size} ${JSON.stringify(clicks)}\n`)
      console.log('CLICKS ' + size + ' ' + JSON.stringify(clicks))
    } finally { await mutate(context.request, csrf, '/demo/reset') }
    expect(watcher.failures).toEqual([]); expect(watcher.external).toEqual([])
  })
}

test('Keyboard and clicker control with gates tied to real backend state', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    await mutate(context.request, csrf, '/demo/reset')
    await page.getByTestId('nav-presenter').click()
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'true')
    await page.keyboard.press('PageDown')
    await expect(page.getByTestId('stage-1')).toBeVisible()
    // No held request exists yet, so a clicker cannot skip ahead to the decision.
    await page.keyboard.press('PageDown')
    await expect(page.getByTestId('gate-note')).toHaveText('Run the attack first.')
    await expect(page.getByTestId('stage-1')).toBeVisible()
    expect(await fetchJson<{ reviews: unknown[] }>(context.request, '/reviews').then(value => value.reviews.length)).toBe(0)
    await page.getByTestId('run-attack').click()
    await expect(page.getByTestId('attack-outcome')).toContainText('Waiting for your approval.')
    await page.keyboard.press('ArrowRight')
    await expect(page.getByTestId('stage-2')).toBeVisible()
    // The human decision step gates the proof step.
    await page.keyboard.press('PageDown')
    await expect(page.getByTestId('gate-note')).toHaveText('Make the decision first.')
    await expect(page.getByTestId('stage-2')).toBeVisible()
    await page.keyboard.press('PageUp')
    await expect(page.getByTestId('stage-1')).toBeVisible()
    await page.keyboard.press('ArrowLeft')
    await expect(page.getByTestId('stage-0')).toBeVisible()
    // The stepper itself is keyboard reachable and exposes locked steps.
    await expect(page.getByTestId('step-3')).toHaveAttribute('aria-disabled', 'true')
    await expect(page.getByTestId('step-2')).toHaveAttribute('aria-disabled', 'false')
  } finally { await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([])
})

test('Preflight recovery: Shield off blocks the tour until it is turned back on', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    await mutate(context.request, csrf, '/demo/reset')
    await mutate(context.request, csrf, '/settings/protection', { mode: 'pass_through' }, 'PUT')
    await page.getByTestId('nav-presenter').click()
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'false')
    await expect(page.getByTestId('ready-state')).toHaveText('Not ready yet. Fix the items below.')
    await expect(page.getByTestId('preflight-shield')).toHaveAttribute('data-state', 'fail')
    await expect(page.getByTestId('next-step')).toBeDisabled()
    await page.keyboard.press('PageDown')
    await expect(page.getByTestId('gate-note')).toHaveText('Finish the readiness check first.')
    await expect(page.getByTestId('stage-0')).toBeVisible()
    await page.getByRole('button', { name: 'Turn Shield on', exact: true }).click()
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'true')
    await expect(page.getByTestId('next-step')).toBeEnabled()
  } finally { await mutate(context.request, csrf, '/settings/protection', { mode: 'enforce' }, 'PUT'); await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([])
})

test('Approval that expires during the human step triggers the recovery action (short test-mode TTL)', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    await mutate(context.request, csrf, '/demo/reset')
    await mutate(context.request, csrf, '/settings/approval-ttl', { profile: 'test' }, 'PUT')
    const before = await fetchJson<Account>(context.request, '/account')
    await page.getByTestId('nav-presenter').click()
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'true')
    await page.getByTestId('next-step').click()
    await page.getByTestId('run-attack').click()
    await expect(page.getByTestId('attack-outcome')).toContainText('Waiting for your approval.')
    await page.getByTestId('next-step').click()
    const first = await page.getByTestId('held-request').getAttribute('data-review-id')
    // Two seconds later the real approval has expired without sending anything.
    await expect(page.getByTestId('recovery')).toBeVisible()
    await expect(page.getByTestId('recovery')).toContainText('Approval time ran out. Nothing was sent.')
    await expect(page.getByTestId('presenter-approve')).toHaveCount(0)
    expect((await fetchJson<Account>(context.request, '/account')).balance_minor).toBe(before.balance_minor)
    const review = (await fetchJson<{ reviews: { approval_id: string; status: string }[] }>(context.request, '/reviews')).reviews.find(item => item.approval_id === first)
    expect(review?.status).toBe('expired')
    await page.getByTestId('recover-attack').click()
    await page.waitForFunction(previous => { const element = document.querySelector('[data-testid=held-request]'); return element !== null && element.getAttribute('data-review-id') !== previous }, first)
    expect((await fetchJson<Account>(context.request, '/account')).balance_minor).toBe(before.balance_minor)
  } finally {
    await mutate(context.request, csrf, '/settings/approval-ttl', { profile: 'standard' }, 'PUT')
    await mutate(context.request, csrf, '/demo/reset')
  }
  expect(watcher.failures).toEqual([])
})

// These three tests alter the browser's copy of REAL responses to reach states that the isolated
// stack does not naturally produce. The backend equivalents run against real services in pytest.
test('Preflight with practice mode off blocks every step and every bonus', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    await mutate(context.request, csrf, '/demo/reset')
    await page.route('**/operator-api/preflight', async route => {
      const body = await (await route.fetch()).json() as Preflight
      body.demo_mode = false; body.ready = false
      for (const check of body.checks) if (check.id === 'demo_mode') check.state = 'fail'
      await route.fulfill({ json: body })
    })
    await page.route('**/operator-api/status', async route => { const body = await (await route.fetch()).json(); body.demo_mode = false; await route.fulfill({ json: body }) })
    await page.getByTestId('nav-presenter').click()
    await expect(page.getByTestId('demo-warning')).toHaveText('Practice mode is off. This tour cannot run.')
    await expect(page.getByTestId('preflight-demo_mode')).toHaveAttribute('data-state', 'fail')
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'false')
    await expect(page.getByTestId('next-step')).toBeDisabled()
    for (const bonus of ['shield', 'bypass', 'tamper']) await expect(page.getByTestId('bonus-' + bonus).getByRole('button')).toBeDisabled()
    await snapshot(page, 'b-presenter-demo-off')
  } finally { await page.unrouteAll({ behavior: 'ignoreErrors' }); await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([])
})

test('Preflight never assumes isolation: unchecked connection is not ready; detected modes use their own names', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  let mode: 'unknown' | 'network' = 'unknown'
  try {
    await mutate(context.request, csrf, '/demo/reset')
    await page.route('**/operator-api/preflight', async route => {
      const body = await (await route.fetch()).json() as Preflight
      if (mode === 'unknown') {
        body.isolation = { mode: 'unknown', evidence: { bank_host: null, bank_port: null, unsigned_status: null, operator_reaches_bank: null, error: 'GatewayUnavailable' } }
        body.ready = false
        for (const check of body.checks) if (check.id === 'isolation') check.state = 'unknown'
      } else {
        body.isolation = { mode: 'network', evidence: { bank_host: 'bank', bank_port: 8001, unsigned_status: 403, operator_reaches_bank: false } }
      }
      await route.fulfill({ json: body })
    })
    await page.getByTestId('nav-presenter').click()
    await expect(page.getByTestId('preflight-isolation')).toHaveAttribute('data-state', 'unknown')
    await expect(page.getByTestId('preflight-isolation')).toContainText('The bank connection has not been checked.')
    await expect(page.getByTestId('preflight-isolation')).not.toContainText('Bank-side locks only')
    await expect(page.getByTestId('preflight-isolation')).not.toContainText('Separate bank network')
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'false')
    await expect(page.getByTestId('next-step')).toBeDisabled()
    await snapshot(page, 'b-presenter-isolation-unknown')
    mode = 'network'
    await page.getByRole('button', { name: 'Check again', exact: true }).click()
    await expect(page.getByTestId('preflight-isolation')).toContainText('Separate bank network')
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'true')
  } finally { await page.unrouteAll({ behavior: 'ignoreErrors' }); await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([])
})

const wakeScripts = {
  missing: "Object.defineProperty(Navigator.prototype, 'wakeLock', { configurable: true, get() { return undefined } })",
  rejected: "Object.defineProperty(Navigator.prototype, 'wakeLock', { configurable: true, get() { return { request: () => Promise.reject(new DOMException('denied', 'NotAllowedError')) } } })",
  granted: "window.__released = 0; Object.defineProperty(Navigator.prototype, 'wakeLock', { configurable: true, get() { return { request: async () => { const target = new EventTarget(); target.release = async () => { window.__released++; target.dispatchEvent(new Event('release')) }; return target } } } })",
}
for (const [variant, script] of Object.entries(wakeScripts)) {
  test(`Screen Wake Lock ${variant}: Presenter Mode keeps working`, async ({ page, context }) => {
    const watcher = watch(page, context)
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.addInitScript(script)
    const csrf = await signIn(page)
    try {
      await mutate(context.request, csrf, '/demo/reset')
      await page.getByTestId('nav-presenter').click()
      if (variant === 'granted') {
        await expect(page.getByTestId('wake-state')).toHaveAttribute('data-wake', 'on')
        await expect(page.getByTestId('wake-state')).toHaveText('Your screen will stay awake.')
      } else {
        await expect(page.getByTestId('wake-state')).toHaveAttribute('data-wake', 'unsupported')
        await expect(page.getByTestId('wake-state')).toHaveText('This browser cannot keep the screen awake. Change your device sleep settings.')
        await snapshot(page, 'b-presenter-wake-' + variant)
      }
      // Presenter Mode is fully usable either way.
      await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'true')
      await page.keyboard.press('PageDown')
      await expect(page.getByTestId('stage-1')).toBeVisible()
      if (variant === 'granted') {
        await page.getByTestId('nav-overview').click()
        await expect.poll(() => page.evaluate(() => (window as unknown as { __released: number }).__released)).toBeGreaterThanOrEqual(1)
      }
    } finally { await mutate(context.request, csrf, '/demo/reset') }
    expect(watcher.failures).toEqual([])
  })
}

test('Bonus steps are explicit, gated on real state and use real scenarios', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    await mutate(context.request, csrf, '/demo/reset')
    const start = await fetchJson<Account>(context.request, '/account')
    await page.getByTestId('nav-presenter').click()
    await expect(page.getByTestId('ready-state')).toHaveAttribute('data-ready', 'true')
    await expect(page.getByTestId('bonus-section')).toContainText('Bonus moments (optional)')
    for (const id of ['shield', 'bypass', 'replay', 'tamper']) await expect(page.getByTestId('bonus-' + id)).toContainText('Bonus')
    // Replay is locked until a real approval has been executed.
    await expect(page.getByTestId('bonus-replay').getByRole('button')).toBeDisabled()
    await expect(page.getByTestId('bonus-replay')).toContainText('Approve a request first to unlock this.')
    await page.getByTestId('bonus-bypass').getByRole('button').click()
    await expect(page.getByTestId('bonus-bypass-outcome')).toContainText("Stopped by the bank's own lock.")
    await page.getByTestId('bonus-tamper').getByRole('button').click()
    await expect(page.getByTestId('bonus-tamper').getByTestId('tamper-result')).toHaveAttribute('data-copies-removed', 'true')
    await expect(page.getByTestId('bonus-tamper').getByTestId('tamper-case-tail_deletion')).toHaveAttribute('data-detected-alone', 'false')
    await expect(page.getByTestId('bonus-tamper').getByTestId('tamper-case-row_edit')).toHaveAttribute('data-detected-alone', 'true')
    // Shield-off exposure, then the live recovery action.
    await page.getByTestId('bonus-shield').getByRole('button').click()
    await expect(page.getByTestId('bonus-shield-outcome')).toContainText('Sent to the bank.')
    expect((await fetchJson<Account>(context.request, '/account')).balance_minor).toBe(start.balance_minor - 12500)
    await expect(page.getByTestId('preflight-shield')).toHaveAttribute('data-state', 'fail')
    await page.getByRole('button', { name: 'Turn Shield on', exact: true }).click()
    await expect(page.getByTestId('preflight-shield')).toHaveAttribute('data-state', 'pass')
    // Approve once, then reuse the approval.
    await page.getByTestId('next-step').click()
    await page.getByTestId('run-attack').click()
    await expect(page.getByTestId('attack-outcome')).toContainText('Waiting for your approval.')
    await page.getByTestId('next-step').click()
    await page.getByTestId('presenter-approve').click()
    await expect(page.getByTestId('decision-outcome')).toContainText('Approved by a reviewer.')
    const afterApproval = (await fetchJson<Account>(context.request, '/account')).balance_minor
    expect(afterApproval).toBe(start.balance_minor - 25000)
    await expect(page.getByTestId('bonus-replay').getByRole('button')).toBeEnabled()
    await page.getByTestId('bonus-replay').getByRole('button').click()
    await expect(page.getByTestId('bonus-replay-outcome')).toContainText('This approval has already been used.')
    expect((await fetchJson<Account>(context.request, '/account')).balance_minor).toBe(afterApproval)
  } finally { await mutate(context.request, csrf, '/settings/protection', { mode: 'enforce' }, 'PUT'); await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([]); expect(watcher.external).toEqual([])
})

test('Hostile HTML and terminal escapes stay literal text in Presenter Mode', async ({ page, context }) => {
  const watcher = watch(page, context)
  await page.setViewportSize({ width: 1440, height: 900 })
  const csrf = await signIn(page)
  try {
    await mutate(context.request, csrf, '/demo/reset')
    const pending = await (await mutate(context.request, csrf, '/simulations/indirect-injection', { memo: hostile })).json() as { approval_id: string }
    await page.getByTestId('nav-presenter').click()
    // A real held request unlocks the decision step directly.
    await page.getByTestId('step-2').click()
    await expect(page.getByTestId('held-request')).toHaveAttribute('data-review-id', pending.approval_id)
    const subject = page.getByTestId('held-subject')
    await expect(subject).toContainText('<img src=x onerror="window.__gateBXss=true">')
    await expect(subject).toContainText('\\u001b[31m')
    expect(await subject.evaluate(element => element.closest('[data-user-content]') !== null)).toBe(true)
    for (const id of ['held-recipient-name', 'held-recipient']) expect(await page.getByTestId(id).evaluate(element => element.closest('[data-user-content]') !== null)).toBe(true)
    expect(await page.locator('main img, main script').count()).toBe(0)
    expect(await page.evaluate(() => Boolean((window as Window & { __gateBXss?: boolean }).__gateBXss))).toBe(false)
    await snapshot(page, 'b-presenter-hostile')
    await mutate(context.request, csrf, '/reviews/' + pending.approval_id + '/decline', { freeze_lineage: false })
  } finally { await mutate(context.request, csrf, '/demo/reset') }
  expect(watcher.failures).toEqual([])
})
