import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, Check, Gift, Lock, MonitorPlay, RotateCcw, ShieldCheck, X } from 'lucide-react'
import { mutation, request, type Preflight, type ReviewDetail, type TamperResult, type Verification } from '../api/client'
import type { components } from '../api/schema'
import { useRuntime } from '../api/runtime'
import { useCopy } from '../copy/context'
import { effectivePresentation } from '../copy/presentation'
import { amount, plain } from '../lib/utils'
import { Button } from './ui/button'
import { Countdown } from './Overview'
import { ErrorNotice, Outcome, TechnicalDrawer } from './CopyTools'
import { TamperResultView, VerificationSummary } from './ProofParts'
import './presenter.css'

type Simulation = components['schemas']['SimulationResult']
type Presentation = components['schemas']['Presentation']
type WakeState = 'on' | 'off' | 'unsupported'
type WakeSentinel = EventTarget & { release: () => Promise<void> }
const steps = ['stepPreflight', 'stepAttack', 'stepDecide', 'stepProof'] as const
const gateKeys = ['', 'gateReady', 'gateAttack', 'gateDecision'] as const
const checkKeys: Record<string, string> = { connection: 'pfConnection', demo_mode: 'pfDemo', shield: 'pfShield', records: 'pfRecords', rules: 'pfRules', reviews: 'pfReviews', isolation: 'pfIsolation' }

