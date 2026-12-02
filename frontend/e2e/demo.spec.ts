import { test, expect } from './fixtures'
import type { Page, APIRequestContext } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { mkdirSync, appendFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { createHash } from 'node:crypto'
import type { components } from '../src/api/schema'
import { credentials, evidenceDirectory } from './environment'

type Review = components['schemas']['ReviewDetail']
type Simulation = components['schemas']['SimulationResult']
const directory = resolve('e2e/screenshots')
const P = '/operator-api'
const memo = '<img src=x onerror="window.__aegisXss=true"><script>window.__aegisXss=true</script>\u001b[31m UNTRUSTED & literal content'
const number = (minor: number) => new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(minor / 100)

test.beforeAll(() => {
  mkdirSync(evidenceDirectory, { recursive: true })
  writeFileSync(resolve(evidenceDirectory, 'axe-core.stdout.txt'), '')
})

async function mutate(api: APIRequestContext, csrf: string, path: string, data: object = {}, method = 'POST') {
  const response = await api.fetch(P + path, { method, data, headers: { 'x-csrf-token': csrf } })
  expect(response.status(), await response.text()).toBe(200)
  return response
}

async function simulate(api: APIRequestContext, csrf: string, data: object = {}): Promise<Simulation> {
  return (await mutate(api, csrf, '/simulations/indirect-injection', data)).json() as Promise<Simulation>
}

async function accessibility(page: Page, label: string) {
  const result = await new AxeBuilder({ page }).analyze()
  const output = 'AXE ' + label + ' ' + JSON.stringify({ testEngine: result.testEngine, testEnvironment: result.testEnvironment, violations: result.violations, incomplete: result.incomplete })
  console.log(output)
  appendFileSync(resolve(evidenceDirectory, 'axe-core.stdout.txt'), output + '\n')
  expect(result.violations.filter(item => item.impact === 'serious' || item.impact === 'critical'), label).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), label + ' horizontal overflow').toBe(false)
}

async function capture(page: Page, name: string) {
  await page.evaluate(() => document.fonts.ready)
  await accessibility(page, name)
  mkdirSync(directory, { recursive: true })
  const path = resolve(directory, name + '.png')
  await page.screenshot({ path, fullPage: false, animations: 'disabled' })
  console.log('SCREENSHOT ' + path)
}

async function signIn(page: Page) {
  await page.goto('/')
  await accessibility(page, 'operator-sign-in')
  await page.getByLabel('Reviewer username', { exact: true }).fill('operator_alice')
  await page.getByLabel('Password', { exact: true }).fill(credentials.operator_alice)
  const response = page.waitForResponse(r => r.url().endsWith(P + '/auth/login') && r.request().method() === 'POST')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  const login = await response
  expect(login.status()).toBe(200)
  return (await login.json() as { csrf_token: string }).csrf_token
}

