import type { components } from '../api/schema'
type Presentation = components['schemas']['Presentation']
// Response-only failure provenance survives record refresh/navigation in this session.
// It is never persisted into the audit store or browser storage.
export function effectivePresentation(id: string | null | undefined, stored: Presentation | null | undefined, responses: Record<string, Presentation>) {
  return id && responses[id] || stored
}
