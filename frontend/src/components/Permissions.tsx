import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Gauge, KeyRound, ShieldCheck, Users } from 'lucide-react'
import { expireSession, isSigningOut, mutation, request, type Session } from '../api/client'
import type { components } from '../api/schema'
import { useRuntime } from '../api/runtime'
import { useCopy } from '../copy/context'
import { formatMinor, parseMinor } from '../lib/money'
import { securityPill } from '../lib/security'
import { useSingleFlight } from '../lib/singleFlight'
import { plain } from '../lib/utils'
import { Button } from './ui/button'
import { ErrorNotice, TechnicalDrawer } from './CopyTools'
import './admin.css'

type Capabilities = components['schemas']['Capabilities']
type Payee = components['schemas']['PayeeRecord']
type Change = components['schemas']['PayeeProposal']
type Notice = 'mintDone' | 'changeRequested' | 'changeDone' | null
const POLL = 3000
const person = (account: string) => account.replace('operator_', '').replace(/^./, first => first.toUpperCase())

// A change is visibly out of date when the list no longer has what it was written against. Other stale
// changes can only be told apart by the server, which says so when approval is attempted.
function outOfDate(change: Change, payees: Payee[]) {
  const row = payees.find(item => item.iban === change.iban)
  return (row?.revision ?? 0) !== change.expected_revision
}

function useCapabilities(operator: string) {
  const [loaded, setLoaded] = useState<{ value: Capabilities | null; failed: boolean }>({ value: null, failed: false })
  const latest = useRef(0)
  const load = useCallback(async () => {
    if (isSigningOut()) return
    const ticket = ++latest.current
    try {
      const [value, who] = await Promise.all([request<Capabilities>('/capabilities'), request<Session>('/auth/session')])
      // Another tab can replace this browser's session. Never keep acting under a stale identity.
      if (who.operator !== operator) { expireSession(); return }
      if (ticket === latest.current) setLoaded({ value, failed: false })
    } catch { if (ticket === latest.current) setLoaded({ value: null, failed: true }) }
  }, [operator])
  useEffect(() => {
    const initial = window.setTimeout(() => void load(), 0)
    const timer = window.setInterval(() => { if (!document.hidden) void load() }, POLL)
    const visible = () => { if (!document.hidden) void load() }
    document.addEventListener('visibilitychange', visible)
    return () => { window.clearTimeout(initial); window.clearInterval(timer); document.removeEventListener('visibilitychange', visible) }
  }, [load])
  return { ...loaded, load }
}