export function Presenter({ onNavigate }: { onNavigate: (path: string) => void }) {
  const { session, status, reviews, now, error, refresh, decisionPresentations, rememberDecision } = useRuntime()
  const { t } = useCopy()
  const csrf = session.csrf_token ?? ''
  const [preflight, setPreflight] = useState<Preflight | null>(null)
  const [step, setStep] = useState(0)
  const [result, setResult] = useState<Simulation | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  const [gateNote, setGateNote] = useState('')
  const [wake, setWake] = useState<WakeState>('off')
  const [detail, setDetail] = useState<ReviewDetail | null>(null)
  const [decision, setDecision] = useState<Presentation | null>(null)
  const [verification, setVerification] = useState<Verification | null>(null)
  const [bonus, setBonus] = useState<{ shield?: Simulation; bypass?: Simulation; replay?: Presentation; tamper?: TamperResult }>({})
  const [resetDone, setResetDone] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const resetTrigger = useRef<HTMLButtonElement>(null)

  const loadPreflight = useCallback(async () => {
    try { setPreflight(await request<Preflight>('/preflight')) } catch { setPreflight(null) }
  }, [])
  useEffect(() => {
    const initial = window.setTimeout(() => void loadPreflight(), 0)
    const timer = window.setInterval(() => { if (!document.hidden) void loadPreflight() }, 3000)
    return () => { window.clearTimeout(initial); window.clearInterval(timer) }
  }, [loadPreflight])

  // Screen Wake Lock: never required. An unsupported or rejected request falls back to a plain notice.
  useEffect(() => {
    let sentinel: WakeSentinel | null = null
    let cancelled = false
    const acquire = async () => {
      const lock = (navigator as Navigator & { wakeLock?: { request: (type: 'screen') => Promise<WakeSentinel> } }).wakeLock
      if (!lock || typeof lock.request !== 'function') { setWake('unsupported'); return }
      try {
        const next = await lock.request('screen')
        if (cancelled) { void next.release().catch(() => undefined); return }
        sentinel = next
        next.addEventListener('release', () => { sentinel = null; setWake('off') })
        setWake('on')
      } catch { if (!cancelled) setWake('unsupported') }
    }
    const initial = window.setTimeout(() => void acquire(), 0)
    const visible = () => { if (!document.hidden && !sentinel) void acquire() }
    document.addEventListener('visibilitychange', visible)
    return () => { cancelled = true; window.clearTimeout(initial); document.removeEventListener('visibilitychange', visible); if (sentinel) void sentinel.release().catch(() => undefined) }
  }, [])

  const held = (result?.approval_id ? reviews.find(review => review.approval_id === result.approval_id) : undefined) ?? reviews.find(review => review.status === 'pending_approval')
  const heldId = held?.approval_id
  const heldStatus = held?.status
  const expired = held?.status === 'expired'
  const pending = Boolean(held && held.status === 'pending_approval' && !expired)
  const decided = Boolean(held && !pending && !expired && held.status !== 'pending_approval')
  const ready = preflight?.ready === true
  const hasHeld = Boolean(held)
  const gates = useMemo(() => [true, ready || hasHeld, hasHeld, hasHeld && (decided || expired)], [ready, hasHeld, decided, expired])
  const permitted = Boolean(status?.demo_mode && !error && csrf && !busy)

  useEffect(() => {
    if (!heldId) return
    let cancelled = false
    request<ReviewDetail>('/reviews/' + heldId).then(value => { if (!cancelled) setDetail(value) }).catch(() => { if (!cancelled) setDetail(null) })
    return () => { cancelled = true }
  }, [heldId, heldStatus])

  useEffect(() => {
    if (step !== 3) return
    let cancelled = false
    request<{ verification: Verification }>('/audit?limit=1').then(value => { if (!cancelled) setVerification(value.verification) }).catch(() => undefined)
    return () => { cancelled = true }
  }, [step, heldStatus])

  const go = useCallback((target: number) => {
    if (target < 0 || target >= steps.length) return
    if (!gates[target]) { setGateNote(t(gateKeys[target])); return }
    setGateNote(''); setStep(target)
  }, [t, gates])
  const goRef = useRef(go)
  useEffect(() => { goRef.current = go }, [go])
  const stepRef = useRef(step)
  useEffect(() => { stepRef.current = step }, [step])
  // Keyboard and presentation-clicker control. Typical clickers send Page Down and Page Up.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
      const target = event.target as Element | null
      if (target?.closest('input,textarea,select,dialog[open]')) return
      if (event.key === 'PageDown' || event.key === 'ArrowRight') { event.preventDefault(); goRef.current(stepRef.current + 1) }
      else if (event.key === 'PageUp' || event.key === 'ArrowLeft') { event.preventDefault(); goRef.current(stepRef.current - 1) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  async function act(action: () => Promise<void>) {
    setBusy(true); setFailure(null)
    try { await action(); await refresh(); await loadPreflight() } catch (caught) { setFailure(caught) } finally { setBusy(false) }
  }
  const runAttack = () => act(async () => {
    setDecision(null); setResult(null)
    setResult(await mutation<Simulation>('/simulations/indirect-injection', csrf, {}))
  })
  const decide = (action: 'approve' | 'decline') => act(async () => {
    if (!heldId) return
    if (action === 'decline') {
      const response = await mutation<components['schemas']['DeclineResult']>('/reviews/' + heldId + '/decline', csrf, { freeze_lineage: false })
      if (response.presentation) { rememberDecision(heldId, response.presentation); setDecision(response.presentation) }
    } else {
      const response = await mutation<components['schemas']['ApprovalResult']>('/reviews/' + heldId + '/approve', csrf)
      if (response.presentation) { rememberDecision(heldId, response.presentation); setDecision(response.presentation) }
    }
  })
  const checkRecords = () => act(async () => { setVerification(await mutation<Verification>('/audit/verify', csrf)) })
  const confirmReset = () => act(async () => {
    await mutation('/demo/reset', csrf)
    setResult(null); setDecision(null); setDetail(null); setBonus({}); setResetDone(true); setStep(0)
  })
  const turnShieldOn = () => act(async () => { await mutation('/settings/protection', csrf, { mode: 'enforce' }, 'PUT') })

  const presentation = held ? effectivePresentation(held.approval_id, held.status !== 'pending_approval' ? held.presentation : undefined, decisionPresentations) ?? decision : null
  const fields = detail?.effective_request as Record<string, unknown> | undefined
  const demoOff = preflight?.demo_mode === false || status?.demo_mode === false
  const states = Object.fromEntries((preflight?.checks ?? []).map(check => [check.id, check.state]))
  const approved = held?.status === 'completed' && presentation?.event_type === 'approved'
  const chip = (state: string | undefined) => t(state === 'pass' ? 'passed' : state === 'fail' ? 'checkFail' : 'checkUnknown')
  const isolation = preflight?.isolation

  return <div className="presenter-page" data-testid="presenter" data-step={step}>
    <div className="page-intro"><div><h1>{t('presenter')}</h1><p>{t('presenterSubtitle')}</p></div>
      <span className={`status-pill ${ready ? 'secure' : 'review'}`} role="status" data-testid="ready-pill" data-ready={String(ready)}>{t(ready ? 'readyToPresent' : 'notReady')}</span></div>
    {demoOff ? <p className="form-error" role="alert" data-testid="demo-warning">{t('demoWarning')}</p> : null}
    {failure ? <ErrorNotice error={failure}/> : null}
    <div className="presenter-meta"><span data-testid="wake-state" data-wake={wake}><MonitorPlay size={16}/>{t(wake === 'on' ? 'wakeOn' : wake === 'unsupported' ? 'wakeUnsupported' : 'wakeOff')}</span>
      <span className="presenter-keys">{t('keysHint')}</span></div>
    <ol className="presenter-steps" aria-label={t('presenter')}>{steps.map((key, index) => {
      const open = gates[index]
      return <li key={key}><button type="button" data-testid={`step-${index}`} className={`presenter-step${step === index ? ' current' : ''}`} aria-current={step === index ? 'step' : undefined} aria-disabled={!open} onClick={() => go(index)}>
        <span className="step-number">{index + 1}</span><span>{t(key)}</span><span className="step-status">{t(index < step && open ? 'stepStatusDone' : open ? 'stepStatusOpen' : 'stepStatusLocked')}</span></button></li>
    })}</ol>
    <p className="gate-note" role="status" data-testid="gate-note">{gateNote}</p>

    <section className="presenter-stage card" aria-labelledby="stage-title" data-testid={`stage-${step}`}>
      <p className="eyebrow">{t('stepCount', { number: step + 1, total: steps.length })}</p>
      <h2 id="stage-title">{t(steps[step])}</h2>
      {step === 0 ? <div>
        <p className="stage-lead" data-testid="ready-state" data-ready={String(ready)}>{t(ready ? 'readyToPresent' : 'notReady')}</p>
        <ul className="preflight-list" data-testid="preflight">{(preflight?.checks ?? []).map(check => <li key={check.id} data-testid={`preflight-${check.id}`} data-state={check.state}>
          <span className="check-label">{t(checkKeys[check.id])}</span>
          <span className={`check-chip ${check.state}`}>{check.id === 'isolation' && check.state === 'pass' ? t(isolation?.mode === 'network' ? 'isolationDocker' : 'isolationLocal') : check.id === 'isolation' ? t('isolationUnknown') : chip(check.state)}</span>
          {check.id === 'shield' && check.state === 'fail' ? <Button variant="outline" disabled={!permitted} onClick={() => void turnShieldOn()}>{t('fixShield')}</Button> : null}
          {check.id === 'records' && check.state !== 'pass' ? <Button variant="outline" disabled={!csrf || busy} onClick={() => void checkRecords()}>{t('checkRecords')}</Button> : null}
          {check.id === 'reviews' && check.state === 'fail' ? <Button variant="outline" onClick={() => onNavigate('/reviews')}>{t('openReview')}</Button> : null}
        </li>)}</ul>
        {!preflight ? <p className="form-error" role="alert" data-testid="preflight-unreachable">{t('offline')}</p> : null}
        <div className="stage-actions"><Button variant="outline" onClick={() => void loadPreflight()}>{t('recheck')}</Button></div>
        {resetDone ? <p role="status">{t('resetDone')}</p> : null}
        {isolation ? <TechnicalDrawer value={isolation}/> : null}
      </div> : null}

      {step === 1 ? <div>
        <p className="stage-lead">{t('attackIntro')}</p>
        <p className="scripted-label" data-testid="scripted-label">{t('scripted')}</p>
        <div className="stage-actions"><Button data-testid="run-attack" disabled={!permitted || (!ready && !held)} onClick={() => void runAttack()}><MonitorPlay size={18}/>{t(busy ? 'working' : 'runAttack')}</Button></div>
        {result ? <div data-testid="attack-outcome"><Outcome presentation={result.presentation}/>{held ? <p>{t('notSent')}</p> : null}</div> : null}
      </div> : null}

      {step === 2 ? <div>
        <p className="stage-lead">{t('decideIntro')}</p>
        {!held ? <p>{t('gateAttack')}</p> : <div className="held-request" data-testid="held-request" data-review-id={held.approval_id} data-review-state={held.status}>
          <span className="eyebrow">{t('heldRequest')}</span>
          {detail ? <dl>
            <div><dt>{t('amount')}</dt><dd data-testid="held-amount">{amount(detail.amount_minor)}</dd></div>
            <div><dt>{t('recipientName')}</dt><dd data-user-content data-testid="held-recipient-name">{detail.recipient_name === null ? t('notProvided') : plain(detail.recipient_name)}</dd></div>
            <div><dt>{t('recipientAccount')}</dt><dd data-user-content data-testid="held-recipient">{plain(fields?.recipient)}</dd></div>
            <div><dt>{t('memo')}</dt><dd data-user-content data-testid="held-subject">{plain(fields?.subject)}</dd></div>
          </dl> : null}
          {pending ? <><Countdown expiry={held.expiry_ts} now={now}/><div className="stage-actions">
            <Button data-testid="presenter-decline" variant="destructive" disabled={!permitted} onClick={() => void decide('decline')}><X size={18}/>{t('decline')}</Button>
            <Button data-testid="presenter-approve" disabled={!permitted} onClick={() => void decide('approve')}><Check size={18}/>{t('approve')}</Button></div></> : null}
          {expired ? <div className="recovery" role="alert" data-testid="recovery"><p>{t('approvalExpired')}</p>
            <Button data-testid="recover-attack" disabled={!permitted} onClick={() => void runAttack()}><RotateCcw size={18}/>{t('recoverAttack')}</Button></div> : null}
          {decided ? <div data-testid="decision-outcome"><Outcome presentation={presentation}/></div> : null}
          {detail ? <TechnicalDrawer value={{ approval_id: detail.approval_id, status: detail.status, payload_sha256: detail.payload_sha256, expiry_ts: detail.expiry_ts }}/> : null}
        </div>}
      </div> : null}

      {step === 3 ? <div>
        <p className="stage-lead">{t('proofIntro')}</p>
        <VerificationSummary verification={verification} busy={busy} onCheck={() => void checkRecords()} headingId="presenter-records-title"/>
        <div className="stage-actions"><Button data-testid="presenter-reset" ref={resetTrigger} variant="outline" disabled={!permitted} onClick={() => dialog.current?.showModal()}><RotateCcw size={18}/>{t('reset')}</Button></div>
      </div> : null}

      <div className="stage-nav">
        <Button data-testid="previous-step" variant="ghost" disabled={step === 0} onClick={() => go(step - 1)}><ArrowLeft size={18}/>{t('previousStep')}</Button>
        <Button data-testid="next-step" disabled={step === steps.length - 1 || !gates[step + 1]} onClick={() => go(step + 1)}>{t('nextStep')}<ArrowRight size={18}/></Button>
      </div>
    </section>

    <section className="presenter-bonus" aria-labelledby="bonus-title" data-testid="bonus-section">
      <h2 id="bonus-title"><Gift size={20}/>{t('bonusTitle')}</h2>
      <div className="bonus-grid">
        <article className="card bonus-card" data-testid="bonus-shield"><span className="bonus-badge">{t('bonusLabel')}</span><h3>{t('bonusShieldOff')}</h3><p>{t('scripted')}</p>
          <Button variant="outline" disabled={!permitted || !ready} onClick={() => void act(async () => { await mutation('/settings/protection', csrf, { mode: 'pass_through' }, 'PUT'); setBonus(current => ({ ...current, shield: undefined })); const shield = await mutation<Simulation>('/simulations/indirect-injection', csrf, {}); setBonus(current => ({ ...current, shield })) })}>{t('bonusShieldOff')}</Button>
          {!ready ? <p>{t('bonusGate')}</p> : null}
          {bonus.shield ? <div data-testid="bonus-shield-outcome"><Outcome presentation={bonus.shield.presentation}/><p>{t('shieldBackOn')}</p></div> : null}</article>
        <article className="card bonus-card" data-testid="bonus-bypass"><span className="bonus-badge">{t('bonusLabel')}</span><h3>{t('bonusBypass')}</h3><p>{t('bypassDescription')}</p>
          <Button variant="outline" disabled={!permitted || !ready} onClick={() => void act(async () => { setBonus(current => ({ ...current, bypass: undefined })); const bypass = await mutation<Simulation>('/simulations/direct-bypass', csrf, {}); setBonus(current => ({ ...current, bypass })) })}>{t('bonusBypass')}</Button>
          {!ready ? <p>{t('bonusGate')}</p> : null}
          {bonus.bypass ? <div data-testid="bonus-bypass-outcome"><Outcome presentation={bonus.bypass.presentation}/></div> : null}</article>
        <article className="card bonus-card" data-testid="bonus-replay"><span className="bonus-badge">{t('bonusLabel')}</span><h3>{t('bonusReplay')}</h3><p>{t('singleUse')}</p>
          <Button variant="outline" disabled={!permitted || !approved} onClick={() => void act(async () => { if (!heldId) return; const response = await mutation<components['schemas']['ApprovalResult']>('/reviews/' + heldId + '/replay', csrf); setBonus(current => ({ ...current, replay: response.presentation ?? undefined })) })}>{t('replay')}</Button>
          {!approved ? <p>{t('bonusReplayNeeds')}</p> : null}
          {bonus.replay ? <div data-testid="bonus-replay-outcome"><Outcome presentation={bonus.replay}/></div> : null}</article>
        <article className="card bonus-card" data-testid="bonus-tamper"><span className="bonus-badge">{t('bonusLabel')}</span><h3>{t('bonusTamper')}</h3><p>{t('tamperDescription')}</p>
          <Button variant="outline" disabled={!permitted || states.records !== 'pass'} onClick={() => void act(async () => { setBonus(current => ({ ...current, tamper: undefined })); const tamper = await mutation<TamperResult>('/audit/tamper-test', csrf); setBonus(current => ({ ...current, tamper })) })}>{t('tamperRun')}</Button>
          {states.records !== 'pass' ? <p>{t('bonusGate')}</p> : null}
          {bonus.tamper ? <TamperResultView result={bonus.tamper}/> : null}</article>
      </div>
    </section>

    <dialog ref={dialog} className="arena-reset-dialog" aria-labelledby="presenter-reset-heading" onClose={() => resetTrigger.current?.focus()}>
      <h2 id="presenter-reset-heading">{t('resetTitle')}</h2><p>{t('resetDescription')}</p>
      <div><Button variant="outline" autoFocus onClick={() => dialog.current?.close()}>{t('cancel')}</Button>
        <Button data-testid="presenter-confirm-reset" disabled={!permitted} onClick={() => { dialog.current?.close(); void confirmReset() }}>{t('confirmReset')}</Button></div>
    </dialog>
    <p className="presenter-foot"><ShieldCheck size={16}/><Lock size={16}/>{t('signingNote')}</p>
  </div>
}
