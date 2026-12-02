// Single source for UI scans and copy lint. Match complete words, including hyphenated words.
export const plainBanned = ['Biscuit','Cedar','canonical','canonicalize','canonicalization','RFC','lineage','taint','WAL','SSE','HTTP','JSON','Ed25519','SHA','hash','hashes','Merkle','API','endpoint','endpoints','payload','payloads','CSRF','cookie','cookies','UUID','SQLite','Docker','backend','token','tokens','nonce','nonces','TTL','ledger','digest','digests','signature','signatures','envelope','gateway','enforce','pass-through','payee','registry','attenuation','mint','checkpoint','OWASP','operator','ms'] as const
export const honestyBanned = ['tamper-proof','tamper proof','locked record','blocking prompt injections','unhackable','100% secure'] as const
export const fallback = 'Something happened. See Technical details.'
export function matches(text: string, terms: readonly string[]) {
  return terms.filter(term => new RegExp('(?<![\\p{L}\\p{N}_])' + term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![\\p{L}\\p{N}_])', 'iu').test(text))
}
