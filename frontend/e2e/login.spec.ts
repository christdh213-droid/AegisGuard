import { expect, test } from './fixtures'
import AxeBuilder from '@axe-core/playwright'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { credentials } from './environment'

const screenshots = resolve('e2e/screenshots')

for (const viewport of [{ width: 1920, height: 1080 }, { width: 1440, height: 900 }, { width: 390, height: 844 }]) {
  test(`operator sign-in ${viewport.width}x${viewport.height}`, async ({ page, context }) => {
    const resetBootstrap = await context.request.get('/operator-api/auth/csrf')
    const csrf = (await resetBootstrap.json() as { csrf_token: string }).csrf_token
    const session = await context.request.post('/operator-api/auth/login', { data: { username: 'operator_alice', password: credentials.operator_alice }, headers: { 'x-csrf-token': csrf } })
    expect(session.status()).toBe(200)
    const sessionCsrf = (await session.json() as { csrf_token: string }).csrf_token
    expect((await context.request.post('/operator-api/demo/reset', { headers: { 'x-csrf-token': sessionCsrf } })).status()).toBe(200)
    await page.setViewportSize(viewport)
    const errors: string[] = []
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
    page.on('pageerror', error => errors.push(error.message))
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Reviewer Sign In', exact: true })).toBeVisible()
    await expect(page.getByText('AegisGate Workspace Security', { exact: true })).toBeVisible()
    await expect(page.getByLabel('Reviewer username', { exact: true })).toBeEmpty()
    await expect(page.getByLabel('Password', { exact: true })).toBeEmpty()
    await page.evaluate(() => document.fonts.ready)
    const results = await new AxeBuilder({ page }).analyze()
    console.log('LOGIN AXE ' + JSON.stringify({ viewport, violations: results.violations, incomplete: results.incomplete }))
    expect(results.violations).toEqual([])
    expect(results.incomplete.filter(rule => rule.id === 'color-contrast')).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)).toBe(false)
    expect(await page.evaluate(() => document.getAnimations().filter(animation => animation.playState === 'running').length)).toBe(0)
    mkdirSync(screenshots, { recursive: true })
    await page.screenshot({ path: resolve(screenshots, `login-${viewport.width}x${viewport.height}.png`), animations: 'disabled' })
    if (viewport.width === 1920) await page.screenshot({ path: resolve(screenshots, 'login.png'), animations: 'disabled' })
    await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Stage Contrast', exact: true })).toHaveAttribute('aria-pressed', 'true')
    const contrast = await new AxeBuilder({ page }).analyze()
    console.log('LOGIN STAGE AXE ' + JSON.stringify({ viewport, violations: contrast.violations, incomplete: contrast.incomplete }))
    expect(contrast.violations).toEqual([])
    expect(contrast.incomplete.filter(rule => rule.id === 'color-contrast')).toEqual([])
    await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
    if (viewport.width === 1920) {
      await page.emulateMedia({ reducedMotion: 'no-preference' })
      await expect.poll(() => page.locator('.scene-shield').evaluate(element => getComputedStyle(element).transform)).not.toBe('none')
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await expect.poll(() => page.locator('.scene-shield').evaluate(element => getComputedStyle(element).transform)).toBe('none')
      expect(await page.evaluate(() => document.getAnimations().filter(animation => animation.playState === 'running').length)).toBe(0)
    }
    await page.getByLabel('Reviewer username', { exact: true }).fill('operator_alice')
    await page.getByLabel('Password', { exact: true }).fill(credentials.operator_alice)
    const bootstrap = page.waitForResponse(response => response.url().endsWith('/operator-api/auth/csrf'))
    const authenticated = page.waitForResponse(response => response.url().endsWith('/operator-api/auth/login'))
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    expect((await bootstrap).status()).toBe(200)
    const response = await authenticated
    expect(response.status()).toBe(200)
    expect(response.request().headers()['x-csrf-token']).toBeTruthy()
    expect((await context.cookies()).find(cookie => cookie.name === 'aegis_operator')).toMatchObject({ httpOnly: true, sameSite: 'Lax' })
    await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible()
    expect(errors).toEqual([])
  })
}
