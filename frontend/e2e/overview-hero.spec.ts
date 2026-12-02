import { test, expect } from './fixtures'
import { mutate, signIn, snapshot, viewports, watch } from './helpers'

for (const viewport of viewports) {
  const size = `${viewport.width}x${viewport.height}`
  test(`Overview hero artwork, delay pill and header name ${size}`, async ({ page, context }) => {
    const watcher = watch(page, context)
    await page.setViewportSize(viewport)
    const csrf = await signIn(page)
    try {
      await mutate(context.request, csrf, '/demo/reset')
      await expect(page.getByTestId('security-state')).toHaveAttribute('data-state', 'Secure')
      await expect(page.getByTestId('header-operator')).toHaveText('Alice')
      expect(await page.getByTestId('hero-art').getAttribute('aria-hidden')).toBe('true')
      const photo = page.getByTestId('hero-photo')
      await expect(photo).toHaveAttribute('aria-hidden', 'true')
      await expect(photo).toHaveAttribute('draggable', 'false')
      await expect.poll(() => photo.evaluate(element => (element as HTMLImageElement).naturalWidth)).toBe(1426)
      for (const contrastOn of [false, true]) {
        if (contrastOn) await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
        for (const technical of [false, true]) {
          if (technical) await page.getByTestId('technical-toggle').click()
          const pill = page.getByTestId('hero-delay')
          await expect(pill).toHaveText(technical ? /^Measured latency: \d+\.\d (ms|s)$/ : /^Measured delay: \d+\.\d (thousandths of a second|seconds)$/)
          const layout = await pill.evaluate(element => {
            const card = element.closest('.hero-card')!.getBoundingClientRect(), box = element.getBoundingClientRect()
            const art = element.closest('.hero-card')!.querySelector('.hero-art')!.getBoundingClientRect()
            const title = element.parentElement!.querySelector('.hero-state')!.getBoundingClientRect()
            const stage = element.parentElement!
            const photo = stage.querySelector<HTMLImageElement>('.hero-photo')!
            const frame = photo.getBoundingClientRect(), vector = stage.querySelector('.hero-art')!.getBoundingClientRect()
            const overArtwork = getComputedStyle(photo).display !== 'none'
            return {
              artwork: overArtwork ? 'photo' : 'vector',
              inside: box.left >= card.left && box.right <= card.right && box.bottom <= card.bottom,
              clipped: element.scrollWidth > element.clientWidth || element.scrollHeight > element.clientHeight,
              // Label and value+unit must each stay on one line.
              unbroken: [...element.querySelectorAll('span')].every(part => part.getClientRects().length === 1),
              // Photo mode: text sits below the shield (its tip is at 210/358 of the artwork) and inside the artwork.
              // Vector mode: the whole drawing sits above the title.
              placed: overArtwork ? title.top >= frame.top + frame.height * 0.585 && box.bottom <= frame.bottom + 1 && vector.width === 0
                : art.bottom <= title.top && vector.width > 0,
              noOverlap: title.bottom <= box.top + 0.5,
            }
          })
          expect(layout).toEqual({ artwork: contrastOn ? 'vector' : 'photo', inside: true, clipped: false, unbroken: true, placed: true, noOverlap: true })
          await snapshot(page, `hero-${size}-${contrastOn ? 'contrast' : 'normal'}-${technical ? 'technical' : 'plain'}`)
          if (technical) await page.getByTestId('technical-toggle').click()
        }
      }
      // The artwork has a checkmark, so a state that is not secure must never show it.
      await page.getByRole('button', { name: 'Stage Contrast', exact: true }).click()
      await mutate(context.request, csrf, '/settings/protection', { mode: 'pass_through' }, 'PUT')
      await expect(page.getByTestId('security-state')).toHaveAttribute('data-state', 'Protection off')
      await expect(page.getByTestId('hero-photo')).toHaveCount(0)
      await expect(page.getByTestId('hero-art')).toBeVisible()
      await snapshot(page, `hero-${size}-shield-off`)
    } finally { await mutate(context.request, csrf, '/settings/protection', { mode: 'enforce' }, 'PUT'); await mutate(context.request, csrf, '/demo/reset') }
    expect(watcher.failures).toEqual([]); expect(watcher.external).toEqual([])
  })
}

for (const width of [390, 422, 680, 700, 900]) {
  test(`Overview hero text never overlaps at ${width} wide`, async ({ page, context }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const csrf = await signIn(page)
    try {
      await mutate(context.request, csrf, '/demo/reset')
      await expect(page.getByTestId('security-state')).toHaveAttribute('data-state', 'Secure')
      await page.setViewportSize({ width, height: 844 })
      for (const technical of [false, true]) {
        if (technical) await page.getByTestId('technical-toggle').click()
        const layout = await page.getByTestId('hero-delay').evaluate(element => {
          const card = element.closest('.hero-card')!.getBoundingClientRect(), pill = element.getBoundingClientRect()
          const title = element.parentElement!.querySelector('.hero-state')!.getBoundingClientRect()
          const photo = element.parentElement!.querySelector('.hero-photo')!.getBoundingClientRect()
          return { noOverlap: title.bottom <= pill.top + 0.5, inside: pill.left >= card.left && pill.right <= card.right && pill.bottom <= card.bottom, belowShield: title.top >= photo.top + 138,
            unbroken: [...element.querySelectorAll('span')].every(part => part.getClientRects().length === 1) }
        })
        expect(layout).toEqual({ noOverlap: true, inside: true, belowShield: true, unbroken: true })
      }
    } finally { await mutate(context.request, csrf, '/demo/reset') }
  })
}
