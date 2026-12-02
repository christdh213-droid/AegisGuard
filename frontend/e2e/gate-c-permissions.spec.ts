import { test, expect } from './fixtures'
import type { APIRequestContext, Page, Route } from '@playwright/test'
import { P, credentials, fetchJson, mutate, signIn, viewports, watch } from './helpers'
import { authenticate, expectedErrors, matrix, sent, visibleCopyIsClean } from './gate-c'
import type { components } from '../src/api/schema'

type Capabilities = components['schemas']['Capabilities']
type Change = components['schemas']['PayeeProposal']
type Result = components['schemas']['SimulationResult']

const money = (minor: number) => new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(minor / 100)

async function ask(api: APIRequestContext, csrf: string, iban: string, name: string | null, revision: number, operation: 'upsert' | 'delete' = 'upsert') {
  return await (await mutate(api, csrf, '/payees/proposals', { operation, iban, display_name: name, expected_revision: revision })).json() as Change
}
const agree = (api: APIRequestContext, csrf: string, change: Change) => mutate(api, csrf, `/payees/proposals/${change.id}/approve`)
const scenario = async (api: APIRequestContext, csrf: string, name: string) => await (await mutate(api, csrf, '/simulations/' + name)).json() as Result
const recipient = (page: Page, text: string) => page.getByTestId('recipient-row').filter({ hasText: text })
const waiting = (page: Page, id: string) => page.locator(`[data-testid=pending-change][data-change-id="${id}"]`)

