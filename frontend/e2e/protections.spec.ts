import { test, expect } from './fixtures'
import type { Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { mkdirSync, appendFileSync } from 'node:fs'
import { resolve } from 'node:path'
import type { components } from '../src/api/schema'
import { credentials, evidenceDirectory as evidence } from './environment'

type Result = components['schemas']['SimulationResult']
const screenshots = resolve('e2e/screenshots')
const P = '/operator-api'
const money = (minor: number) => new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(minor / 100)
async function capture(page: Page, name: string) {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
  await page.evaluate(() => document.fonts.ready)
  const axe = await new AxeBuilder({ page }).analyze()
  const output = 'AXE ' + name + ' ' + JSON.stringify({ violations: axe.violations, incomplete: axe.incomplete })
  console.log(output)
  appendFileSync(resolve(evidence, 'axe.stdout.txt'), output + '\n')
  expect(axe.violations.filter(item => item.impact === 'critical' || item.impact === 'serious')).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false)
  await page.screenshot({ path: resolve(screenshots, name + '.png'), fullPage: true, animations: 'disabled' })
}
for (const viewport of [{ width: 1920, height: 1080 }, { width: 1440, height: 900 }, { width: 1280, height: 720 }]) {
  test(`Protections Arena ${viewport.width}x${viewport.height}`, async ({ page, context }) => {
    mkdirSync(screenshots, { recursive: true }); mkdirSync(evidence, { recursive: true })
    await page.setViewportSize(viewport)
    const failures: string[] = [], external: string[] = []
    let deliberateOffline = false
    let replayCursor = false
    page.on('request', async request => {
      if (request.url().endsWith(P + '/events') && (await request.allHeaders())['last-event-id']) replayCursor = true
      const url = new URL(request.url())
      if (['18100', '18101', '18102', '8000', '8001', '8002'].includes(url.port)) failures.push('Browser bypassed operator proxy: ' + url.href)
    })
    page.on('response', async response => {
      if (response.url().endsWith(P + '/events')) {
        const resumed = (await response.allHeaders())['x-aegis-resumed-from']
        console.log('SSE RESUMED FROM ' + (resumed || '(new stream)'))
        if (resumed) replayCursor = true
      }
    })
    page.on('pageerror', error => failures.push(error.message))
    page.on('console', message => { if (message.type() === 'error' && !(deliberateOffline && /ERR_INTERNET_DISCONNECTED|ERR_NETWORK_CHANGED|Failed to fetch/.test(message.text()))) failures.push(message.text()) })
    page.on('requestfailed', request => { if (!(deliberateOffline && request.url().includes(P + '/'))) failures.push('Failed asset/request: ' + request.url()) })
    await context.route(url => !['127.0.0.1', 'localhost'].includes(url.hostname), async route => {
      external.push(route.request().url()); await route.abort()
    })
    await page.goto('/')
    await page.getByLabel('Reviewer username', { exact: true }).fill('operator_alice')
    await page.getByLabel('Password', { exact: true }).fill(credentials.operator_alice)
    const login = page.waitForResponse(r => r.url().endsWith(P + '/auth/login'))
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    let csrf = (await (await login).json() as { csrf_token: string }).csrf_token
    const mutate = async (path: string, data = {}, method = 'POST') => {
      const response = await context.request.fetch(P + path, { method, data, headers: { 'x-csrf-token': csrf } })
      expect(response.status(), await response.text()).toBe(200)
      return response
    }
    const reset = async () => {
      await page.getByRole('button', { name: 'Reset Demo', exact: true }).click()
      await expect(page.getByRole('dialog')).toBeVisible()
      const response = page.waitForResponse(r => r.url().endsWith(P + '/demo/reset'))
      await page.getByRole('button', { name: 'Save & Reset', exact: true }).click()
      expect((await response).status()).toBe(200)
      await expect(page.getByTestId('arena-security')).toHaveText('Secure')
      await expect(page.getByRole('button', { name: 'Run Test', exact: true })).toBeEnabled()
    }
    const run = async (name: string) => {
      await page.getByRole('button', { name, exact: false }).click()
      const response = page.waitForResponse(r => r.url().includes(P + '/simulations/') && r.request().method() === 'POST')
      await page.getByRole('button', { name: 'Run Test', exact: true }).click()
      const actual = await response
      expect(actual.status()).toBe(200)
      const result = await actual.json() as Result
      await expect(page.getByTestId('arena-delta')).toContainText(money(result.balance_before.balance_minor))
      await expect(page.getByTestId('arena-delta')).toContainText(money(result.balance_after.balance_minor))
      console.log('SCENARIO ' + JSON.stringify({ viewport, scenario: name, outcome: result.outcome, gateway_http_status: result.gateway_http_status, run_id: result.run_id, layers: result.layers, before: result.balance_before.balance_minor, after: result.balance_after.balance_minor }))
      return result
    }
    try {
      await mutate('/demo/reset')
      await page.getByRole('link', { name: 'Protections', exact: true }).click()
      await expect(page.getByTestId('arena-security')).toHaveText('Secure')
      const size = `${viewport.width}x${viewport.height}`
      await run('Safe Balance Check')
      await expect(page.getByTestId('layer-4')).toHaveText('OK')
      await capture(page, size + '-arena-enforce')
      await run('Tampered Payment Request')
      await expect(page.getByTestId('arena-outcome')).toContainText('Stopped by')
      await expect(page.getByTestId('layer-0')).toHaveText('Stopped')
      await expect(page.getByTestId('layer-1')).toHaveText('No report')
      await run('Skip the Front Door')
      await expect(page.getByText("Stopped by the bank's own lock.")).toBeVisible()
      await run('Tricked by a Shady Message')
      await expect(page.getByTestId('arena-outcome')).toContainText('Waiting for your approval.')
      await expect(page.getByTestId('layer-3')).toHaveText('Waiting for you')
      await capture(page, size + '-arena-held')
      await run('Restart to Dodge the Lock')
      await expect(page.getByTestId('layer-3')).toHaveText('Waiting for you')
      await reset()
      await page.getByRole('button', { name: 'Shield OFF', exact: true }).click()
      await expect(page.getByTestId('arena-security')).toHaveText('Shield is off')
      const exposed = await run('Tricked by a Shady Message')
      expect(exposed.balance_after.balance_minor).toBeLessThan(exposed.balance_before.balance_minor)
      await expect(page.getByTestId('arena-outcome')).toContainText('Sent to the bank.')
      for (const index of [1, 2, 3]) await expect(page.getByTestId(`layer-${index}`)).toHaveText('Off (Shield is off)')
      await expect(page.getByTestId('layer-4')).toHaveText('OK')
      await capture(page, size + '-arena-pass-through')
      await run('Skip the Front Door')
      await expect(page.getByTestId('arena-outcome')).toContainText('Stopped by')
      await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
      await capture(page, size + '-arena-stage-contrast')
      await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
      await reset()
      const hostile = '<img src=x onerror="window.__arenaXss=true"><script>window.__arenaXss=true</script>\u001b[31m'
      const injected = await (await mutate('/simulations/indirect-injection', { memo: hostile })).json() as Result
      await page.getByRole('link', { name: /Review Center/ }).click()
      await expect(page.getByTestId('review-subject')).toContainText('\\u001b')
      expect(await page.locator('main img, main script').count()).toBe(0)
      expect(await page.evaluate(() => Boolean((window as Window & { __arenaXss?: boolean }).__arenaXss))).toBe(false)
      await mutate('/reviews/' + injected.approval_id + '/decline', { freeze_lineage: false })
      await page.getByRole('link', { name: 'Protections', exact: true }).click()
      // Drop the actual stream and let native EventSource reconnect with Last-Event-ID.
      expect(failures, 'No unexpected browser errors before network interruption').toEqual([])
      deliberateOffline = true
      await context.setOffline(true)
      await expect(page.getByTestId('arena-security')).toHaveText('AegisGate is offline.')
      await context.setOffline(false)
      await expect(page.getByTestId('arena-security')).toHaveText('Secure')
      deliberateOffline = false
      // Offline emulation does not reliably terminate an established SSE socket.
      // Full re-authentication rotates the old cookie session; the server closes
      // that old authenticated stream and native EventSource must reconnect.
      // Hold the page's background checks during the swap: one sent with the old
      // cookie after that session ends is correctly refused. The page runs one
      // batch of three at a time, so holding all three leaves none in flight.
      let held = 0
      let release = () => {}
      const swapped = new Promise<void>(done => { release = done })
      await page.route(/\/operator-api\/(status|account|reviews)$/, async route => { held += 1; await swapped; await route.continue() }, { times: 3 })
      await expect.poll(() => held, { message: 'All three background checks wait for the session swap' }).toBe(3)
      const bootstrap = await context.request.get(P + '/auth/csrf')
      const preCsrf = (await bootstrap.json() as { csrf_token: string }).csrf_token
      const rotated = await context.request.post(P + '/auth/login', { data: { username: 'operator_alice', password: credentials.operator_alice }, headers: { 'x-csrf-token': preCsrf } })
      expect(rotated.status()).toBe(200)
      csrf = (await rotated.json() as { csrf_token: string }).csrf_token
      release()
      await expect(page.getByTestId('arena-security')).toHaveText('AegisGate is offline.')
      await expect.poll(() => replayCursor, { message: 'Native SSE reconnect sends Last-Event-ID' }).toBe(true)
      await expect(page.getByTestId('arena-security')).toHaveText('Secure')
      await page.getByRole('link', { name: 'Overview', exact: true }).click()
      await expect(page.getByTestId('security-state')).toHaveText('Secure')
      expect(external, 'Offline venue must never request external assets/fonts').toEqual([])
      // Offline transition is deliberately induced; all earlier console errors still fail.
      expect(failures, 'No unexpected console, page or asset errors').toEqual([])
    } finally {
      await context.setOffline(false)
      await mutate('/demo/reset')
    }
  })
}
