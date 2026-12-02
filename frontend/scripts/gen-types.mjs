import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'

const root = resolve(fileURLToPath(new URL('../..', import.meta.url)))
const python = process.platform === 'win32' ? resolve(root, '.venv/Scripts/python.exe') : resolve(root, '.venv/bin/python')
for (const [command, args] of [[python, ['-m', 'scripts.export_operator_openapi', '--output', 'frontend/.openapi.json']], [process.execPath, [resolve(root, 'frontend/node_modules/openapi-typescript/bin/cli.js'), 'frontend/.openapi.json', '--output', 'frontend/src/api/schema.d.ts']]]) {
  const result = spawnSync(command, args, { cwd: root, stdio: 'inherit' })
  if (result.status !== 0) process.exit(result.status ?? 1)
}
