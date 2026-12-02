// Shared steps for the Settings and Permissions specs.
import { expect } from './fixtures'
import type { Locator, Page } from '@playwright/test'
import { appendFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { P, credentials, evidence, skipLinkIsFirstStop, snapshot, type Collector } from './helpers'
import { fallback, honestyBanned, matches, plainBanned } from '../src/copy/banned'

export type Reviewer = 'operator_alice' | 'operator_bob'

/** Sign in on whatever address is open, without navigating away from it. */
export async function authenticate(page: Page, reviewer: Reviewer) {
  await expect(page.getByRole('heading', { name: 'Reviewer Sign In', exact: true })).toBeVisible()
  await page.getByLabel('Reviewer username', { exact: true }).fill(reviewer)
  await page.getByLabel('Password', { exact: true }).fill(credentials[reviewer])
  const response = page.waitForResponse(r => r.url().endsWith(P + '/auth/login'))
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  return (await (await response).json() as { csrf_token: string }).csrf_token
}

async function press(control: Locator, wanted: boolean) {
  if ((await control.getAttribute('aria-pressed')) !== String(wanted)) await control.click()
  await expect(control).toHaveAttribute('aria-pressed', String(wanted))
}

/**
 * The accessibility checker cannot work out the background behind text in a modal dialog and reports it as
 * incomplete. This resolves it by measuring that text against the dialog's own opaque background.
 */
export async function dialogIsCenteredAndReadable(page: Page, label: string) {
  const measured = await page.getByRole('dialog').evaluate(dialog => {
    const channels = (value: string) => value.match(/[\d.]+/g)!.map(Number)
    const luminance = (rgb: number[]) => {
      const [r, g, b] = rgb.slice(0, 3).map(part => { const unit = part / 255; return unit <= 0.04045 ? unit / 12.92 : ((unit + 0.055) / 1.055) ** 2.4 })
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    const background = channels(getComputedStyle(dialog).backgroundColor)
    const text = [...dialog.querySelectorAll('p')].map(paragraph => {
      const color = channels(getComputedStyle(paragraph).color)
      const [light, dark] = [luminance(color), luminance(background)].sort((a, b) => b - a)
      return Math.round(((light + 0.05) / (dark + 0.05)) * 100) / 100
    })
    const box = dialog.getBoundingClientRect()
    return { opaque: (background[3] ?? 1) === 1, ratios: text, offCenter: Math.max(Math.abs(box.x + box.width / 2 - innerWidth / 2), Math.abs(box.y + box.height / 2 - innerHeight / 2)) }
  })
  const line = `DIALOG CONTRAST ${label} ${JSON.stringify(measured)}`
  console.log(line)
  mkdirSync(evidence, { recursive: true })
  appendFileSync(resolve(evidence, 'axe.stdout.txt'), line + '\n')
  expect(measured.opaque, 'Dialog background is opaque ' + label).toBe(true)
  expect(measured.ratios.length).toBeGreaterThan(0)
  expect(Math.min(...measured.ratios), 'Dialog text contrast ' + label).toBeGreaterThanOrEqual(4.5)
  expect(measured.offCenter, 'Dialog is centered ' + label).toBeLessThanOrEqual(12)
}

/** Checks one state in plain and technical wording, with and without Stage Contrast. */
export async function matrix(page: Page, name: string, dialog?: { open: () => Promise<unknown>; close: () => Promise<unknown> }) {
  const technical = page.getByTestId('technical-toggle'), contrast = page.locator('.contrast-button')
  for (const stage of [false, true]) {
    for (const wording of [false, true]) {
      await press(technical, wording)
      await press(contrast, stage)
      const label = `${name}-${wording ? 'technical' : 'plain'}-${stage ? 'contrast' : 'normal'}`
      await dialog?.open()
      if (dialog) await dialogIsCenteredAndReadable(page, label)
      await snapshot(page, label)
      // A modal dialog makes the page behind it inert, so the skip link is checked on the other states.
      if (dialog) await dialog.close()
      else await skipLinkIsFirstStop(page)
    }
  }
  await press(technical, false)
  await press(contrast, false)
}

/** Browser errors a step caused on purpose: each must match, there must be some, and only those are cleared. */
export async function expectedErrors(collector: Collector, pattern: RegExp) {
  await expect.poll(() => collector.failures.length, { message: 'The deliberate fault is observable' }).toBeGreaterThan(0)
  expect(collector.failures.filter(item => !pattern.test(item)), 'Only the deliberate fault may be reported').toEqual([])
  collector.failures.length = 0
}

/**
 * The shared copy-scan fixture watches one page per test. The second reviewer's page is also checked here against
 * the same banned-term lists, on what is visible when this is called.
 */
export async function visibleCopyIsClean(page: Page) {
  const texts = await page.evaluate(() => {
    const found: string[] = []
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    while (walker.nextNode()) {
      const element = walker.currentNode.parentElement
      if (element && walker.currentNode.textContent?.trim() && !element.closest('script,style,[data-technical],[data-user-content]') && element.getClientRects().length) found.push(walker.currentNode.textContent)
    }
    return found
  })
  expect(texts.length).toBeGreaterThan(0)
  expect(texts.filter(value => matches(value, [...plainBanned, ...honestyBanned]).length || value.includes(fallback)), 'Second reviewer page copy').toEqual([])
}

/** Counts requests the browser really sends to one operator route. */
export function sent(page: Page, method: string, path: RegExp) {
  const seen: string[] = []
  page.on('request', request => { if (request.method() === method && path.test(new URL(request.url()).pathname)) seen.push(request.url()) })
  return seen
}
