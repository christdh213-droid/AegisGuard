// Zoom and reflow: WCAG 2.1 AA 1.4.4 (resize text) and 1.4.10 (reflow). A zoomed browser window is a smaller viewport.
import { test, expect } from './fixtures'
import type { Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { mutate, screenshots, signIn, watch } from './helpers'

// 1280x720 at 150% and 1920x1080 at 200%: the sidebar layout still applies, but it is shorter than its content.
const zoomed = [{ width: 853, height: 480 }, { width: 960, height: 540 }]
// 1280x720 at 200%, and 320 CSS pixels, which is a 1280-pixel window at 400%.
const narrow = [{ width: 640, height: 360 }, { width: 320, height: 568 }]
const screens = ['overview', 'protections', 'reviews', 'presenter', 'activity', 'permissions', 'settings']

// A screen is measured only after its own data is on it: several show their frame, at a smaller size, while loading.
async function loaded(page: Page, screen: string) {
  const shown = (id: string) => expect(page.getByTestId(id).first()).toBeVisible()
  if (screen === 'overview') await shown('security-state')
  if (screen === 'overview') await expect(page.getByTestId('account-balance')).toHaveText(/\d/)
  if (screen === 'protections') { await shown('run-scenario'); await expect(page.getByTestId('arena-balance')).toHaveText(/\d/); await expect(page.getByTestId('run-scenario')).toBeEnabled() }
  if (screen === 'reviews') await shown('review-amount')
  if (screen === 'presenter') await shown('preflight')
  if (screen === 'presenter') await expect(page.getByTestId('preflight').locator('li')).not.toHaveCount(0)
  if (screen === 'activity') { await shown('log-row'); await shown('containment-summary'); await shown('evidence-table') }
  if (screen === 'permissions') {
    await shown('permission-state')
    await expect(page.getByTestId('permission-state')).toHaveAttribute('data-state', 'active')
    await shown('live-permission'); await shown('recipient-row'); await shown('pending-change')
  }
  if (screen === 'settings') {
    await shown('settings-shield-state')
    await expect(page.getByTestId('settings-shield-state')).toHaveAttribute('data-mode', 'enforce')
    await expect(page.getByTestId('ttl-actual')).toHaveAttribute('data-profile', 'standard')
  }
}

async function reflows(page: Page, label: string) {
  await page.evaluate(() => document.fonts.ready)
  const found = await page.evaluate(() => {
    const width = document.documentElement.clientWidth
    // A wide table may scroll inside its own box. The page itself may not.
    const insideScroller = (element: Element) => {
      for (let node = element.parentElement; node && node !== document.body; node = node.parentElement) {
        if (['auto', 'scroll'].includes(getComputedStyle(node).overflowX) && node.scrollWidth > node.clientWidth) return true
      }
      return false
    }
    const outside = [...document.querySelectorAll('body *')].filter(element => {
      const box = element.getBoundingClientRect()
      if (box.width <= 1 || box.height <= 1 || getComputedStyle(element).visibility === 'hidden') return false
      if (box.right <= width + 1 && box.left >= -1) return false
      return !element.closest('svg,[aria-hidden="true"]') && !insideScroller(element)
    })
    return { scrollWidth: document.documentElement.scrollWidth, width, outside: outside.slice(0, 6).map(element => {
      const box = element.getBoundingClientRect()
      return `${element.tagName.toLowerCase()}.${[...element.classList].join('.')} ${Math.round(box.left)}..${Math.round(box.right)}`
    }) }
  })
  console.log('REFLOW ' + label + ' ' + JSON.stringify(found))
  mkdirSync(screenshots, { recursive: true })
  await page.screenshot({ path: resolve(screenshots, 'reflow-' + label.replaceAll(' ', '-') + '.png'), fullPage: true, animations: 'disabled' })
  expect.soft(found.scrollWidth, 'The page scrolls sideways: ' + label).toBeLessThanOrEqual(found.width)
  expect.soft(found.outside, 'Content is off the side of the screen: ' + label).toEqual([])
}

for (const viewport of zoomed) {
  const size = `${viewport.width}x${viewport.height}`
  test(`Zoomed window keeps every sidebar link reachable ${size}`, async ({ page, context }) => {
    const watcher = watch(page, context)
    await page.setViewportSize(viewport)
    const csrf = await signIn(page)
    try {
      await mutate(context.request, csrf, '/demo/reset')
      await expect(page.getByTestId('security-state')).toBeVisible()
      // A script can also scroll a box that clips its content, so check that a person can scroll this one.
      expect.soft(await page.locator('.sidebar').evaluate(node => node.scrollHeight <= node.clientHeight || ['auto', 'scroll'].includes(getComputedStyle(node).overflowY)), 'A taller sidebar scrolls').toBe(true)
      for (const target of [...screens.map(screen => `[data-testid="nav-${screen}"]`), '.sidebar .connection']) {
        const element = page.locator(target)
        // Focus does what Tab does: it scrolls any scrollable ancestor. Nothing here can move a box that cannot scroll.
        await element.evaluate(node => { const item = node as HTMLElement; item.focus(); item.scrollIntoView({ block: 'nearest' }) })
        const shown = await element.evaluate(node => {
          const box = node.getBoundingClientRect()
          const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)
          return { top: Math.round(box.top), bottom: Math.round(box.bottom), height: innerHeight, onTop: node.contains(hit) }
        })
        console.log(`REACH ${size} ${target} ${JSON.stringify(shown)}`)
        expect.soft(shown.bottom <= shown.height && shown.top >= 0 && shown.onTop, `${target} can be brought fully on screen at ${size}`).toBe(true)
      }
      const settings = page.getByTestId('nav-settings')
      await settings.focus()
      await page.keyboard.press('Enter')
      await expect.soft(page).toHaveURL(/\/settings$/)
    } finally { await mutate(context.request, csrf, '/demo/reset') }
    expect(watcher.failures).toEqual([]); expect(watcher.external).toEqual([])
  })
}

