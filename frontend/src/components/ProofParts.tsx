import { FileCheck2 } from 'lucide-react'
import type { TamperResult, Verification } from '../api/client'
import { useCopy } from '../copy/context'
import { Button } from './ui/button'
import { TechnicalDrawer } from './CopyTools'
import { verificationState } from '../lib/verification'

export function VerificationSummary({ verification, onCheck, busy, headingId = 'records-check-title' }: { verification: Verification | null | undefined; onCheck: () => void; busy: boolean; headingId?: string }) {
  const { t } = useCopy()
  const state = verificationState(verification)
  const count = verification?.verified_records ?? 0
  const headline = state === 'verified' ? t('verificationCount', { count, records: count === 1 ? 'record' : 'records' })
    : t(state === 'mismatch' ? 'stateMismatch' : state === 'could_not_run' ? 'stateCouldNotRun' : 'stateNotRun')
  const checkpoint = verification?.checkpoint as { count?: number } | null | undefined
  return <div className={`verification-summary state-${state}`} data-testid="verification-summary">
    <div className="verification-headline"><span className={`icon-tile ${state === 'verified' ? 'mint' : state === 'not_run' ? 'blue' : 'amber'}`}><FileCheck2/></span>
      <div><h2 id={headingId}>{t('recordsCheck')}</h2><p data-testid="verification-state" data-verification-state={state}>{headline}</p>
        {verification?.verified_at ? <p>{t('checkedAt', { time: new Date(verification.verified_at * 1000).toLocaleString() })}</p> : null}</div>
      <Button data-testid="check-records" variant="outline" disabled={busy} onClick={onCheck}>{t(busy ? 'working' : 'checkRecords')}</Button></div>
    <p>{t('recordHonesty')}</p><p>{t('changedHonesty')}</p><p data-testid="reference-caveat">{t('referenceHonesty')}</p>
    <TechnicalDrawer value={verification ?? null}>{typeof checkpoint?.count === 'number' ? <p>{t('referenceBoundary', { count: checkpoint.count })}</p> : null}</TechnicalDrawer>
  </div>
}

export function TamperResultView({ result }: { result: TamperResult }) {
  const { t } = useCopy()
  const unchanged = result.copies_removed && result.live_head_before === result.live_head_after
  return <div className="tamper-result" data-testid="tamper-result" data-copies-removed={String(result.copies_removed)} data-live-unchanged={String(result.live_head_before === result.live_head_after)}>
    <ul>{result.cases.map(item => <li key={item.case} data-testid={`tamper-case-${item.case}`} data-detected-alone={String(item.detected_without_reference)} data-detected-reference={String(item.detected_with_reference)}>
      <strong>{t(item.case === 'row_edit' ? 'caseRowEdit' : 'caseTail')}</strong>
      <span>{item.detected_without_reference ? t('caught') : t('notCaughtAlone')}</span>
      {!item.detected_without_reference && item.detected_with_reference ? <span>{t('caughtReference')}</span> : null}</li>)}</ul>
    {result.cases.some(item => !item.detected_without_reference) ? <p>{t('referenceHonesty')}</p> : null}
    {unchanged ? <p data-testid="tamper-clean">{t('copyRemoved')}</p> : null}
    <TechnicalDrawer value={result}/>
  </div>
}
