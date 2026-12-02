import { test as base, expect } from '@playwright/test'
import { plainBanned, honestyBanned, fallback } from '../src/copy/banned'
export { expect }
export const test = base.extend<{ copyScan: void }>({
  copyScan: [async ({ page }, use) => {
    const failures: unknown[] = []
    let batches = 0
    await page.exposeBinding('__copyScan', (_source, batch: { findings: unknown[] }) => {
      batches++
      failures.push(...batch.findings)
      expect(batch.findings, 'MutationObserver copy/honesty/fallback scan').toEqual([])
    })
    page.on('pageerror', error => { throw error })
    await page.addInitScript(({ plainBanned, honestyBanned, fallback }) => {
      const send = (window as unknown as { __copyScan: (batch: unknown) => Promise<void> }).__copyScan
      const match = (value: string, terms: string[]) => terms.filter(term => new RegExp('(?<![\\p{L}\\p{N}_])' + term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![\\p{L}\\p{N}_])','iu').test(value))
      const scan = (roots: Node[], detached = false, oldValues: { node: Element; text: string }[] = []) => {
        const findings: unknown[] = []
        const technical = document.querySelector('[data-copy-mode]')?.getAttribute('data-copy-mode') === 'technical'
        const check = (element: Element, value: string, source: string) => {
          if (!value.trim() || element.closest('script,style,[data-user-content]')) return
          const visible = detached && !element.isConnected || element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden' && getComputedStyle(element).display !== 'none'
          const honesty = match(value, honestyBanned)
          const jargon = !technical && visible && !element.closest('[data-technical]') ? match(value,plainBanned) : []
          if (honesty.length || jargon.length || visible && value.includes(fallback)) findings.push({ source, value, honesty, jargon, fallback: value.includes(fallback), mode: technical ? 'technical' : 'plain' })
        }
        if (document.title) {
          const banned = match(document.title, [...honestyBanned,...(!technical ? plainBanned : [])])
          if (banned.length || document.title.includes(fallback)) findings.push({ title: document.title, banned })
        }
        for (const root of roots) {
          const walker = document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT)
          let node: Node | null = root
          while (node) {
            if (node.nodeType === Node.TEXT_NODE && node.parentElement) check(node.parentElement,node.textContent ?? '','text')
            if (node instanceof Element) for (const attr of ['aria-label','title','alt']) check(node,node.getAttribute(attr) ?? '',attr)
            node = walker.nextNode()
          }
        }
        for(const item of oldValues) check(item.node,item.text,'previous transient text')
        // Each batch crosses into Node immediately; no browser-only buffer.
        void send({ findings })
      }
      new MutationObserver(records => {
        const modeChange = records.some(record=>record.attributeName==='data-copy-mode')
        const oldValues = modeChange ? [] : records.flatMap(record=>record.type==='characterData' && record.target.parentElement ? [{node:record.target.parentElement,text:record.oldValue??''}] : [])
        scan([document.documentElement,...records.flatMap(record=>Array.from(record.addedNodes))].filter(Boolean),true,oldValues)
      }).observe(document,{subtree:true,childList:true,characterData:true,characterDataOldValue:true,attributes:true,attributeOldValue:true,attributeFilter:['aria-label','title','alt','data-copy-mode']})
      document.addEventListener('DOMContentLoaded',()=>scan([document.documentElement]))
      if (document.readyState!=='loading') scan([document.documentElement])
    }, { plainBanned: [...plainBanned], honestyBanned: [...honestyBanned], fallback })
    await use()
    expect(failures,'All streamed observer batches').toEqual([])
    console.log('COPY SCAN '+JSON.stringify({batches,findings:failures,plainBanned:'single imported list',honesty:'both modes',fallback:'zero'}))
  }, { auto: true }],
})
