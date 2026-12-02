import { expect } from './fixtures'
import type { APIRequestContext, BrowserContext, Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { appendFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { credentials, evidenceDirectory } from './environment'

export { credentials }
export const P = '/operator-api'
export const screenshots = resolve('e2e/screenshots')
export const evidence = evidenceDirectory
export const viewports = [{ width: 1920, height: 1080 }, { width: 1440, height: 900 }, { width: 1280, height: 720 }]
export const hostile = '<img src=x onerror="window.__gateBXss=true"><script>window.__gateBXss=true</script>\u001b[31m'

export type Collector = { failures: string[]; external: string[]; allowOffline: () => void }

// Unexpected console/page/request errors, bypassed proxies and external assets all fail the run.
export function watch(page: Page, context: BrowserContext): Collector {
  const failures: string[] = [], external: string[] = []
  page.on('pageerror', error => failures.push(error.message))
  page.on('console', message => { if (message.type() === 'error') failures.push(message.text()) })
  page.on('requestfailed', request => { if (request.failure()?.errorText !== 'net::ERR_ABORTED') failures.push('Failed request: ' + request.url()) })
  page.on('request', request => {
    const url = new URL(request.url())
    if (['18100', '18101', '18102', '8000', '8001', '8002'].includes(url.port)) failures.push('Browser bypassed operator proxy: ' + url.href)
  })
  void context.route(url => !['127.0.0.1', 'localhost'].includes(url.hostname), async route => { external.push(route.request().url()); await route.abort() })
  return { failures, external, allowOffline: () => undefined }
}

export async function signIn(page: Page) {
  await page.goto('/')
  await page.getByLabel('Reviewer username', { exact: true }).fill('operator_alice')
  await page.getByLabel('Password', { exact: true }).fill(credentials.operator_alice)
  const login = page.waitForResponse(r => r.url().endsWith(P + '/auth/login'))
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  return (await (await login).json() as { csrf_token: string }).csrf_token
}

export async function mutate(api: APIRequestContext, csrf: string, path: string, data: object = {}, method = 'POST') {
  const response = await api.fetch(P + path, { method, data, headers: { 'x-csrf-token': csrf } })
  expect(response.status(), await response.text()).toBe(200)
  return response
}

export async function fetchJson<T>(api: APIRequestContext, path: string): Promise<T> {
  const response = await api.get(P + path)
  expect(response.status(), await response.text()).toBe(200)
  return response.json() as Promise<T>
}

// Accessibility, overflow and minimum text size (14px body, 12px compact labels), plus a gitignored screenshot.
export async function snapshot(page: Page, name: string) {
  mkdirSync(screenshots, { recursive: true }); mkdirSync(evidence, { recursive: true })
  await page.evaluate(() => document.fonts.ready)
  await page.evaluate(() => scrollTo({ top: 0, behavior: 'instant' }))
  await page.mouse.move(0, 0)
  const result = await new AxeBuilder({ page }).analyze()
  const line = 'AXE ' + name + ' ' + JSON.stringify({ violations: result.violations, incomplete: result.incomplete })
  console.log(line)
  appendFileSync(resolve(evidence, 'axe.stdout.txt'), line + '\n')
  expect(result.violations, 'axe violations ' + name).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), 'horizontal overflow ' + name).toBe(false)
  const tooSmall = await page.evaluate(() => {
    const findings: string[] = []
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    while (walker.nextNode()) {
      const node = walker.currentNode, element = node.parentElement
      if (!element || !node.textContent?.trim() || element.closest('script,style,svg,[data-technical],[data-user-content]') || !element.getClientRects().length) continue
      const minimum = element.closest('.eyebrow,.layer-number,.status-pill,.nav-count,.sidebar-heading,.countdown,.step-status,.bonus-badge') ? 12 : 14
      if (parseFloat(getComputedStyle(element).fontSize) < minimum) findings.push(node.textContent + ' ' + getComputedStyle(element).fontSize)
    }
    return findings
  })
  expect(tooSmall, 'Body >=14px, compact labels >=12px: ' + name).toEqual([])
  await page.screenshot({ path: resolve(screenshots, name + '.png'), fullPage: true, animations: 'disabled' })
}

export async function skipLinkIsFirstStop(page: Page) {
  const link = page.getByTestId('skip-link')
  await page.evaluate(() => { document.body.tabIndex = -1; document.body.focus() })
  expect(await link.evaluate(element => getComputedStyle(element).clipPath)).toBe('inset(50%)')
  await page.keyboard.press('Tab')
  await expect(link).toBeFocused()
  expect(await link.evaluate(element => { const r = element.getBoundingClientRect(); return r.x >= 0 && r.y >= 0 && r.right <= innerWidth && r.bottom <= innerHeight && element.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)) })).toBe(true)
}

export const money = (minor: number) => new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(minor / 100)
