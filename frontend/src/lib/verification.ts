import type { Verification } from '../api/client'

export type VerificationState = 'verified' | 'mismatch' | 'could_not_run' | 'not_run'
export function verificationState(verification: Verification | null | undefined): VerificationState {
  if (!verification) return 'not_run'
  if (verification.status === 'verified' || (verification.status == null && verification.passed === true)) return 'verified'
  if (verification.status === 'mismatch' || (verification.status == null && verification.passed === false)) return 'mismatch'
  if (verification.status === 'could_not_run') return 'could_not_run'
  return 'not_run'
}

