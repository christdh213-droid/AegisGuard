import { readFileSync } from 'node:fs'

// Isolation contract: these values come only from scripts/run_ui_tests.py. There is deliberately no fallback path,
// so a spec can never read deployment credentials or write outside the isolated run's evidence folder.
function required(name: string) {
  const value = process.env[name]
  if (!value) throw new Error(name + ' is not set. Run browser tests only through scripts/run_ui_tests.py.')
  return value
}

export const credentials = JSON.parse(readFileSync(required('AEGIS_E2E_CREDENTIALS'), 'utf8')) as Record<string, string>
export const evidenceDirectory = required('AEGIS_E2E_EVIDENCE')
