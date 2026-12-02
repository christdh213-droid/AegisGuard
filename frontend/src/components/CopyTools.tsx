import type { ReactNode } from 'react'
import { useCopy } from '../copy/context'
import { plain } from '../lib/utils'
import type { components } from '../api/schema'
import { Button } from './ui/button'
export function CopyToggle() {
  const { technical, toggle, t } = useCopy()
  return <Button variant="ghost" data-testid="technical-toggle" aria-pressed={technical} onClick={toggle}>{t('technicalToggle')}</Button>
}
export function TechnicalDrawer({ children, value }: { children?: ReactNode; value?: unknown }) {
  const { t } = useCopy()
  return <details data-technical data-testid="technical-drawer" className="copy-technical"><summary>{t('technicalDetails')}</summary>{children}{value !== undefined ? <pre>{plain(JSON.stringify(value, null, 2))}</pre> : null}</details>
}
export function Outcome({ presentation }: { presentation: components['schemas']['Presentation'] | null | undefined }) {
  const { t } = useCopy()
  const code = presentation?.event_type ?? 'unknown'
  const layer = presentation?.deciding_layer
  const headline = code === 'stopped' && layer ? layer === 'bank_lock' ? t('bankStopped') : t('stoppedBy', { layer: t(layer) }) : t(code)
  return <><h2 data-testid="outcome-headline">{headline}</h2><p data-testid="outcome-reason">{t(presentation?.reason_code === 'event_missing' ? 'checkDetails' : presentation?.reason_code ?? 'unknown')}</p></>
}
export function ErrorNotice({ error }: { error: unknown }) {
  const { t } = useCopy()
  return <div role="alert" className="form-error"><p>{t(error && typeof error === 'object' && 'copyCode' in error ? String(error.copyCode) : 'request_failed')}</p><TechnicalDrawer value={error instanceof Error ? error.message : String(error)}/></div>
}
