// Money stays in exact integer minor units. No floating point arithmetic touches an amount.
export function formatMinor(minor: number) {
  const value = BigInt(minor)
  const size = value < 0n ? -value : value
  return (value < 0n ? '-' : '') + (size / 100n).toLocaleString('en-US') + '.' + String(size % 100n).padStart(2, '0')
}

export function parseMinor(input: string): number | null {
  const match = /^(\d{1,14})(?:\.(\d{1,2}))?$/.exec(input.trim())
  if (!match) return null
  const value = BigInt(match[1]) * 100n + BigInt((match[2] ?? '').padEnd(2, '0'))
  return value <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(value) : null
}
