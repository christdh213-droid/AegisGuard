import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { isSigningOut, request, type Account, type LayerEvent, type Reviews, type Session, type Status } from './client'
import type { components } from './schema'

type Runtime = {
  session: Session; status: Status | null; account: Account | null; reviews: Reviews['reviews'];
  event: LayerEvent | null; events: LayerEvent[]; streamOnline: boolean; now: number; error: string | null; refresh: () => Promise<void>;
  balanceDelta: { before: number; after: number } | null;
  decisionPresentations: Record<string, components['schemas']['Presentation']>;
  rememberDecision: (id: string, presentation: components['schemas']['Presentation']) => void;
}
const Context = createContext<Runtime | null>(null)

export function RuntimeProvider({ session, children }: { session: Session; children: ReactNode }) {
  const [status, setStatus] = useState<Status | null>(null)
  const [account, setAccount] = useState<Account | null>(null)
  const [reviews, setReviews] = useState<Reviews['reviews']>([])
  const [event, setEvent] = useState<LayerEvent | null>(null)
  const [events, setEvents] = useState<LayerEvent[]>([])
  const [streamOnline, setStreamOnline] = useState(false)
  const [decisionPresentations, setDecisionPresentations] = useState<Runtime['decisionPresentations']>({})
  const rememberDecision = useCallback((id: string, presentation: components['schemas']['Presentation']) => {
    setDecisionPresentations(previous => Object.fromEntries([...Object.entries(previous).filter(([key]) => key !== id), [id, presentation]].slice(-128)))
  }, [])
  const [error, setError] = useState<string | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const [balanceDelta, setBalanceDelta] = useState<Runtime['balanceDelta']>(null)
  const previous = useRef<Account | null>(null)
  const offset = useRef(0)
  const inflight = useRef(false)
  const refresh = useCallback(async () => {
    if (inflight.current || isSigningOut()) return
    inflight.current = true
    try {
      const [statusResult, accountResult, reviewsResult] = await Promise.allSettled([
        request<Status>('/status'), request<Account>('/account'), request<Reviews>('/reviews'),
      ])
      if (statusResult.status === 'fulfilled') { setStatus(statusResult.value); offset.current = statusResult.value.server_time * 1000 - Date.now() }
      if (reviewsResult.status === 'fulfilled') setReviews(reviewsResult.value.reviews)
      if (accountResult.status === 'fulfilled') {
        const nextAccount = accountResult.value
        setAccount(nextAccount)
        if (previous.current?.run_id !== nextAccount.run_id) setBalanceDelta(null)
        else if (previous.current && previous.current.balance_minor !== nextAccount.balance_minor) setBalanceDelta({ before: previous.current.balance_minor, after: nextAccount.balance_minor })
        previous.current = nextAccount
      }
      const failed = [statusResult, accountResult, reviewsResult].find(result => result.status === 'rejected')
      setError(failed?.status === 'rejected' ? (failed.reason instanceof Error ? failed.reason.message : 'Live workspace data is unavailable.') : null)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Live workspace status is unavailable.') }
    finally { inflight.current = false }
  }, [])

  useEffect(() => {
    const initial = window.setTimeout(() => void refresh(), 0)
    const timer = window.setInterval(() => { setNow(Date.now() + offset.current); if (!document.hidden) void refresh() }, 1000)
    const visibility = () => { if (!document.hidden) void refresh() }
    document.addEventListener('visibilitychange', visibility)
    const source = new EventSource('/operator-api/events')
    let heartbeatAt = Date.now()
    source.addEventListener('heartbeat', message => {
      try {
        const heartbeat = JSON.parse((message as MessageEvent<string>).data) as { gateway_connected: boolean }
        heartbeatAt = Date.now(); setStreamOnline(heartbeat.gateway_connected); void refresh()
      } catch { setStreamOnline(false) }
    })
    source.onerror = () => setStreamOnline(false)
    source.addEventListener('resync', () => { setEvents([]); setEvent(null); void refresh() })
    source.addEventListener('layer', message => { try {
      const next = JSON.parse((message as MessageEvent<string>).data) as LayerEvent
      setEvent(next); setEvents(previous => [...previous.filter(item => !(item.run_id === next.run_id && item.sequence === next.sequence)), next].slice(-512)); void refresh()
    } catch { setStreamOnline(false) } })
    const watchdog = window.setInterval(() => { if (Date.now() - heartbeatAt > 6000) setStreamOnline(false) }, 500)
    return () => { window.clearInterval(watchdog); window.clearTimeout(initial); window.clearInterval(timer); source.close(); document.removeEventListener('visibilitychange', visibility) }
  }, [refresh])

  return <Context.Provider value={{ session, status, account, reviews, event, events, streamOnline, now, error: error ?? (!streamOnline ? 'Live event stream is offline. Reconnecting…' : null), refresh, balanceDelta, decisionPresentations, rememberDecision }}>{children}</Context.Provider>
}

export function useRuntime() {
  const value = useContext(Context)
  if (!value) throw new Error('Workspace data requires an authenticated operator session.')
  return value
}
