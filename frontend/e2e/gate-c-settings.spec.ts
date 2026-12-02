import { test, expect } from './fixtures'
import type { Route } from '@playwright/test'
import { P, credentials, fetchJson, mutate, signIn, viewports, watch } from './helpers'
import { authenticate, expectedErrors, matrix, sent } from './gate-c'
import type { components } from '../src/api/schema'

type Status = components['schemas']['Status']

for (const viewport of viewports) {
  test(`Settings ${viewport.width}x${viewport.height}`, async ({ page, context }) => {
    test.setTimeout(300_000)
    await page.setViewportSize(viewport)
    const collector = watch(page, context)
    const size = `${viewport.width}x${viewport.height}`
    let csrf = await signIn(page)
    const shield = page.getByTestId('settings-shield-state'), time = page.getByTestId('ttl-actual'), rules = page.getByTestId('rules-state')
    const pill = page.getByTestId('settings-security'), badge = page.getByTestId('ttl-badge')
    const live = () => fetchJson<Status>(context.request, '/status')
    try {
      await mutate(context.request, csrf, '/demo/reset')
      await page.getByTestId('nav-settings').click()
      await expect(page).toHaveURL(/\/settings$/)
      await expect(page.getByTestId('nav-settings')).toHaveAttribute('aria-current', 'page')
      await expect(shield).toHaveAttribute('data-mode', 'enforce')
      await expect(time).toHaveAttribute('data-seconds', '60')
      await expect(time).toHaveAttribute('data-profile', 'standard')
      await expect(badge).toHaveCount(0)
      await expect(rules).toHaveAttribute('data-rules', 'verified')
      await expect(rules).toHaveText('Safety rules match the saved reference.')
      await expect(pill).toHaveAttribute('data-state', 'Secure')
      await expect(page.getByTestId('settings-reviewer')).toHaveText('Alice')
      await matrix(page, size + '-settings')

      // Reload keeps the address. The session is held in memory only, so a person signs in again.
      await page.reload()
      await expect(page).toHaveURL(/\/settings$/)
      csrf = await authenticate(page, 'operator_alice')
      await expect(page.getByTestId('settings-page')).toBeVisible()
      await page.getByTestId('nav-overview').click()
      await expect(page.getByTestId('settings-page')).toHaveCount(0)
      await page.goBack()
      await expect(page.getByTestId('settings-page')).toBeVisible()
      await page.goForward()
      await expect(page.getByTestId('settings-page')).toHaveCount(0)
      await page.goBack()
      await expect(shield).toHaveAttribute('data-mode', 'enforce')

      // A double click sends one change, and the screen shows what the server then reports.
      const protection = sent(page, 'PUT', /\/settings\/protection$/)
      await page.getByTestId('settings-mode-pass_through').dblclick()
      await expect(shield).toHaveAttribute('data-mode', 'pass_through')
      await expect(pill).toHaveAttribute('data-state', 'Protection off')
      expect((await live()).mode).toBe('pass_through')
      expect(protection).toHaveLength(1)
      await page.getByTestId('settings-mode-enforce').click()
      await expect(shield).toHaveAttribute('data-mode', 'enforce')

      for (const [profile, seconds, label] of [['demo', 30, 'Practice time'], ['test', 2, 'Test time']] as const) {
        await page.getByTestId(`ttl-${profile}`).click()
        await expect(time).toHaveAttribute('data-seconds', String(seconds))
        await expect(badge).toHaveText(label)
        expect((await live()).approval_ttl_seconds).toBe(seconds)
      }
      await page.getByTestId('ttl-standard').click()
      await expect(time).toHaveAttribute('data-seconds', '60')
      await expect(badge).toHaveCount(0)

      // Reset needs explicit confirmation, reports the archive and restores the safe defaults.
      await page.getByTestId('ttl-demo').click()
      await expect(time).toHaveAttribute('data-seconds', '30')
      await page.getByTestId('settings-mode-pass_through').click()
      await expect(shield).toHaveAttribute('data-mode', 'pass_through')
      const resets = sent(page, 'POST', /\/demo\/reset$/)
      await matrix(page, size + '-settings-confirm-reset', {
        open: async () => { await page.getByTestId('settings-reset').click(); await expect(page.getByRole('dialog')).toBeVisible() },
        close: async () => { await page.getByTestId('settings-cancel-reset').click(); await expect(page.getByTestId('settings-reset')).toBeFocused() },
      })
      expect(resets, 'Cancelling never resets').toHaveLength(0)
      await page.getByTestId('settings-reset').click()
      const resetResponse = page.waitForResponse(r => r.url().endsWith(P + '/demo/reset'))
      await page.getByTestId('settings-confirm-reset').click()
      const reset = await (await resetResponse).json() as { archive: { archive: string; records: number } }
      expect(reset.archive.records).toBeGreaterThan(0)
      await expect(page.getByTestId('reset-result')).toHaveAttribute('data-records', String(reset.archive.records))
      await expect(page.getByTestId('reset-archive')).toContainText(reset.archive.archive.replaceAll('\\', '\\\\'))
      await expect(shield).toHaveAttribute('data-mode', 'enforce')
      await expect(time).toHaveAttribute('data-seconds', '60')
      expect(resets).toHaveLength(1)
      await matrix(page, size + '-settings-reset-done')

      // Uncertainty: the server applies the change but the browser receives a failure. The screen re-reads.
      const uncertain = async (route: Route) => {
        await route.fetch()
        await route.fulfill({ status: 503, json: { detail: 'Injected lost response', presentation: { event_type: 'request_failed', reason_code: 'request_failed' } } })
      }
      await page.route('**/operator-api/settings/approval-ttl', uncertain)
      await page.getByTestId('ttl-demo').click()
      await expect(page.locator('.admin-page > .form-error')).toBeVisible()
      await expect(time).toHaveAttribute('data-seconds', '30')
      await page.unroute('**/operator-api/settings/approval-ttl', uncertain)
      await expectedErrors(collector, /status of 503/)
      await matrix(page, size + '-settings-error')
      await page.getByTestId('ttl-standard').click()
      await expect(time).toHaveAttribute('data-seconds', '60')
      await expect(page.locator('.admin-page > .form-error')).toHaveCount(0)

      // Server answers this demo cannot safely produce are injected into the real status response.
      let override: Partial<Status> = { demo_mode: false }
      await page.route('**/operator-api/status', async route => {
        const response = await route.fetch()
        await route.fulfill({ response, json: { ...await response.json() as Status, ...override } })
      })
      await expect(page.getByTestId('reason-needsDemo').first()).toBeVisible()
      await expect(page.getByTestId('reason-needsDemo')).toHaveCount(3)
      for (const control of ['settings-mode-pass_through', 'ttl-demo', 'settings-reset']) await expect(page.getByTestId(control)).toBeDisabled()
      await expect(page.getByTestId('switch-reviewer')).toBeEnabled()
      await matrix(page, size + '-settings-practice-off')
      override = { policy_verified: false }
      await expect(rules).toHaveAttribute('data-rules', 'changed')
      await expect(rules).toHaveText('Safety rules differ from the saved reference.')
      await expect(pill).toHaveAttribute('data-state', 'Integrity check failed')
      await matrix(page, size + '-settings-rules-changed')
      override = { policy_verified: null }
      await expect(rules).toHaveAttribute('data-rules', 'unchecked')
      await expect(rules).toHaveText('Safety rules have not been checked.')
      await matrix(page, size + '-settings-rules-unchecked')
      await page.unrouteAll({ behavior: 'wait' })
      await expect(rules).toHaveAttribute('data-rules', 'verified')

      // Offline: nothing is shown as confirmed and nothing can be changed.
      expect(collector.failures).toEqual([])
      await context.setOffline(true)
      await expect(page.getByTestId('settings-offline')).toBeVisible()
      await expect(shield).toHaveAttribute('data-mode', 'unknown')
      await expect(time).toHaveAttribute('data-profile', 'unknown')
      await expect(rules).toHaveAttribute('data-rules', 'unchecked')
      await expect(page.getByTestId('reason-needsOnline')).toHaveCount(3)
      for (const control of ['settings-mode-pass_through', 'ttl-demo', 'settings-reset']) await expect(page.getByTestId(control)).toBeDisabled()
      await matrix(page, size + '-settings-offline')
      await context.setOffline(false)
      await expect(pill).toHaveAttribute('data-state', 'Secure')
      await expect(shield).toHaveAttribute('data-mode', 'enforce')
      await expectedErrors(collector, /ERR_INTERNET_DISCONNECTED|ERR_NETWORK_CHANGED|Failed to fetch|^Failed request: /)

      // Switching reviewer is a full sign-out and sign-in. Signing out raises no error and no expiry notice.
      const signOuts = sent(page, 'POST', /\/auth\/logout$/)
      await page.getByTestId('switch-reviewer').dblclick()
      await expect(page.getByRole('heading', { name: 'Reviewer Sign In', exact: true })).toBeVisible()
      await expect(page.getByTestId('session-ended')).toHaveCount(0)
      expect(signOuts).toHaveLength(1)
      csrf = await authenticate(page, 'operator_bob')
      await expect(page).toHaveURL(/\/settings$/)
      await expect(page.getByTestId('settings-reviewer')).toHaveText('Bob')
      await expect(page.getByTestId('header-operator')).toHaveText('Bob')
      expect(collector.failures, 'No browser error while switching reviewer').toEqual([])

      // A session the server has ended returns to sign-in and keeps the address.
      await mutate(context.request, csrf, '/auth/logout')
      await expect(page.getByTestId('session-ended')).toHaveText('Please sign in again.')
      await expect(page).toHaveURL(/\/settings$/)
      await expectedErrors(collector, /status of 403/)
      csrf = await authenticate(page, 'operator_alice')
      await expect(page.getByTestId('settings-page')).toBeVisible()
      await expect(page.getByTestId('session-ended')).toHaveCount(0)

      expect(collector.external, 'No external requests').toEqual([])
      expect(collector.failures, 'No unexpected console, page or request errors').toEqual([])
    } finally {
      await context.setOffline(false)
      const bootstrap = await (await context.request.get(P + '/auth/csrf')).json() as { csrf_token: string }
      const session = await (await mutate(context.request, bootstrap.csrf_token, '/auth/login', { username: 'operator_alice', password: credentials.operator_alice })).json() as { csrf_token: string }
      await mutate(context.request, session.csrf_token, '/demo/reset')
    }
  })
}
