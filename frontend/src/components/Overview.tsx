import { Activity, ArrowUpRight, Clock3, FileCheck2, KeyRound, LockKeyhole, MessageSquareText, ShieldCheck } from 'lucide-react'
import { Fragment } from 'react'
import { HeroArt, type HeroTone } from './HeroArt'
import { useRuntime } from '../api/runtime'
import { useCopy } from '../copy/context'
import { amount } from '../lib/utils'
import { TechnicalDrawer } from './CopyTools'
const stateKeys: Record<string, string> = { Secure: 'secure', 'Needs review': 'needsReview', 'Protection off': 'protectionOff', Offline: 'offline', 'Integrity check failed': 'integrityFailed' }
export function Countdown({ expiry, now }: { expiry: number; now: number }) {
  const { t } = useCopy()
  const seconds = Math.max(0, Math.ceil(expiry - now / 1000))
  return <span className="countdown"><Clock3 size={14}/>{seconds > 0 ? t('approvalRemaining', { time: `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}` }) : t('expired')}</span>
}
export function Overview({ onNavigate }: { onNavigate: (path: string) => void }) {
  const { status, account, reviews, event, now, error, balanceDelta } = useRuntime()
  const { t } = useCopy()
  if (!status) return <section className="card loading-card" role="status"><h1>{t('connecting')}</h1><p>{t('checking')}</p></section>
  const state = status.verification.passed === false || status.policy_verified === false ? 'Integrity check failed' : error ? 'Offline' : status.security_state
  const key = stateKeys[state]
  const tone: HeroTone = state === 'Secure' ? 'secure' : state === 'Needs review' ? 'review' : state === 'Offline' ? 'offline' : 'danger'
  const heading = state === 'Secure' ? 'secureTitle' : state === 'Needs review' ? 'reviewTitle' : state === 'Protection off' ? 'offTitle' : state === 'Offline' ? 'offlineTitle' : 'integrityTitle'
  const delay = status.latency_ms === null ? t('unavailable') : t(status.latency_ms < 1000 ? 'delay' : 'secondsDelay', { value: (status.latency_ms < 1000 ? status.latency_ms : status.latency_ms / 1000).toFixed(1) })
  const delayParts = delay.split(/(?<=:) /)
  const pending = reviews.find(review => review.status === 'pending_approval' && review.expiry_ts > now / 1000)
  const features = [
    { icon: ShieldCheck, title: 'containment', detail: status.mode === 'enforce' ? 'shieldOn' : 'shieldOff', tone: 'lavender' },
    { icon: KeyRound, title: 'permissions', detail: 'permissionsDescription', tone: 'blue', href: '/permissions' },
    { icon: MessageSquareText, title: 'reviews', detail: status.pending_count ? 'needsReview' : 'empty', tone: 'amber' },
    { icon: LockKeyhole, title: 'bank_lock', detail: 'bankLockDescription', tone: 'blue' },
    { icon: FileCheck2, title: 'receipt_log', detail: 'recordHonesty', tone: 'mint' },
    { icon: Activity, title: 'health', detail: status.gateway && !error ? 'connected' : 'offline', tone: 'lavender' },
  ]
  return <div className="overview-page"><div className="page-intro"><div><h1>{t(heading)}</h1><p>{t('overviewSubtitle')}</p></div><span className={`status-pill ${tone}`} data-testid="security-state" data-state={state} role="status">{t(key)}</span></div>
    <section className={`hero-card card ${tone}`} data-testid="overview-hero" data-run-id={account?.run_id ?? ''} data-event-sequence={event?.sequence ?? ''} data-event-layer={event?.layer ?? ''} aria-label={t('liveProtection')}><div className={`hero-stage${tone === 'secure' ? ' has-photo' : ''}`}>{tone === 'secure' ? <img className="hero-photo" data-testid="hero-photo" src="/hero-shield-rings.png" alt="" aria-hidden="true" draggable={false}/> : null}<HeroArt tone={tone} shieldOff={state === 'Protection off'}/><div className="hero-state">{t(state === 'Secure' ? 'activeSecure' : key)}</div><p className="hero-health" data-testid="hero-delay">{delayParts.map((part, index) => <Fragment key={index}>{index ? ' ' : null}<span>{part}</span></Fragment>)}</p></div><div className={`hero-well ${tone}`}><div className="well-copy"><strong>{status.pending_count ? t('heldCount', { count: status.pending_count, requests: status.pending_count === 1 ? 'request is' : 'requests are' }) : t(state === 'Secure' ? 'quiet' : key)}</strong><p>{state === 'Protection off' ? t('shield_off') : state === 'Integrity check failed' ? t('integrityFailed') : t('overviewSubtitle')}</p></div>{pending ? <Countdown expiry={pending.expiry_ts} now={now}/> : null}{state === 'Integrity check failed' ? <a className="review-action-pending" data-testid="open-activity" href="/activity?view=diagnostic" onClick={event => { event.preventDefault(); onNavigate('/activity?view=diagnostic') }}>{t('openActivity')}<ArrowUpRight size={16}/></a> : null}{state === 'Needs review' ? <a className="review-action-pending" href="/reviews" onClick={event => { event.preventDefault(); onNavigate('/reviews') }}>{t('openReview')}<ArrowUpRight size={16}/></a> : null}</div></section>
    <div className="section-caption"><h2>{t('glance')}</h2></div><section className="feature-grid">{features.map(feature => <article className="feature-card card" key={feature.title}><div className={`icon-tile ${feature.tone}`}><feature.icon/></div><div className="feature-content"><h3>{feature.href ? <a data-testid="open-permissions" href={feature.href} onClick={event => { event.preventDefault(); onNavigate(feature.href) }}>{t(feature.title)}</a> : t(feature.title)}</h3><p>{t(feature.detail)}</p></div></article>)}</section>
    <section className="account-strip card"><div><span className="account-label">{t('balance')}</span><strong data-testid="account-balance">{account && !error ? amount(account.balance_minor) : t('unavailable')}</strong><p className="practice-tag">{t('practice')}</p></div>{balanceDelta ? <div className="balance-delta" data-testid="balance-delta"><span>{t('beforeAfter')}</span><strong>{amount(balanceDelta.before)} → {amount(balanceDelta.after)}</strong></div> : null}</section>
    <section className="copy-verification card"><p>{status.verification.passed ? t('verificationCount', { count: status.verification.verified_records, records: status.verification.verified_records === 1 ? 'record' : 'records' }) : t(status.verification.passed === false ? 'integrityFailed' : status.verification.status === 'could_not_run' ? 'stateCouldNotRun' : 'checking')}</p><p>{t('checkedAt', { time: status.verification.verified_at ? new Date(status.verification.verified_at * 1000).toLocaleString() : t('unavailable') })}</p><TechnicalDrawer value={status}/></section>
  </div>
}
