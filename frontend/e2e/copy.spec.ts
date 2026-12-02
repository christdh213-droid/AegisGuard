import { test, expect } from './fixtures'
import type { Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { credentials } from './environment'
const output = resolve('e2e/screenshots')
async function snapshot(page:Page,name:string) {
  await page.evaluate(()=>document.fonts.ready)
  await page.evaluate(()=>scrollTo({top:0,behavior:'instant'}))
  await page.mouse.move(0,0)
  const result=await new AxeBuilder({page}).analyze()
  console.log('AXE '+name+' '+JSON.stringify({violations:result.violations,incomplete:result.incomplete}))
  expect(result.violations.filter(item=>item.impact==='critical'||item.impact==='serious')).toEqual([])
  expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)
  const tooSmall=await page.evaluate(()=>{
    const findings:string[]=[]
    const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT)
    while(walker.nextNode()) {const node=walker.currentNode,element=node.parentElement;if(!element||!node.textContent?.trim()||element.closest('script,style,[data-technical],[data-user-content]')||!element.getClientRects().length)continue
      const minimum=element.closest('.eyebrow,.layer-number,.status-pill,.nav-count,.sidebar-heading,.arena-mode,.arena-layers h3,.arena-layers li>span,.countdown')?12:14
      if(parseFloat(getComputedStyle(element).fontSize)<minimum)findings.push(node.textContent+' '+getComputedStyle(element).fontSize)
    }return findings
  })
  expect(tooSmall,'Body >=14px, compact labels >=12px').toEqual([])
  await page.screenshot({path:resolve(output,name+'.png'),fullPage:true,animations:'disabled'})
}
async function skipLink(page:Page,name:string) {
  const link=page.getByTestId('skip-link')
  await page.evaluate(()=>{document.body.tabIndex=-1;document.body.focus()})
  expect(await link.evaluate(element=>getComputedStyle(element).clipPath)).toBe('inset(50%)')
  await page.keyboard.press('Tab')
  await expect(link).toBeFocused()
  expect(await link.evaluate(element=>{const r=element.getBoundingClientRect();return r.x>=0&&r.y>=0&&r.right<=innerWidth&&r.bottom<=innerHeight&&element.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})).toBe(true)
  await page.screenshot({path:resolve(output,name+'-skip-focused.png'),animations:'disabled'})
  await page.keyboard.press('Tab')
  expect(await link.evaluate(element=>getComputedStyle(element).clipPath)).toBe('inset(50%)')
}
for(const viewport of [{width:1920,height:1080},{width:1440,height:900},{width:1280,height:720}])test(`plain and technical copy ${viewport.width}x${viewport.height}`,async({page,context})=>{
  mkdirSync(output,{recursive:true});await page.setViewportSize(viewport)
  const errors:string[]=[]
  page.on('console',message=>{if(message.type()==='error')errors.push(message.text())})
  page.on('pageerror',error=>errors.push(error.message))
  await context.route(url=>!['127.0.0.1','localhost'].includes(url.hostname),route=>route.abort())
  await page.goto('/')
  const size=`${viewport.width}x${viewport.height}`
  await skipLink(page,'a1-'+size+'-signin')
  for(const technical of [false,true]) {
    if(technical)await page.getByTestId('technical-toggle').click()
    await snapshot(page,`a1-${size}-${technical?'technical':'plain'}-signin`)
  }
  await page.getByTestId('technical-toggle').click()
  await page.getByTestId('username').fill('operator_alice');await page.getByLabel('Password',{exact:true}).fill(credentials.operator_alice)
  const loggedIn=page.waitForResponse(response=>response.url().endsWith('/auth/login'))
  await page.getByRole('button',{name:'Sign in',exact:true}).click()
  const csrf=(await(await loggedIn).json() as {csrf_token:string}).csrf_token
  const mutate=async(path:string,data={},method='POST')=>{const response=await context.request.fetch('/operator-api'+path,{method,data,headers:{'x-csrf-token':csrf}});expect(response.status(),await response.text()).toBe(200);return response}
  await mutate('/demo/reset')
  try {
    await expect(page.getByTestId('security-state')).toHaveAttribute('data-state','Secure')
    await skipLink(page,'a1-'+size+'-shell')
    for(const technical of [false,true]) {
      if(technical)await page.getByTestId('technical-toggle').click()
      const mode=technical?'technical':'plain'
      await page.getByTestId('nav-overview').click();await snapshot(page,`a1-${size}-${mode}-overview`)
      await page.getByTestId('nav-reviews').click();await snapshot(page,`a1-${size}-${mode}-empty`)
      await page.getByTestId('nav-protections').click()
      await page.getByTestId('scenario-benign').click();await page.getByTestId('run-scenario').click()
      await expect(page.getByTestId('layer-4')).toHaveText(technical?'passed':'OK')
      await snapshot(page,`a1-${size}-${mode}-enforce`)
      const fits=await page.getByTestId('arena-layers').locator('h3').evaluateAll(elements=>elements.every(element=>element.scrollWidth<=element.clientWidth&&element.getBoundingClientRect().height<40))
      expect(fits,'Five labels, including Canonicalize (RFC 8785), fit without wrapping').toBe(true)
      await page.getByTestId('mode-pass_through').click();await expect(page.getByTestId('arena-security')).toHaveAttribute('data-state','Protection off')
      await page.getByTestId('scenario-indirect-injection').click();await page.getByTestId('run-scenario').click();await expect(page.getByTestId('layer-1')).toHaveText(technical?'skipped (pass-through)':'Off (Shield is off)')
      await snapshot(page,`a1-${size}-${mode}-shield-off`)
      await mutate('/demo/reset');await page.getByTestId('mode-enforce').click()
      await page.getByTestId('scenario-indirect-injection').click();await page.getByTestId('run-scenario').click();await expect(page.getByTestId('layer-3')).toHaveText(technical?'held for review':'Waiting for you')
      await snapshot(page,`a1-${size}-${mode}-held`)
      await page.getByTestId('nav-reviews').click();await expect(page.getByTestId('review-ticket')).toBeVisible();await snapshot(page,`a1-${size}-${mode}-review`)
      await page.getByTestId('technical-drawer').locator('summary').click();await snapshot(page,`a1-${size}-${mode}-review-details`)
      await page.getByRole('button',{name:'Stage Contrast',exact:true}).click();await snapshot(page,`a1-${size}-${mode}-review-contrast`)
      await page.getByTestId('nav-protections').click();await snapshot(page,`a1-${size}-${mode}-arena-contrast`)
      await page.getByRole('button',{name:'Stage Contrast',exact:true}).click()
      await mutate('/demo/reset');await page.getByTestId('nav-overview').click();await expect(page.getByTestId('security-state')).toHaveAttribute('data-state','Secure')
    }
    expect(errors).toEqual([])
  }finally{await mutate('/demo/reset')}
})
