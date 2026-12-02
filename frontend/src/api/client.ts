import type { components } from './schema'
import { text } from '../copy/dictionary'

export type Session = components['schemas']['Session']
export type Status = components['schemas']['Status']
export type Account = components['schemas']['Account']
export type Review = components['schemas']['Review']
export type ReviewDetail = components['schemas']['ReviewDetail']
export type Reviews = components['schemas']['Reviews']
export type LayerEvent = components['schemas']['LayerEvent']
export type Verification = components['schemas']['Verification']
export type Preflight = components['schemas']['Preflight']
export type Evidence = components['schemas']['Evidence']
export type AuditRecords = components['schemas']['AuditRecords']
export type TamperResult = components['schemas']['TamperResult']

export class ApiError extends Error {
  status: number
  copyCode: string
  rawDetail: string
  constructor(message: string, status: number, code = 'request_failed') { super(text(code)); this.status = status; this.copyCode = code; this.rawDetail = message }
}

// The server no longer recognizes this session, so the app returns to sign-in.
export const SESSION_ENDED = 'aegis:session-ended'
export function expireSession() { window.dispatchEvent(new Event(SESSION_ENDED)) }

// Signing out ends the server session. Background reads pause first, so none is sent after it has ended.
let signingOut = false
export function setSigningOut(value: boolean) { signingOut = value }
export function isSigningOut() { return signingOut }

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/operator-api${path}`, { credentials: 'same-origin', ...options,
    headers: { ...(options.body ? { 'content-type': 'application/json' } : {}), ...options.headers } })
  const payload: unknown = await response.json()
  if (!response.ok) {
    const detail = typeof payload === 'object' && payload && 'detail' in payload ? String(payload.detail) : 'The operator service could not complete this request.'
    const code = typeof payload === 'object' && payload && 'presentation' in payload ? (payload.presentation as { reason_code?: string })?.reason_code : undefined
    if (code === 'sign_in_required') expireSession()
    throw new ApiError(detail, response.status, code)
  }
  return payload as T
}

export function mutation<T>(path: string, csrf: string, body?: object, method = 'POST') {
  return request<T>(path, { method, headers: { 'x-csrf-token': csrf }, ...(body ? { body: JSON.stringify(body) } : {}) })
}
