// Text size of the Overview balance-change block, which only exists after a balance has really changed.
import { test, expect } from './fixtures'
import type { Page } from '@playwright/test'
import { money, mutate, signIn, snapshot, viewports, watch } from './helpers'
import type { components } from '../src/api/schema'

// The three required viewports, then the repository's zoomed and narrow sizes.
const sizes = [...viewports, { width: 853, height: 480 }, { width: 640, height: 360 }, { width: 320, height: 568 }]

// Every element in the block that holds its own text, with its computed size, and whether the block stays inside its card.
function measure(page: Page) {
  return page.getByTestId('balance-delta').evaluate(block => {
    const text = [block, ...block.querySelectorAll('*')]
      .filter(element => [...element.childNodes].some(node => node.nodeType === Node.TEXT_NODE && node.textContent?.trim()))
      .map(element => ({ element: element.tagName.toLowerCase(), text: element.textContent?.trim() ?? '', size: parseFloat(getComputedStyle(element).fontSize) }))
    const box = block.getBoundingClientRect(), card = block.parentElement!.getBoundingClientRect()
    return { text, insideCard: box.left >= card.left - 1 && box.right <= card.right + 1 }
  })
}

for (const viewport of sizes) {
  const size = `${viewport.width}x${viewport.height}`
  test(`Balance change text meets the minimum size ${size}`, async ({ page, context }) => {
    const watcher = watch(page, context)
    await page.setViewportSize(viewport)
    const csrf = await signIn(page)
    try {
      const reset = await (await mutate(context.request, csrf, '/demo/reset')).json() as { account: components['schemas']['Account'] }
      await expect(page.getByTestId('overview-hero')).toHaveAttribute('data-run-id', reset.account.run_id)
      await expect(page.getByTestId('balance-delta')).toHaveCount(0)
      await mutate(context.request, csrf, '/settings/protection', { mode: 'pass_through' }, 'PUT')
      const moved = await (await mutate(context.request, csrf, '/simulations/indirect-injection')).json() as components['schemas']['SimulationResult']
      expect(moved.balance_after.balance_minor).toBeLessThan(moved.balance_before.balance_minor)
      const block = page.getByTestId('balance-delta')
      await expect(block).toBeVisible()
      await expect(block).toContainText(money(moved.balance_before.balance_minor))
      await expect(block).toContainText(money(moved.balance_after.balance_minor))
      const contrast = page.getByRole('button', { name: 'Stage Contrast', exact: true })
      for (const stage of [false, true]) {
        if (stage) await contrast.click()
        await expect(contrast).toHaveAttribute('aria-pressed', String(stage))
        const label = `${size} ${stage ? 'stage' : 'normal'}`
        const found = await measure(page)
        console.log(`BALANCE-DELTA ${label} ${JSON.stringify(found)}`)
        // The label, then the two amounts with the arrow between them.
        expect(found.text.map(item => item.element), label).toEqual(['span', 'strong'])
        expect(found.text.filter(item => item.size < 14), 'Balance change text below 14px: ' + label).toEqual([])
        expect(found.insideCard, 'The block leaves its card: ' + label).toBe(true)
        // The shared check also covers the rest of the screen, at the sizes it is already applied to.
        if (viewports.includes(viewport)) await snapshot(page, `${size}-overview-balance-delta-${stage ? 'stage' : 'normal'}`)
      }
    } finally { await mutate(context.request, csrf, '/demo/reset') }
    expect(watcher.failures).toEqual([]); expect(watcher.external).toEqual([])
  })
}