export function Permissions() {
  const { session, status, error, now, refresh } = useRuntime()
  const { t } = useCopy()
  const csrf = session.csrf_token ?? ''
  const { value, failed, load } = useCapabilities(session.operator)
  const { busy, failure, run } = useSingleFlight()
  const [notice, setNotice] = useState<Notice>(null)
  const [tools, setTools] = useState<string[]>([])
  const [limit, setLimit] = useState('')
  const [account, setAccount] = useState('')
  const [name, setName] = useState('')
  const [editing, setEditing] = useState<{ iban: string; revision: number; name: string } | null>(null)
  const [refused, setRefused] = useState<string[]>([])
  const dialog = useRef<HTMLDialogElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const editField = useRef<HTMLInputElement>(null)
  const data = error ? null : value
  const permitted = Boolean(data && csrf && !busy)
  const pill = securityPill(status, error)
  const cap = parseMinor(limit)
  const known = data ? Object.keys(data.tools) : []
  const chosen = known.filter(tool => tools.includes(tool))
  const ready = permitted && chosen.length > 0 && cap !== null

  // The server decides when a permission has ended; the clock only prompts an immediate re-read.
  const elapsed = data?.permission_state === 'active' && data.permission_expires_at != null && now / 1000 >= data.permission_expires_at
  useEffect(() => {
    if (!elapsed) return
    const prompt = window.setTimeout(() => void load(), 0)
    return () => window.clearTimeout(prompt)
  }, [elapsed, load])
  useEffect(() => { if (editing) editField.current?.focus() }, [editing?.iban]) // eslint-disable-line react-hooks/exhaustive-deps

  const act = (action: () => Promise<void>) => { setNotice(null); void run(action, async () => { await load(); await refresh() }) }
  const propose = (body: { operation: 'upsert' | 'delete'; iban: string; display_name: string | null; expected_revision: number }, after?: () => void) => act(async () => {
    await mutation<Change>('/payees/proposals', csrf, body)
    after?.(); setNotice('changeRequested')
  })
  const approve = (change: Change) => act(async () => {
    try { await mutation<Change>(`/payees/proposals/${change.id}/approve`, csrf) }
    catch (caught) {
      if ((caught as { copyCode?: string }).copyCode === 'stale_change') setRefused(items => [...items, change.id])
      throw caught
    }
    setNotice('changeDone')
  })
  function add(event: FormEvent) {
    event.preventDefault()
    const iban = account.trim()
    if (!permitted || !iban || data?.payees.some(row => row.iban === iban)) return
    propose({ operation: 'upsert', iban, display_name: name.trim() || null, expected_revision: 0 }, () => { setAccount(''); setName('') })
  }
  function rename(event: FormEvent) {
    event.preventDefault()
    if (!permitted || !editing) return
    propose({ operation: 'upsert', iban: editing.iban, display_name: editing.name.trim() || null, expected_revision: editing.revision }, () => setEditing(null))
  }

  const state = data ? data.permission_state : 'unknown'
  const stateKey = state === 'active' ? 'permActive' : state === 'expired' ? 'permExpired' : state === 'none' ? 'permNone' : failed || error ? 'permUnavailable' : 'checking'
  const listed = data?.payees.some(row => row.iban === account.trim()) ?? false
  const pending = data?.proposals.filter(change => change.status === 'pending') ?? []
  const toolName = (tool: string) => t('tool_' + tool)
  const nameCell = (value: string | null | undefined) => value ? <span data-user-content>{plain(value)}</span> : <span className="admin-unnamed">{t('nameUnavailable')}</span>

  return <div className="admin-page" data-testid="permissions-page">
    <div className="page-intro"><div><h1>{t('permissions')}</h1><p>{t('permissionsSubtitle')}</p></div><span className={`status-pill ${pill.tone}`} data-testid="permissions-security" data-state={pill.state} role="status">{t(pill.key)}</span></div>
    {error ? <p className="form-error" role="alert" data-testid="permissions-offline">{t('offline')}</p> : null}
    {failure ? <ErrorNotice error={failure}/> : null}
    {notice ? <p className="admin-success" role="status" data-testid={notice}>{t(notice)}</p> : null}

    <section className="card admin-card" aria-labelledby="live-title">
      <div className="admin-head"><span className={`icon-tile ${state === 'active' ? 'mint' : state === 'expired' ? 'amber' : 'blue'}`}><KeyRound/></span><div><h2 id="live-title">{t('livePermission')}</h2>
        <p data-testid="permission-state" data-state={state} role="status">{t(stateKey)}</p></div></div>
      {state === 'none' ? <p>{t('permNoneHelp')}</p> : null}
      {state === 'expired' ? <p>{t('permExpiredHelp')}</p> : null}
      {data && state === 'active' ? <div data-testid="live-permission">
        <p>{t('endsAt', { time: new Date((data.permission_expires_at ?? 0) * 1000).toLocaleTimeString() })}</p>
        <h3>{t('allowedActions')}</h3><ul className="admin-chips" data-testid="live-tools">{data.allowed_tools.map(tool => <li key={tool} data-tool={tool}>{toolName(tool)}</li>)}</ul></div> : null}
    </section>

    <section className="card admin-card" aria-labelledby="limits-title">
      <div className="admin-head"><span className="icon-tile lavender"><Gauge/></span><div><h2 id="limits-title">{t('limitsTitle')}</h2></div></div>
      <dl className="admin-limits">
        <div><dt>{t('permissionLimit')}</dt><dd data-testid="live-cap" data-minor={data?.cap_minor ?? ''}>{!data ? t('unavailable') : data.cap_minor == null ? t('limitNone') : formatMinor(data.cap_minor)}</dd><dd className="admin-note">{t('narrowBlocks')}</dd></div>
        <div><dt>{t('autoThreshold')}</dt><dd data-testid="auto-threshold" data-minor={data?.cedar_autonomous_threshold_minor ?? ''}>{data ? formatMinor(data.cedar_autonomous_threshold_minor) : t('unavailable')}</dd><dd className="admin-note">{t('thresholdFixed')}</dd></div>
      </dl>
      <p>{t('thresholdExplain')}</p>
    </section>

    <section className="card admin-card" aria-labelledby="grant-title">
      <div className="admin-head"><span className="icon-tile blue"><ShieldCheck/></span><div><h2 id="grant-title">{t('permGrant')}</h2><p>{t('permNarrow')}</p></div></div>
      <form onSubmit={event => { event.preventDefault(); if (ready) dialog.current?.showModal() }} noValidate>
        <fieldset className="admin-tools" disabled={!data}><legend>{t('allowedActions')}</legend>{known.map(tool => <label key={tool}><input type="checkbox" data-testid={`tool-${tool}`} checked={tools.includes(tool)}
          onChange={event => setTools(items => event.target.checked ? [...items, tool] : items.filter(item => item !== tool))}/><span>{toolName(tool)}</span></label>)}</fieldset>
        <div className="admin-field"><label htmlFor="cap-input">{t('spendingLimit')}</label>
          <input id="cap-input" data-testid="cap-input" data-user-content inputMode="decimal" autoComplete="off" value={limit} onChange={event => setLimit(event.target.value)} aria-describedby="cap-help" aria-invalid={limit !== '' && cap === null}/>
          <p id="cap-help" data-testid="cap-help">{t(limit !== '' && cap === null ? 'capInvalid' : 'capHelp')}</p></div>
        <Button ref={trigger} type="submit" data-testid="review-permission" disabled={!ready}>{t(busy ? 'working' : 'permGrant')}</Button>
        {chosen.length === 0 || cap === null ? <p className="admin-reason">{t('permChooseFirst')}</p> : null}
      </form>
      <TechnicalDrawer value={data ? { permission_state: data.permission_state, permission_expires_at: data.permission_expires_at, allowed_tools: data.allowed_tools, cap_minor: data.cap_minor, native_tools: Object.keys(data.tools) } : null}/>
    </section>

    <section className="card admin-card" aria-labelledby="recipients-title">
      <div className="admin-head"><span className="icon-tile mint"><Users/></span><div><h2 id="recipients-title">{t('recipientsTitle')}</h2><p>{t('recipientSecond')}</p></div></div>
      <p data-testid="two-account-note">{t('twoAccounts')}</p>
      {!data ? <p data-testid="recipients-unavailable">{t(failed || error ? 'permUnavailable' : 'checking')}</p> : data.payees.length === 0 ? <p data-testid="recipients-empty">{t('recipientsEmpty')}</p> :
        <ul className="admin-rows" data-testid="recipients">{data.payees.map((row, index) => <li key={row.iban} data-testid="recipient-row">
          <div className="admin-row-text"><strong id={`recipient-${index}`}>{nameCell(row.display_name)}</strong><span data-user-content data-testid="recipient-account">{plain(row.iban)}</span></div>
          {editing?.iban === row.iban ? <form className="admin-inline" onSubmit={rename}><label htmlFor="edit-name">{t('newName')}</label>
            <input id="edit-name" ref={editField} data-testid="edit-name" data-user-content maxLength={200} value={editing.name} onChange={event => setEditing({ ...editing, name: event.target.value })}/>
            <Button type="submit" data-testid="propose-edit" disabled={!permitted}>{t('askChange')}</Button><Button type="button" variant="ghost" onClick={() => setEditing(null)}>{t('cancel')}</Button></form>
            : <div className="admin-row-actions"><Button variant="outline" data-testid="edit-recipient" aria-describedby={`recipient-${index}`} disabled={!permitted} onClick={() => setEditing({ iban: row.iban, revision: row.revision, name: row.display_name ?? '' })}>{t('changeName')}</Button>
              <Button variant="ghost" data-testid="remove-recipient" aria-describedby={`recipient-${index}`} disabled={!permitted} onClick={() => propose({ operation: 'delete', iban: row.iban, display_name: null, expected_revision: row.revision })}>{t('askRemove')}</Button></div>}
        </li>)}</ul>}
      <form className="admin-add" onSubmit={add}><h3>{t('addRecipient')}</h3>
        <div className="admin-field"><label htmlFor="new-account">{t('recipientAccount')}</label><input id="new-account" data-testid="new-account" data-user-content maxLength={128} autoComplete="off" value={account} onChange={event => setAccount(event.target.value)}/></div>
        <div className="admin-field"><label htmlFor="new-name">{t('nameOptional')}</label><input id="new-name" data-testid="new-name" data-user-content maxLength={200} autoComplete="off" value={name} onChange={event => setName(event.target.value)}/></div>
        <Button type="submit" data-testid="propose-add" disabled={!permitted || !account.trim() || listed}>{t('askAdd')}</Button>
        {listed ? <p role="status" data-testid="already-listed">{t('alreadyListed')}</p> : null}</form>
    </section>

    <section className="card admin-card" aria-labelledby="pending-title">
      <div className="admin-head"><span className="icon-tile amber"><Users/></span><div><h2 id="pending-title">{t('pendingChanges')}</h2></div></div>
      {!data ? <p>{t(failed || error ? 'permUnavailable' : 'checking')}</p> : pending.length === 0 ? <p data-testid="pending-empty">{t('pendingEmpty')}</p> :
        <ul className="admin-rows" data-testid="pending-changes">{pending.map((change, index) => {
          const own = change.requested_by === session.operator
          const stale = refused.includes(change.id) || outOfDate(change, data.payees)
          return <li key={change.id} data-testid="pending-change" data-change-id={change.id} data-own={String(own)} data-stale={String(stale)}>
            <div className="admin-row-text"><strong id={`change-${index}`}>{t(change.operation === 'delete' ? 'changeRemove' : change.expected_revision === 0 ? 'changeAdd' : 'changeRename')}</strong>
              {change.operation === 'upsert' ? <span>{nameCell(change.display_name)}</span> : null}<span data-user-content data-testid="change-account">{plain(change.iban)}</span>
              <span data-testid="change-requester">{t('askedBy', { person: person(change.requested_by) })}</span>
              {own ? <p className="admin-reason" data-testid="own-change-note">{t('ownChange')} {t('second_reviewer_required')}</p> : null}
              {stale ? <p className="admin-reason" data-testid="stale-note">{t('stale_change')}</p> : null}</div>
            <div className="admin-row-actions"><Button data-testid="approve-change" aria-describedby={`change-${index}`} disabled={!permitted || own || stale} onClick={() => approve(change)}>{t('approveChange')}</Button></div>
          </li>})}</ul>}
      <p>{t('staleStays')}</p>
      <TechnicalDrawer>{data ? <ul className="admin-raw">
        {data.payees.map(row => <li key={row.iban}>payee · revision {row.revision} · <span data-user-content>{plain(row.iban)}</span></li>)}
        {data.proposals.map(change => <li key={change.id}>proposal {change.id} · {change.operation} · {change.status} · requested_by {change.requested_by} · expected_revision {change.expected_revision} · <span data-user-content>{plain(change.iban)}{change.display_name ? ' · ' + plain(change.display_name) : ''}</span></li>)}
      </ul> : null}</TechnicalDrawer>
    </section>

    <dialog ref={dialog} className="arena-reset-dialog" aria-labelledby="grant-dialog-title" onClose={() => trigger.current?.focus()}>
      <h2 id="grant-dialog-title">{t('permGrant')}</h2>
      <p data-testid="clean-session-warning">{t('permClean')}</p><p>{t('permCleanScope')}</p>
      <ul className="admin-chips">{chosen.map(tool => <li key={tool}>{toolName(tool)}</li>)}</ul>
      <p data-testid="confirm-cap">{t('limitSummary', { value: cap === null ? '' : formatMinor(cap) })}</p>
      <div><Button variant="outline" autoFocus data-testid="cancel-mint" onClick={() => dialog.current?.close()}>{t('cancel')}</Button>
        <Button data-testid="confirm-mint" disabled={!ready} onClick={() => { dialog.current?.close(); if (cap !== null) act(async () => { await mutation('/capabilities/mint', csrf, { tools: chosen, cap_minor: cap }); setNotice('mintDone') }) }}>{t('permConfirm')}</Button></div>
    </dialog>
  </div>
}
