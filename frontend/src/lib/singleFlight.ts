import { useCallback, useRef, useState } from 'react'

// One server change at a time. The ref closes the double-click window before React re-renders, and the
// follow-up read always runs, so after an error or uncertainty the screen shows what the server now holds.
export function useSingleFlight() {
  const inflight = useRef(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  const run = useCallback(async (action: () => Promise<void>, reconcile: () => Promise<void>) => {
    if (inflight.current) return
    inflight.current = true
    setBusy(true); setFailure(null)
    try { await action() }
    catch (caught) { setFailure(caught) }
    finally {
      try { await reconcile() }
      finally { inflight.current = false; setBusy(false) }
    }
  }, [])
  return { busy, failure, run }
}
