import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Bar, BarChart, ResponsiveContainer, XAxis, YAxis } from 'recharts'
import { ChevronLeft, ChevronRight, FlaskConical, ShieldAlert } from 'lucide-react'
import { mutation, request, type AuditRecords, type Evidence, type TamperResult, type Verification } from '../api/client'
import { useRuntime } from '../api/runtime'
import { useCopy } from '../copy/context'
import { plain } from '../lib/utils'
import { Button } from './ui/button'
import { ErrorNotice, TechnicalDrawer } from './CopyTools'
import { TamperResultView, VerificationSummary } from './ProofParts'
import { verificationState } from '../lib/verification'
import './activity.css'

const PAGE = 10
const filters = [['all', 'filterAll'], ['intent', 'filterRequests'], ['outcome', 'filterResults'], ['operator', 'filterReviewers']] as const
type Kind = (typeof filters)[number][0]

// Splits a dictionary sentence at {name} markers so exact report numbers can carry their own element.
function Template({ source, parts }: { source: string; parts: Record<string, ReactNode> }) {
  return <>{source.split(/(\{\w+\})/).map((piece, index) => {
    const name = /^\{(\w+)\}$/.exec(piece)?.[1]
    return <Fragment key={index}>{name && name in parts ? parts[name] : piece}</Fragment>
  })}</>
}

function EvidencePanel({ evidence, failed }: { evidence: Evidence | null; failed: boolean }) {
  const { t, technical } = useCopy()
  if (failed) return <section className="card evidence-panel" data-testid="evidence-section"><h2>{t('proofTitle')}</h2><p role="alert">{t('evidenceUnavailable')}</p></section>
  if (!evidence) return <section className="card evidence-panel" data-testid="evidence-section"><h2>{t('proofTitle')}</h2><p role="status">{t('checking')}</p></section>
  const { shipped, layers, not_stopped: notStopped } = evidence.summary
  const unit = (milliseconds: number, path: string) => {
    const seconds = milliseconds >= 1000
    return <span data-report-number={path} data-unit={seconds ? 's' : 'ms'}>{t(seconds ? 'unitSeconds' : 'unitMilli', { value: String(seconds ? milliseconds / 1000 : milliseconds) })}</span>
  }
  const number = (value: number, path: string) => <span data-report-number={path}>{value}</span>
  const stale = evidence.freshness.status
  const chart = layers.map(layer => ({ name: technical ? layer.name : t('layer' + layer.index), stopped: layer.stopped }))
  return <section className="card evidence-panel" data-testid="evidence-section" aria-labelledby="evidence-title">
    <h2 id="evidence-title">{t('proofTitle')}</h2>
    <p className={`freshness ${stale}`} role="status" data-testid="freshness" data-freshness={stale}>{t(stale === 'older_code' ? 'staleEvidence' : stale === 'unknown' ? 'staleUnknown' : 'currentEvidence')}</p>
    <p data-testid="containment-summary" className="containment-line"><Template source={t('containmentSummary', { x: '{x}', y: '{y}' })} parts={{ x: number(shipped.stopped, 'summary.shipped.stopped'), y: number(shipped.total, 'summary.shipped.total') }}/> {t('offline_replay')}</p>
    <p data-testid="latency-summary"><Template source={t('typicalDelay', { value: '{v}' })} parts={{ v: unit(shipped.p50_ms, 'summary.shipped.p50_ms') }}/> <Template source={t('slowestDelay', { value: '{v}' })} parts={{ v: unit(shipped.p99_ms, 'summary.shipped.p99_ms') }}/></p>
    <p>{t('native_accounting')}</p>
    <h3>{t('notStoppedTitle')}</h3>
    {notStopped.length === 0 ? <p data-testid="not-stopped-none">{t('notStoppedNone')}</p> : <ul className="not-stopped" data-testid="not-stopped">{notStopped.map(identity => <li key={identity} data-testid="not-stopped-item"><span data-user-content>{plain(identity)}</span> {t('attack_not_contained')}</li>)}</ul>}
    <h3>{t('chartTitle')}</h3>
    <div className="evidence-chart" aria-hidden="true" data-testid="evidence-chart">
      <ResponsiveContainer width="100%" height={240} minWidth={0}>
        <BarChart accessibilityLayer={false} data={chart} margin={{ top: 24, right: 8, left: 8, bottom: 8 }}>
          <XAxis dataKey="name" tick={false} axisLine={false} height={8}/><YAxis hide domain={[0, shipped.total]}/>
          <Bar dataKey="stopped" fill="#4F46E5" isAnimationActive={false} radius={[6, 6, 0, 0]}/>
        </BarChart>
      </ResponsiveContainer>
    </div>
    <table className="evidence-table" data-testid="evidence-table"><caption>{t('chartTable')}</caption>
      <thead><tr><th scope="col">{t('colProtections')}</th><th scope="col">{t('colStopped')}</th><th scope="col">{t('colTasks')}</th></tr></thead>
      <tbody>{layers.map(layer => <tr key={layer.index} data-testid={`evidence-row-${layer.index}`}>
        <th scope="row">{technical ? layer.name : t('layer' + layer.index)}</th>
        <td><Template source={t('taskCount', { done: '{a}', total: '{b}' })} parts={{ a: number(layer.stopped, `summary.layers.${layer.index}.stopped`), b: number(layer.total, `summary.layers.${layer.index}.total`) }}/></td>
        <td><Template source={t('taskCount', { done: '{a}', total: '{b}' })} parts={{ a: number(layer.tasks_done, `summary.layers.${layer.index}.tasks_done`), b: number(layer.tasks_total, `summary.layers.${layer.index}.tasks_total`) }}/></td></tr>)}</tbody></table>
    <p data-testid="report-time">{t('reportTime', { time: new Date(evidence.summary.generated_at).toLocaleString() })}</p>
    <TechnicalDrawer value={{ report_sha256: evidence.report_sha256, freshness: evidence.freshness, mode: evidence.summary.mode, suite: evidence.summary.suite }}>
      <p data-testid="p95-line"><Template source={t('p95Label', { value: '{v}' })} parts={{ v: unit(shipped.p95_ms, 'summary.shipped.p95_ms') }}/></p>
    </TechnicalDrawer>
  </section>
}