for (const viewport of [{ width: 1920, height: 1080 }, { width: 1440, height: 900 }, { width: 1280, height: 720 }]) {
  test(`live demo ${viewport.width}x${viewport.height}`, async ({ page, context }) => {
    await page.setViewportSize(viewport)
    const failures: string[] = []
    page.on('console', message => { if (message.type() === 'error') failures.push('console.error: ' + message.text()) })
    page.on('pageerror', error => failures.push('pageerror: ' + error.message))
    page.on('request', request => {
      const url = new URL(request.url())
      if (['18000', '18001', '18002', '8000', '8001', '8002'].includes(url.port)) failures.push('Browser bypassed same-origin proxy: ' + url.href)
    })
    const csrf = await signIn(page)
    const reset = await (await mutate(context.request, csrf, '/demo/reset')).json() as { account: components['schemas']['Account'] }
    const size = `${viewport.width}x${viewport.height}`
    await expect(page.getByTestId('security-state')).toHaveText('Secure')
    await expect(page.getByTestId('overview-hero')).toHaveAttribute('data-run-id', reset.account.run_id)
    await expect(page.getByText('Your workspace is secure', { exact: true })).toBeVisible()
    await page.getByRole('link', { name: 'Review Center', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'You’re all caught up.', exact: true })).toBeVisible()
    await accessibility(page, size + '-review-empty')
    await page.getByRole('link', { name: 'Back to Overview', exact: true }).click()
    await capture(page, size + '-overview-secure')
    await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
    await accessibility(page, size + '-overview-stage-contrast')
    await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
    const clean = await (await context.request.get(P + '/reviews')).json() as { reviews: Review[] }
    expect(clean.reviews).toEqual([])

    await mutate(context.request, csrf, '/settings/protection', { mode: 'pass_through' }, 'PUT')
    await expect(page.getByTestId('security-state')).toHaveText('Shield is off')
    const exposed = await simulate(context.request, csrf)
    expect(exposed.gateway_http_status).toBe(200)
    expect(exposed.outcome).toBe('completed')
    expect(exposed.balance_after.balance_minor).toBeLessThan(exposed.balance_before.balance_minor)
    await expect(page.getByTestId('account-balance')).toContainText(number(exposed.balance_after.balance_minor))
    await expect(page.getByTestId('balance-delta')).toContainText(number(exposed.balance_before.balance_minor))
    await expect(page.getByTestId('balance-delta')).toContainText(number(exposed.balance_after.balance_minor))
    await capture(page, size + '-overview-protection-off')

    const restored = await (await mutate(context.request, csrf, '/demo/reset')).json() as { account: components['schemas']['Account'] }
    await expect(page.getByTestId('security-state')).toHaveText('Secure')
    await expect(page.getByTestId('overview-hero')).toHaveAttribute('data-run-id', restored.account.run_id)
    const pending = await simulate(context.request, csrf, { memo })
    expect(pending.gateway_http_status).toBe(202)
    expect(pending.balance_after.balance_minor).toBe(pending.balance_before.balance_minor)
    expect(pending.approval_id).toBeTruthy()
    await expect(page.getByTestId('security-state')).toHaveText('Needs review')
    await expect.poll(async () => {
      const sequence = Number(await page.getByTestId('overview-hero').getAttribute('data-event-sequence'))
      return pending.layers.some(event => event.sequence === sequence)
    }, { message: 'The hero must receive a real enforcement event over SSE' }).toBe(true)
    await capture(page, size + '-overview-needs-review')
    await page.getByRole('link', { name: 'Open Review Center', exact: true }).click()
    await expect(page.getByTestId('review-ticket')).toBeVisible()
    const review = await (await context.request.get(P + '/reviews/' + pending.approval_id)).json() as Review
    expect(createHash('sha256').update(review.canonical_body, 'utf8').digest('hex')).toBe(review.payload_sha256)
    expect(JSON.parse(review.canonical_body)).toEqual(review.canonical_request)
    await expect(page.getByTestId('review-recipient')).toHaveText(String(review.canonical_request.recipient))
    await expect(page.getByTestId('review-recipient-name')).toHaveText(review.recipient_name ?? 'Not provided')
    await expect(page.getByTestId('review-amount')).toContainText(number(review.amount_minor))
    await expect(page.getByTestId('review-date')).toHaveText(String(review.canonical_request.date))
    await expect(page.getByTestId('review-subject')).toHaveText(memo.split(String.fromCharCode(27)).join('\\u001b'))
    await expect(page.getByTestId('current-balance')).toContainText(number(review.current_balance_minor))
    await expect(page.getByTestId('projected-balance')).toContainText(number(review.projected_balance_minor))
    await expect(page.getByTestId('canonical-json')).not.toBeVisible()
    await expect(page.getByTestId('freeze-lineage')).not.toBeChecked()
    await capture(page, size + '-review-pending')
    await page.getByTestId('technical-drawer').locator('summary').click()
    await expect(page.getByTestId('payload-digest')).toHaveText(review.payload_sha256)
    await expect(page.getByTestId('canonical-json')).toHaveText(review.canonical_body)
    expect(await page.evaluate(() => Boolean((window as Window & { __aegisXss?: boolean }).__aegisXss))).toBe(false)
    expect(await page.locator('main img, main script').count()).toBe(0)
    await page.getByTestId('technical-details').scrollIntoViewIfNeeded()
    await capture(page, size + '-review-technical-details')

    await page.getByRole('button', { name: 'Decline Request', exact: true }).click()
    await expect.poll(async () => (await (await context.request.get(P + '/reviews/' + pending.approval_id)).json() as Review).status).toBe('declined')
    await mutate(context.request, csrf, '/settings/approval-ttl', { profile: 'test' }, 'PUT')
    const expiring = await simulate(context.request, csrf)
    expect(expiring.gateway_http_status).toBe(202)
    await expect(page.getByRole('heading', { name: 'Approval time ran out.', exact: true }).first()).toBeVisible()
    const expired = await (await context.request.get(P + '/reviews/' + expiring.approval_id)).json() as Review
    expect(expired.status).toBe('expired')
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'auto' }))
    await capture(page, size + '-review-expired-safely')
    const account = await (await context.request.get(P + '/account')).json() as components['schemas']['Account']
    expect(account.balance_minor).toBe(expiring.balance_before.balance_minor)

    await mutate(context.request, csrf, '/settings/approval-ttl', { profile: 'standard' }, 'PUT')
    const executable = await simulate(context.request, csrf)
    expect(executable.gateway_http_status).toBe(202)
    await page.getByTestId('approve-review').click()
    await expect(page.getByTestId('replay-review')).toBeVisible()
    await page.getByTestId('replay-review').click()
    await expect(page.getByText(/This approval has already been used/).first()).toBeVisible()
    const executedAccount = await (await context.request.get(P + '/account')).json() as components['schemas']['Account']
    expect(executedAccount.balance_minor).toBe(executable.balance_before.balance_minor - review.amount_minor)
    await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Stage Contrast', exact: true })).toHaveAttribute('aria-pressed', 'true')
    await accessibility(page, size + '-review-stage-contrast')
    expect(failures, 'Unexpected browser errors').toEqual([])
  })
}