for (const viewport of narrow) {
  const size = `${viewport.width}x${viewport.height}`
  test(`Every screen reflows without sideways scrolling ${size}`, async ({ page, context }) => {
    test.setTimeout(240_000)
    const watcher = watch(page, context)
    await page.setViewportSize(viewport)
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Reviewer Sign In', exact: true })).toBeVisible()
    await reflows(page, `${size} sign-in`)
    const csrf = await signIn(page)
    try {
      await mutate(context.request, csrf, '/demo/reset')
      await mutate(context.request, csrf, '/simulations/benign', {})
      await mutate(context.request, csrf, '/simulations/indirect-injection', {})
      // A waiting recipient change with a long unbroken account, so the Permissions lists are all on screen. It stays in the isolated state.
      await mutate(context.request, csrf, '/payees/proposals', { operation: 'upsert', iban: `REFLOW${size}UNBROKENACCOUNTNUMBER000000000000000000`, display_name: 'A long practice recipient name that has to wrap', expected_revision: 0 })
      for (const mode of ['plain', 'technical']) {
        if (mode === 'technical') await page.getByTestId('technical-toggle').click()
        for (const screen of screens) {
          await page.getByTestId(`nav-${screen}`).click()
          await loaded(page, screen)
          await reflows(page, `${size} ${screen} ${mode}`)
        }
      }
      // The two Permissions parts that only appear on request: the rename form and the grant dialog.
      await page.getByTestId('nav-permissions').click()
      await loaded(page, 'permissions')
      await page.getByTestId('edit-recipient').first().click()
      await expect(page.getByTestId('edit-name')).toBeVisible()
      await reflows(page, `${size} permissions rename form`)
      await page.getByTestId('tool-get_balance').check()
      await page.getByTestId('cap-input').fill('100.00')
      await page.getByTestId('review-permission').click()
      await expect(page.getByRole('dialog')).toBeVisible()
      await reflows(page, `${size} permissions grant dialog`)
      await page.getByTestId('cancel-mint').click()
      await page.getByTestId('nav-settings').click()
      await loaded(page, 'settings')
      await page.getByTestId('settings-reset').click()
      await expect(page.getByRole('dialog')).toBeVisible()
      await reflows(page, `${size} settings reset dialog`)
      await page.getByTestId('settings-cancel-reset').click()
    } finally { await mutate(context.request, csrf, '/demo/reset') }
    expect(watcher.failures).toEqual([]); expect(watcher.external).toEqual([])
  })
}
