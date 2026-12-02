import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
export function cn(...inputs: ClassValue[]) { return twMerge(clsx(inputs)) }

export function amount(minor: number) {
  return new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(minor / 100)
}

export function plain(value: unknown): string {
  return Array.from(String(value ?? '')).map(character => {
    const code = character.codePointAt(0)!
    const control = code <= 31 || (code >= 127 && code <= 159) || code === 0x200e || code === 0x200f || (code >= 0x202a && code <= 0x202e) || (code >= 0x2066 && code <= 0x2069)
    return control ? `\\u${code.toString(16).padStart(4, '0')}` : character
  }).join('')
}
