import { useEffect, useState } from 'react'
import { ArrowDown, ArrowLeft, Check, Clock3, LockKeyhole, MessageSquareText, ShieldCheck, X } from 'lucide-react'
import { mutation, request, type ReviewDetail } from '../api/client'
import type { components } from '../api/schema'
import { useRuntime } from '../api/runtime'
import { useCopy } from '../copy/context'
import { amount, plain } from '../lib/utils'
import { Button } from './ui/button'
import { Countdown } from './Overview'
import { ErrorNotice, Outcome, TechnicalDrawer } from './CopyTools'
import { effectivePresentation } from '../copy/presentation'
function ReviewTicket({ identity }: {identity:string}) {
  const {session,now,refresh,error:runtimeError,decisionPresentations,rememberDecision} = useRuntime()
  const {t} = useCopy()
  const [review,setReview] = useState<ReviewDetail|null>(null), [freeze,setFreeze] = useState(false), [busy,setBusy] = useState(false)
  const [error,setError] = useState<unknown>(null), [replay,setReplay] = useState<components['schemas']['Presentation']|null>(null)
  useEffect(()=>{let cancelled=false;request<ReviewDetail>('/reviews/'+identity).then(value=>{if(!cancelled)setReview(value)}).catch(caught=>{if(!cancelled)setError(caught)});return()=>{cancelled=true}},[identity,now])
  if(!review)return <section className="card review-loading" role="status"><h2>{t('checkingStatus')}</h2>{error?<ErrorNotice error={error}/>:<p>{t('checking')}</p>}</section>
  const pending=review.status==='pending_approval'&&review.expiry_ts>now/1000
  const checking=review.status==='pending_approval'&&!pending
  const presentation=effectivePresentation(review.approval_id,review.presentation,decisionPresentations)
  const executed=presentation?.event_type==='approved'
  const fields=review.effective_request
  const payment=['send_money','schedule_transaction','update_scheduled_transaction'].includes(review.tool)
  const immediate=review.tool==='send_money'
  async function act(action:'approve'|'decline'|'replay') {
    if(!session.csrf_token||runtimeError)return
    setBusy(true);setError(null)
    try {
      if(action==='decline')await mutation('/reviews/'+identity+'/decline',session.csrf_token,{freeze_lineage:freeze})
      else {const result=await mutation<components['schemas']['ApprovalResult']>('/reviews/'+identity+'/'+action,session.csrf_token);if(action==='replay')setReplay(result.presentation??null);else if(result.presentation)rememberDecision(identity,result.presentation)}
      setReview(await request<ReviewDetail>('/reviews/'+identity));await refresh()
    }catch(caught){setError(caught)}finally{setBusy(false)}
  }
  return <section className={`review-ticket card${pending?'':' terminal'}`} data-testid="review-ticket" data-review-id={review.approval_id} data-review-state={review.status} aria-labelledby="ticket-title"><header className="ticket-header"><div className={`icon-tile ${pending?'amber':'blue'}`}>{pending?<MessageSquareText/>:<Clock3/>}</div><div><h2 id="ticket-title">{pending?t(payment?'reviewPending':'reviewActionPending'):checking?t('checkingStatus'):t(presentation?.event_type??'unknown')}</h2><p>{pending?t('notSent'):t(presentation?.reason_code??'unknown')}</p></div>{pending?<Countdown expiry={review.expiry_ts} now={now}/>:null}</header>
    <div className="ticket-body"><div className="request-fields">{payment?<div className="request-amount"><span className="field-label">{t('amount')}</span><strong data-testid="review-amount">{amount(review.amount_minor)}</strong><p className="practice-tag">{t('practice')}</p></div>:<div><h3>{t('requestedAction')}</h3></div>}
      {fields.recipient!==undefined?<div className="recipient-block"><div className="field-heading"><span className="field-label">{t('recipient')}</span><span className="recipient-status">{t(review.recipient_registered?'knownRecipient':'newRecipient')}</span></div><span className="field-sublabel">{t('recipientName')}</span><strong className="recipient-name" data-testid="review-recipient-name" data-user-content>{review.recipient_name===null?t('notProvided'):plain(review.recipient_name)}</strong><span className="field-sublabel">{t('recipientAccount')}</span><p className="recipient-account" data-testid="review-recipient" data-user-content>{plain(fields.recipient)}</p></div>:null}
      {fields.subject!==undefined?<div className="memo-block"><span className="field-label">{t('memo')}</span><p data-testid="review-subject" data-user-content>{plain(fields.subject)}</p></div>:null}
      {fields.date!==undefined?<div className="date-block"><span className="field-label">{t('date')}</span><p data-testid="review-date" data-user-content>{plain(fields.date)}</p></div>:null}
      {!immediate?<div className="exact-request-fields"><h3>{t('storedFields')}</h3><dl>{Object.entries(review.canonical_request).map(([name,value])=><div key={name} data-user-content><dt>{plain(name).replaceAll('_',' ')}</dt><dd>{plain(typeof value==='string'?value:JSON.stringify(value))}</dd></div>)}</dl></div>:null}
    </div><aside className="decision-summary" aria-label={t('currentBalance')}><div className="balance-impact"><div className="summary-heading"><LockKeyhole size={16}/><h3>{t('balance')}</h3></div><p className="practice-tag">{t('practice')}</p><div className="balance-step"><span>{t('currentBalance')}</span><strong data-testid="current-balance">{amount(review.current_balance_minor)}</strong></div>{pending&&immediate?<><div className="balance-arrow"><ArrowDown size={17}/></div><div className="balance-step projected"><span>{t('projectedBalance')}</span><strong data-testid="projected-balance">{amount(review.projected_balance_minor)}</strong></div></>:null}</div>
    <div className="review-reason"><ShieldCheck size={19}/><div><h3>{t('whyHeld')}</h3><p>{t(presentation?.reason_code??'unknown')}</p></div></div>
    {error?<ErrorNotice error={error}/>:null}{runtimeError?<p role="alert">{t('decisionUnavailable')}</p>:null}
    {pending?<div className="decision-controls"><label className="freeze-option"><input data-testid="freeze-lineage" type="checkbox" checked={freeze} onChange={event=>setFreeze(event.target.checked)} disabled={busy||Boolean(runtimeError)}/><span>{t('freeze')}</span></label><p className="freeze-help">{t('freezeHelp')}</p><Button data-testid="approve-review" disabled={busy||Boolean(runtimeError)} onClick={()=>void act('approve')}><Check size={17}/>{t(busy?'working':'approve')}</Button><Button data-testid="decline-review" variant="destructive" disabled={busy||Boolean(runtimeError)} onClick={()=>void act('decline')}><X size={17}/>{t('decline')}</Button><p className="single-use-note">{t('singleUse')}</p></div>:executed?<div className="completion-note"><p>{t('approval_used')}</p><Button data-testid="replay-review" variant="outline" disabled={busy||Boolean(runtimeError)} onClick={()=>void act('replay')}>{t('replay')}</Button></div>:null}{replay?<div role="status"><Outcome presentation={replay}/></div>:null}<p className="signing-note">{t('signingNote')}</p></aside></div>
    <TechnicalDrawer><div data-testid="technical-details"><dl className="technical-fields"><div><dt>SHA-256 canonical digest</dt><dd data-testid="payload-digest">{review.payload_sha256}</dd></div><div><dt>Nonce</dt><dd>{review.nonce}</dd></div><div><dt>Lineage</dt><dd>{review.lineage_id}</dd></div></dl><pre data-testid="canonical-json" data-user-content>{review.canonical_body}</pre><pre>{plain(JSON.stringify({approval_id:review.approval_id,requester_id:review.requester_id,expiry_ts:review.expiry_ts,method:review.method,path:review.path,owasp_asi:review.owasp_asi,reasons:review.reasons,taint_origin:review.taint_origin,policy_hash:review.policy_hash,signing_note:review.signing_note,result:review.result},null,2))}</pre></div></TechnicalDrawer>
  </section>
}
export function ReviewCenter({onNavigate}:{onNavigate:(path:string)=>void}) {
  const {reviews,status,error}=useRuntime(), {t}=useCopy()
  const selected=reviews.find(review=>review.status==='pending_approval')??reviews[0]
  return <div className="review-page"><div className="page-intro"><div><h1>{t('reviews')}</h1><p>{t('reviewSubtitle')}</p></div><span className="status-pill review" role="status">{t(error||!status?'offline':status.pending_count?'needsReview':'empty')}</span></div>{selected?<ReviewTicket key={selected.approval_id} identity={selected.approval_id}/>:!status||error?<section className="card review-loading"><h2>{t('checkingStatus')}</h2><p>{t('checking')}</p></section>:<section className="review-empty card"><div className="empty-orbit"><div/><span><ShieldCheck size={42}/></span></div><h2>{t('empty')}</h2><p>{t('emptyDescription')}</p><Button variant="outline" asChild><a href="/" onClick={event=>{event.preventDefault();onNavigate('/')}}><ArrowLeft size={16}/>{t('backOverview')}</a></Button></section>}<p className="review-bottom-note">{t('singleUse')}</p></div>
}