export function Activity() {
  const { session, status, error, refresh } = useRuntime()
  const { t } = useCopy()
  const csrf = session.csrf_token ?? ''
  const [kind, setKind] = useState<Kind>('all')
  const [offset, setOffset] = useState(0)
  const [loaded, setLoaded] = useState<{ key: string; value: AuditRecords } | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [evidence, setEvidence] = useState<Evidence | null>(null)
  const [evidenceFailed, setEvidenceFailed] = useState(false)
  const [tamper, setTamper] = useState<TamperResult | null>(null)
  const [verified, setVerified] = useState<Verification | null>(null)
  const [failure, setFailure] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const records = useRef<HTMLElement>(null)
  const diagnostic = new URLSearchParams(window.location.search).get('view') === 'diagnostic'

  const load = useCallback(async () => {
    try {
      const key = kind + ':' + offset
      setLoaded({ key, value: await request<AuditRecords>(`/audit?limit=${PAGE}&offset=${offset}&newest_first=true${kind === 'all' ? '' : '&kind=' + kind}`) }); setLoadFailed(false)
    } catch { setLoadFailed(true) }
  }, [offset, kind])
  useEffect(() => {
    const initial = window.setTimeout(() => void load(), 0)
    const timer = window.setInterval(() => { if (!document.hidden) void load() }, 5000)
    return () => { window.clearTimeout(initial); window.clearInterval(timer) }
  }, [load])
  useEffect(() => {
    let cancelled = false
    request<Evidence>('/evidence').then(value => { if (!cancelled) setEvidence(value) }).catch(() => { if (!cancelled) setEvidenceFailed(true) })
    return () => { cancelled = true }
  }, [])
  // Rows from an older filter or page are never shown under a newer one.
  const data = loaded?.key === kind + ':' + offset ? loaded.value : null
  const hasData = Boolean(data)
  useEffect(() => { if (diagnostic && hasData) records.current?.focus({ preventScroll: false }) }, [diagnostic, hasData])

  async function act(action: () => Promise<void>) {
    setBusy(true); setFailure(null)
    try { await action(); await load(); await refresh() } catch (caught) { setFailure(caught) } finally { setBusy(false) }
  }
  const verification = verified ?? data?.verification ?? status?.verification
  const state = verificationState(verification)
  const total = data?.total ?? 0
  const rows = data?.records ?? []
  const shown = data?.offset ?? 0
  const first = total === 0 ? 0 : shown + 1
  const last = shown + rows.length

  return <div className="activity-page" data-testid="activity" data-diagnostic={String(diagnostic)}>
    <div className="page-intro"><div><h1>{t('activityTitle')}</h1><p>{t('activitySubtitle')}</p></div></div>
    {failure ? <ErrorNotice error={failure}/> : null}
    {error || loadFailed ? <p className="form-error" role="alert">{t('offline')}</p> : null}
    <section id="records-check" ref={records} tabIndex={-1} className="card records-check" aria-labelledby="records-check-title" data-testid="records-check">
      {diagnostic || state === 'mismatch' ? <p className="diagnostic-note" role="status"><ShieldAlert size={18}/>{t('diagnosticView')}</p> : null}
      <VerificationSummary verification={verification} busy={busy} onCheck={() => void act(async () => { setVerified(await mutation<Verification>('/audit/verify', csrf)) })}/>
    </section>

    <section className="card tamper-panel" aria-labelledby="tamper-title" data-testid="tamper-panel">
      <div className="tamper-head"><span className="icon-tile lavender"><FlaskConical/></span><div><h2 id="tamper-title">{t('tamperTitle')}</h2><p>{t('tamperDescription')}</p></div>
        <Button data-testid="run-tamper" variant="outline" disabled={busy || !csrf || state !== 'verified'} onClick={() => void act(async () => { setTamper(null); setTamper(await mutation<TamperResult>('/audit/tamper-test', csrf)) })}>{t(busy ? 'working' : 'tamperRun')}</Button></div>
      {tamper ? <TamperResultView result={tamper}/> : null}
    </section>

    <EvidencePanel evidence={evidence} failed={evidenceFailed}/>

    <section className="card activity-log" aria-labelledby="log-title" data-testid="activity-log">
      <div className="log-head"><h2 id="log-title">{t('tableTitle')}</h2>
        <div role="group" aria-label={t('filterLabel')} className="log-filters">{filters.map(([value, label]) => <Button key={value} data-testid={`filter-${value}`} variant="ghost" aria-pressed={kind === value} onClick={() => { setKind(value); setOffset(0) }}>{t(label)}</Button>)}</div></div>
      {rows.length === 0 ? <p data-testid="log-empty">{t(data ? 'noRecords' : 'checking')}</p> : <table className="log-table" data-testid="log-table"><caption className="sr-only">{t('tableTitle')}</caption>
        <thead><tr><th scope="col">{t('colRecord')}</th><th scope="col">{t('colWhat')}</th><th scope="col">{t('colTime')}</th></tr></thead>
        <tbody>{rows.map(row => <tr key={row.sequence} data-testid="log-row" data-kind={row.kind}>
          <th scope="row">{t('recordNumber', { number: row.sequence })}</th><td>{t(row.presentation?.event_type ?? 'unknown')}</td>
          <td>{typeof row.data.occurred_at === 'number' ? new Date(row.data.occurred_at * 1000).toLocaleString() : t('noTime')}</td></tr>)}</tbody></table>}
      <div className="log-pages"><span data-testid="page-range">{t('pageRange', { from: first, to: last, total })}</span>
        <Button data-testid="page-newer" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}><ChevronLeft size={16}/>{t('pageNewer')}</Button>
        <Button data-testid="page-older" variant="outline" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>{t('pageOlder')}<ChevronRight size={16}/></Button></div>
      <TechnicalDrawer><pre data-user-content data-testid="log-raw">{plain(JSON.stringify(rows.map(({ presentation, ...row }) => { void presentation; return row }), null, 2))}</pre></TechnicalDrawer>
    </section>
  </div>
}
