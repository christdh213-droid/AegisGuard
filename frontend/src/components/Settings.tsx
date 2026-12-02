import { useRef, useState } from 'react'
import { BookCheck, LogOut, RotateCcw, ShieldCheck, ShieldOff, Timer, UserRound } from 'lucide-react'
import { mutation } from '../api/client'
import { useRuntime } from '../api/runtime'
import { useCopy } from '../copy/context'
import { securityPill } from '../lib/security'
import { plain } from '../lib/utils'
import { Button } from './ui/button'
import { ErrorNotice, TechnicalDrawer } from './CopyTools'
import { useSingleFlight } from '../lib/singleFlight'
import './admin.css'

type ResetResult = { archive: { archive: string; head: string; records: number } }
const approvalTimes = [['standard', 'ttlStandard'], ['demo', 'ttlDemo'], ['test', 'ttlTest']] as const

export function Settings({ onSignOut }: { onSignOut: () => void }) {
  const { session, status, error, refresh } = useRuntime()
  const { t } = useCopy()
  const csrf = session.csrf_token ?? ''
  const { busy, failure, run } = useSingleFlight()
  const [archived, setArchived] = useState<ResetResult | null>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const resetTrigger = useRef<HTMLButtonElement>(null)
  // Only a current server answer counts. While offline, nothing is shown as confirmed.
  const live = error ? null : status
  const blocked = !live ? 'needsOnline' : !live.demo_mode ? 'needsDemo' : null
  const permitted = Boolean(!blocked && csrf && !busy)
  const rules = !live || live.policy_verified == null ? 'unchecked' : live.policy_verified ? 'verified' : 'changed'
  const profile = live?.approval_ttl_profile ?? null
  const seconds = live?.approval_ttl_seconds ?? null
  const pill = securityPill(status, error)
  const act = (action: () => Promise<void>) => void run(action, refresh)
  const reason = blocked ? <p className="admin-reason" data-testid={`reason-${blocked}`}>{t(blocked)}</p> : null

  if (!status) return <section className="card loading-card" role="status"><h1>{t('settings')}</h1><p>{t(error ? 'offline' : 'checking')}</p></section>

  return <div className="admin-page" data-testid="settings-page">
    <div className="page-intro"><div><h1>{t('settings')}</h1><p>{t('settingsSubtitle')}</p></div><span className={`status-pill ${pill.tone}`} data-testid="settings-security" data-state={pill.state} role="status">{t(pill.key)}</span></div>
    {error ? <p className="form-error" role="alert" data-testid="settings-offline">{t('offline')}</p> : null}
    {failure ? <ErrorNotice error={failure}/> : null}

    <section className="card admin-card" aria-labelledby="shield-title">
      <div className="admin-head"><span className="icon-tile lavender">{live?.mode === 'pass_through' ? <ShieldOff/> : <ShieldCheck/>}</span><div><h2 id="shield-title">{t('containment')}</h2>
        <p data-testid="settings-shield-state" data-mode={live?.mode ?? 'unknown'}>{t(live ? live.mode === 'enforce' ? 'shieldIsOn' : 'shieldIsOff' : 'unavailable')}</p></div></div>
      <div className="admin-choices" role="group" aria-labelledby="shield-title">{(['enforce', 'pass_through'] as const).map(mode => <Button key={mode} data-testid={`settings-mode-${mode}`} variant="ghost" aria-pressed={live?.mode === mode} disabled={!permitted}
        onClick={() => { if (live?.mode !== mode) act(async () => { await mutation('/settings/protection', csrf, { mode }, 'PUT') }) }}>{t(mode === 'enforce' ? 'shieldOn' : 'shieldOff')}</Button>)}</div>
      <p>{t('shieldOffExplain')}</p><p>{t('modeSubtitle')}</p><p>{t('shieldRestart')}</p>{reason}
    </section>

    <section className="card admin-card" aria-labelledby="ttl-title">
      <div className="admin-head"><span className="icon-tile blue"><Timer/></span><div><h2 id="ttl-title">{t('approvalTimeTitle')}</h2>
        <p data-testid="ttl-actual" data-seconds={seconds ?? ''} data-profile={profile ?? 'unknown'}>{seconds === null ? t('unavailable') : t('ttlActual', { seconds })}</p></div>
        {profile === 'demo' || profile === 'test' ? <span className="admin-badge status-pill review" data-testid="ttl-badge">{t(profile === 'demo' ? 'practiceBadge' : 'testBadge')}</span> : null}</div>
      <div className="admin-choices" role="group" aria-labelledby="ttl-title">{approvalTimes.filter(([name]) => name !== 'test' || live?.test_mode).map(([name, label]) => <Button key={name} data-testid={`ttl-${name}`} variant="ghost" aria-pressed={profile === name} disabled={!permitted}
        onClick={() => { if (profile !== name) act(async () => { await mutation('/settings/approval-ttl', csrf, { profile: name }, 'PUT') }) }}>{t(label)}</Button>)}</div>
      <p>{t('ttlNewOnly')}</p><p>{t('ttlRestart')}</p>{reason}
    </section>

    <section className="card admin-card" aria-labelledby="rules-title">
      <div className="admin-head"><span className={`icon-tile ${rules === 'verified' ? 'mint' : 'amber'}`}><BookCheck/></span><div><h2 id="rules-title">{t('safety_rules')}</h2>
        <p data-testid="rules-state" data-rules={rules} className={`admin-rules ${rules}`} role="status">{t(rules === 'verified' ? 'rulesVerified' : rules === 'changed' ? 'rulesChanged' : 'rulesUnchecked')}</p></div></div>
      <TechnicalDrawer value={{ policy_hash: live?.policy_hash ?? null, policy_verified: live?.policy_verified ?? null }}/>
    </section>

    <section className="card admin-card" aria-labelledby="reset-title">
      <div className="admin-head"><span className="icon-tile lavender"><RotateCcw/></span><div><h2 id="reset-title">{t('reset')}</h2><p>{t('resetExplain')}</p></div></div>
      <p data-testid="reset-effects">{t('resetEffects')} {t('resetKeeps')}</p>
      <div><Button ref={resetTrigger} data-testid="settings-reset" variant="outline" disabled={!permitted} onClick={() => dialog.current?.showModal()}><RotateCcw size={16}/>{t(busy ? 'working' : 'reset')}</Button></div>
      {archived ? <div data-testid="reset-result" data-records={archived.archive.records} role="status" className="admin-success"><p>{t('resetDone')}</p><p>{t('resetArchived', { count: archived.archive.records })}</p>
        <TechnicalDrawer><pre data-testid="reset-archive">{plain(JSON.stringify(archived.archive, null, 2))}</pre></TechnicalDrawer></div> : null}
      {reason}
    </section>

    <section className="card admin-card" aria-labelledby="reviewer-title">
      <div className="admin-head"><span className="icon-tile mint"><UserRound/></span><div><h2 id="reviewer-title">{t('reviewerTitle')}</h2>
        <p>{t('signedInAs')} <strong data-user-content data-testid="settings-reviewer">{session.display_name ?? session.operator.replace('operator_', '')}</strong></p></div></div>
      <div><Button data-testid="switch-reviewer" variant="outline" disabled={!csrf} onClick={onSignOut}><LogOut size={16}/>{t('switchReviewer')}</Button></div>
      <p>{t('switchHelp')}</p><p>{t('twoAccounts')}</p>
      <TechnicalDrawer value={{ operator: session.operator, expires_at: session.expires_at }}/>
    </section>

    <dialog ref={dialog} className="arena-reset-dialog" aria-labelledby="settings-reset-heading" onClose={() => resetTrigger.current?.focus()}>
      <h2 id="settings-reset-heading">{t('resetTitle')}</h2><p>{t('resetDescription')}</p>
      <div><Button variant="outline" autoFocus data-testid="settings-cancel-reset" onClick={() => dialog.current?.close()}>{t('cancel')}</Button>
        <Button data-testid="settings-confirm-reset" disabled={!permitted} onClick={() => { dialog.current?.close(); setArchived(null); act(async () => { setArchived(await mutation<ResetResult>('/demo/reset', csrf)) }) }}>{t('confirmReset')}</Button></div>
    </dialog>
  </div>
}
