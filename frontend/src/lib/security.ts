import type { Status } from '../api/client'

// The shared header pill, with the established precedence: integrity failure, offline, off, review, secure.
export function securityPill(status: Status | null, error: string | null) {
  const state = status?.verification.passed === false || status?.policy_verified === false ? 'Integrity check failed' : error || !status ? 'Offline' : status.security_state
  const key = state === 'Secure' ? 'secure' : state === 'Needs review' ? 'needsReview' : state === 'Protection off' ? 'protectionOff' : state === 'Offline' ? 'offline' : 'integrityFailed'
  const tone = state === 'Secure' ? 'secure' : state === 'Needs review' ? 'review' : state === 'Offline' ? 'offline' : 'danger'
  return { state, key, tone }
}