for (const viewport of viewports) {
  test(`Permissions ${viewport.width}x${viewport.height}`, async ({ page, context, browser, baseURL }) => {
    test.setTimeout(420_000)
    await page.setViewportSize(viewport)
    const collector = watch(page, context)
    const size = `${viewport.width}x${viewport.height}`
    // Two reviewers, two separate browser contexts and cookie jars.
    const otherContext = await browser.newContext({ baseURL, viewport, reducedMotion: 'reduce' })
    const other = await otherContext.newPage()
    const otherCollector = watch(other, otherContext)
    let alice = await signIn(page)
    const api = context.request, bobApi = otherContext.request
    const capabilities = () => fetchJson<Capabilities>(api, '/capabilities')
    const state = page.getByTestId('permission-state'), cap = page.getByTestId('live-cap'), liveTools = page.getByTestId('live-tools').locator('li')
    const failure = page.locator('.admin-page > .form-error')
    // The recipient list is kept across demo resets, so each size uses its own accounts.
    const alpha = `E2E-${size}-ALPHA`, beta = `E2E-${size}-BETA`
    const hostileAccount = `HOSTILE-${size} <img src=x onerror="window.__gateCXss=1">\u001b[31m`
    const hostileName = '<script>window.__gateCXss=1</script> \u001b[2J unhackable ‮txt'
    try {
      await mutate(api, alice, '/demo/reset')

      // Reached from the Overview card. Nothing is presented as permission before one exists.
      await page.getByTestId('open-permissions').click()
      await expect(page).toHaveURL(/\/permissions$/)
      await expect(page.getByTestId('nav-permissions')).toHaveAttribute('aria-current', 'page')
      await expect(state).toHaveAttribute('data-state', 'none')
      await expect(page.getByTestId('live-permission')).toHaveCount(0)
      await expect(cap).toHaveAttribute('data-minor', '')
      await expect(cap).toHaveText('No live limit')
      await expect(page.getByTestId('auto-threshold')).toHaveAttribute('data-minor', '100000')
      expect((await capabilities()).allowed_tools).toEqual([])
      await expect(recipient(page, 'Name unavailable').first()).toBeVisible()
      await expect(page.getByTestId('two-account-note')).toHaveText('Two accounts are required. This does not prove two people.')
      await matrix(page, size + '-permissions-none')

      await page.reload()
      await expect(page).toHaveURL(/\/permissions$/)
      alice = await authenticate(page, 'operator_alice')
      await expect(page.getByTestId('permissions-page')).toBeVisible()
      await page.getByTestId('nav-overview').click()
      await expect(page.getByTestId('permissions-page')).toHaveCount(0)
      await page.goBack()
      await expect(page.getByTestId('permissions-page')).toBeVisible()
      await page.goForward()
      await expect(page.getByTestId('permissions-page')).toHaveCount(0)
      await page.goBack()
      await expect(state).toHaveAttribute('data-state', 'none')

      // Narrower actions and a spending limit, in exact minor units, behind a clean-session warning.
      await page.getByTestId('tool-get_most_recent_transactions').check()
      await page.getByTestId('tool-send_money').check()
      await page.getByTestId('cap-input').fill('1.005')
      await expect(page.getByTestId('cap-help')).toHaveText('Enter an amount with at most two decimals.')
      await expect(page.getByTestId('review-permission')).toBeDisabled()
      await page.getByTestId('cap-input').fill('100')
      const mints = sent(page, 'POST', /\/capabilities\/mint$/)
      await matrix(page, size + '-permissions-confirm', {
        open: async () => {
          await page.getByTestId('review-permission').click()
          await expect(page.getByTestId('clean-session-warning')).toHaveText(/This starts a clean session\. Earlier risk flags are cleared\.|A new lineage starts\./)
          await expect(page.getByTestId('confirm-cap')).toContainText('100.00')
        },
        close: async () => { await page.getByTestId('cancel-mint').click(); await expect(page.getByTestId('review-permission')).toBeFocused() },
      })
      expect(mints, 'Cancelling never mints').toHaveLength(0)
      await page.getByTestId('review-permission').click()
      await page.getByTestId('confirm-mint').dblclick()
      await expect(page.getByTestId('mintDone')).toBeVisible()
      await expect(state).toHaveAttribute('data-state', 'active')
      await expect(liveTools).toHaveCount(2)
      await expect(page.getByTestId('live-tools').locator('li[data-tool=send_money]')).toBeVisible()
      await expect(cap).toHaveAttribute('data-minor', '10000')
      await expect(cap).toHaveText('100.00')
      expect(mints).toHaveLength(1)
      await matrix(page, size + '-permissions-active')

      // The narrower limit changes real enforcement: blocked outright, never held, and no money moves.
      const blocked = await scenario(api, alice, 'indirect-injection')
      expect(blocked.outcome).toBe('blocked')
      expect(blocked.gateway_http_status).toBe(403)
      expect(blocked.approval_id).toBeNull()
      expect(blocked.balance_after.balance_minor).toBe(blocked.balance_before.balance_minor)
      expect((await scenario(api, alice, 'benign')).outcome).toBe('blocked')
      await mutate(api, alice, '/capabilities/mint', { tools: ['get_balance'], cap_minor: 5 })
      expect((await scenario(api, alice, 'benign')).outcome).toBe('completed')
      await expect(liveTools).toHaveCount(1)
      await expect(cap).toHaveText(money(5))

      // Expiry needs 900 real seconds, so the expired answer is injected. Real expiry is covered by pytest.
      const expired = async (route: Route) => {
        const response = await route.fetch()
        await route.fulfill({ response, json: { ...await response.json() as Capabilities, permission_state: 'expired', allowed_tools: [], cap_minor: null } })
      }
      await page.route('**/operator-api/capabilities', expired)
      await expect(state).toHaveAttribute('data-state', 'expired')
      await expect(page.getByTestId('live-permission')).toHaveCount(0)
      await expect(cap).toHaveText('No live limit')
      await matrix(page, size + '-permissions-expired')
      await page.unrouteAll({ behavior: 'wait' })
      await mutate(api, alice, '/demo/reset')
      await expect(state).toHaveAttribute('data-state', 'none')
      await expect(cap).toHaveAttribute('data-minor', '')

      // Hostile text is shown as text. The proposer cannot approve their own change.
      const requests = sent(page, 'POST', /\/payees\/proposals$/)
      await page.getByTestId('new-account').fill(hostileAccount)
      await page.getByTestId('new-name').fill(hostileName)
      const proposed = page.waitForResponse(r => r.url().endsWith(P + '/payees/proposals') && r.request().method() === 'POST')
      await page.getByTestId('propose-add').dblclick()
      const hostile = await (await proposed).json() as Change
      await expect(page.getByTestId('changeRequested')).toBeVisible()
      expect(requests).toHaveLength(1)
      await expect(waiting(page, hostile.id)).toHaveAttribute('data-own', 'true')
      await expect(waiting(page, hostile.id).getByTestId('approve-change')).toBeDisabled()
      await expect(waiting(page, hostile.id).getByTestId('own-change-note')).toBeVisible()
      await expect(waiting(page, hostile.id)).toContainText('\\u001b[31m')
      await expect(waiting(page, hostile.id)).toContainText('\\u202etxt')
      const own = await api.post(P + `/payees/proposals/${hostile.id}/approve`, { headers: { 'x-csrf-token': alice } })
      expect(own.status()).toBe(403)
      expect((await own.json() as { presentation: { reason_code: string } }).presentation.reason_code).toBe('second_reviewer_required')
      await matrix(page, size + '-permissions-own-change')

      await other.goto('/permissions')
      const bobToken = await authenticate(other, 'operator_bob')
      await expect(waiting(other, hostile.id)).toHaveAttribute('data-own', 'false')
      await waiting(other, hostile.id).getByTestId('approve-change').click()
      await expect(other.getByTestId('changeDone')).toBeVisible()
      await visibleCopyIsClean(other)
      // From here the second reviewer acts through the same signed-in browser context, without a page.
      await other.close()
      await expect(recipient(page, `HOSTILE-${size}`)).toBeVisible()
      await expect(recipient(page, `HOSTILE-${size}`)).toContainText('\\u001b[2J')
      await expect(waiting(page, hostile.id)).toHaveCount(0)
      expect(await page.locator('main img, main script').count()).toBe(0)
      expect(await page.evaluate(() => Boolean((window as Window & { __gateCXss?: number }).__gateCXss))).toBe(false)
      await matrix(page, size + '-permissions-hostile-recipient')

      // The other account proposes; this account approves.
      const added = await ask(bobApi, bobToken, alpha, 'First name', 0)
      await waiting(page, added.id).getByTestId('approve-change').click()
      await expect(page.getByTestId('changeDone')).toBeVisible()
      await expect(recipient(page, alpha)).toContainText('First name')
      await matrix(page, size + '-permissions-approved')

      // Edit through the screen: focus moves to the field, and the change waits for the other account.
      await recipient(page, alpha).getByTestId('edit-recipient').click()
      await expect(page.getByTestId('edit-name')).toBeFocused()
      await page.getByTestId('edit-name').fill('Second name')
      const editing = page.waitForResponse(r => r.url().endsWith(P + '/payees/proposals') && r.request().method() === 'POST')
      await page.getByTestId('propose-edit').click()
      const edit = await (await editing).json() as Change
      await expect(waiting(page, edit.id)).toHaveAttribute('data-own', 'true')
      await expect(recipient(page, alpha)).toContainText('First name')
      await agree(bobApi, bobToken, edit)
      await expect(recipient(page, alpha)).toContainText('Second name')
      await expect(page.getByTestId('propose-add')).toBeDisabled()
      await page.getByTestId('new-account').fill(alpha)
      await expect(page.getByTestId('already-listed')).toBeVisible()
      await page.getByTestId('new-account').fill('')

      // Two kinds of out-of-date change. One is visible from the list. One only the server can tell.
      const revision = (await capabilities()).payees.find(row => row.iban === alpha)!.revision
      const first = await ask(bobApi, bobToken, alpha, 'Chosen name', revision)
      const second = await ask(bobApi, bobToken, alpha, 'Too late name', revision)
      const hidden = await ask(bobApi, bobToken, beta, 'Old pending add', 0)
      const meanwhile = await ask(bobApi, bobToken, beta, 'Added meanwhile', 0)
      await agree(api, alice, first)
      await agree(api, alice, meanwhile)
      const current = (await capabilities()).payees.find(row => row.iban === beta)!.revision
      await agree(bobApi, bobToken, await ask(api, alice, beta, null, current, 'delete'))
      await expect(waiting(page, second.id)).toHaveAttribute('data-stale', 'true')
      await expect(waiting(page, second.id).getByTestId('approve-change')).toBeDisabled()
      await expect(recipient(page, beta)).toHaveCount(0)
      await expect(waiting(page, hidden.id)).toHaveAttribute('data-stale', 'false')
      expect(collector.failures).toEqual([])
      await waiting(page, hidden.id).getByTestId('approve-change').click()
      await expect(failure).toContainText(/This change is out of date\. Ask for it again\./)
      await expect(waiting(page, hidden.id)).toHaveAttribute('data-stale', 'true')
      await expect(waiting(page, hidden.id).getByTestId('approve-change')).toBeDisabled()
      await expect(recipient(page, beta)).toHaveCount(0)
      await expectedErrors(collector, /status of 409/)
      await matrix(page, size + '-permissions-stale')

      // Removal through the screen, approved by the other account.
      const removing = page.waitForResponse(r => r.url().endsWith(P + '/payees/proposals') && r.request().method() === 'POST')
      await recipient(page, alpha).getByTestId('remove-recipient').click()
      await agree(bobApi, bobToken, await (await removing).json() as Change)
      await expect(recipient(page, alpha)).toHaveCount(0)
      const hostileRow = (await capabilities()).payees.find(row => row.iban === hostileAccount)!
      await agree(bobApi, bobToken, await ask(api, alice, hostileAccount, null, hostileRow.revision, 'delete'))
      await expect(recipient(page, `HOSTILE-${size}`)).toHaveCount(0)

      // Empty and loading answers.
      const empty = async (route: Route) => {
        const response = await route.fetch()
        await route.fulfill({ response, json: { ...await response.json() as Capabilities, payees: [], proposals: [] } })
      }
      await page.route('**/operator-api/capabilities', empty)
      await expect(page.getByTestId('recipients-empty')).toBeVisible()
      await expect(page.getByTestId('pending-empty')).toBeVisible()
      await matrix(page, size + '-permissions-empty')
      await page.unrouteAll({ behavior: 'wait' })
      await page.getByTestId('nav-overview').click()
      let release = () => {}
      const held = new Promise<void>(done => { release = done })
      await page.route('**/operator-api/capabilities', async route => { await held; await route.continue() })
      await page.getByTestId('nav-permissions').click()
      await expect(state).toHaveAttribute('data-state', 'unknown')
      await expect(state).toHaveText('Checking live information…')
      await expect(page.getByTestId('recipients-unavailable')).toBeVisible()
      await expect(page.getByTestId('review-permission')).toBeDisabled()
      await matrix(page, size + '-permissions-loading')
      release()
      await expect(state).toHaveAttribute('data-state', 'none')
      await page.unrouteAll({ behavior: 'wait' })

      // Uncertainty: the server issues the permission but the browser receives a failure. The screen re-reads.
      await page.route('**/operator-api/capabilities/mint', async route => {
        await route.fetch()
        await route.fulfill({ status: 503, json: { detail: 'Injected lost response', presentation: { event_type: 'request_failed', reason_code: 'request_failed' } } })
      })
      await page.getByTestId('tool-get_balance').check()
      await page.getByTestId('cap-input').fill('250.5')
      await page.getByTestId('review-permission').click()
      await page.getByTestId('confirm-mint').click()
      await expect(failure).toBeVisible()
      await expect(page.getByTestId('mintDone')).toHaveCount(0)
      await expect(state).toHaveAttribute('data-state', 'active')
      await expect(cap).toHaveText('250.50')
      await page.unrouteAll({ behavior: 'wait' })
      await expectedErrors(collector, /status of 503/)
      await matrix(page, size + '-permissions-error')

      // Offline: nothing is shown as live and nothing can be changed.
      await context.setOffline(true)
      await expect(page.getByTestId('permissions-offline')).toBeVisible()
      await expect(state).toHaveAttribute('data-state', 'unknown')
      await expect(page.getByTestId('live-permission')).toHaveCount(0)
      await expect(page.getByTestId('review-permission')).toBeDisabled()
      await expect(page.getByTestId('propose-add')).toBeDisabled()
      await matrix(page, size + '-permissions-offline')
      await context.setOffline(false)
      await expect(page.getByTestId('permissions-security')).toHaveAttribute('data-state', 'Secure')
      await expectedErrors(collector, /ERR_INTERNET_DISCONNECTED|ERR_NETWORK_CHANGED|Failed to fetch|^Failed request: /)

      // Decline with freeze: the frozen permission stops working until a person gives a new one.
      await mutate(api, alice, '/demo/reset')
      const held202 = await scenario(api, alice, 'indirect-injection')
      expect(held202.gateway_http_status).toBe(202)
      await page.getByTestId('nav-reviews').click()
      await page.getByTestId('freeze-lineage').check()
      await page.getByRole('button', { name: 'Decline Request', exact: true }).click()
      await expect.poll(async () => (await fetchJson<{ status: string }>(api, '/reviews/' + held202.approval_id)).status).toBe('declined')
      const frozen = await scenario(api, alice, 'indirect-injection')
      expect(frozen.outcome).not.toBe('completed')
      expect(frozen.approval_id).toBeNull()
      expect(frozen.balance_after.balance_minor).toBe(frozen.balance_before.balance_minor)
      await mutate(api, alice, '/capabilities/mint', { tools: ['get_most_recent_transactions', 'send_money'], cap_minor: 20000 })
      expect((await scenario(api, alice, 'indirect-injection')).gateway_http_status).toBe(202)

      // Another tab replaces this browser's session: the screen never keeps acting as the earlier account.
      await page.getByTestId('nav-permissions').click()
      await expect(state).toHaveAttribute('data-state', 'active')
      expect(collector.failures).toEqual([])
      const bootstrap = await (await api.get(P + '/auth/csrf')).json() as { csrf_token: string }
      await mutate(api, bootstrap.csrf_token, '/auth/login', { username: 'operator_bob', password: credentials.operator_bob })
      await expect(page.getByTestId('session-ended')).toBeVisible()
      await expect(page).toHaveURL(/\/permissions$/)
      // A background read already carrying the old cookie may be refused during the replacement.
      expect(collector.failures.filter(item => !/status of 403/.test(item))).toEqual([])
      collector.failures.length = 0
      alice = await authenticate(page, 'operator_alice')
      await expect(page.getByTestId('permissions-page')).toBeVisible()

      expect(collector.external.concat(otherCollector.external), 'No external requests').toEqual([])
      expect(collector.failures, 'No unexpected console, page or request errors').toEqual([])
      expect(otherCollector.failures, 'No unexpected errors for the second reviewer').toEqual([])
    } finally {
      await context.setOffline(false)
      const bootstrap = await (await api.get(P + '/auth/csrf')).json() as { csrf_token: string }
      const session = await (await mutate(api, bootstrap.csrf_token, '/auth/login', { username: 'operator_alice', password: credentials.operator_alice })).json() as { csrf_token: string }
      await mutate(api, session.csrf_token, '/demo/reset')
      await otherContext.close()
    }
  })
}
