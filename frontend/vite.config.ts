import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // Under the UI test runner the proxy must target its isolated operator, never the deployment default port.
  if (process.env.AEGIS_UI_RUNNER === '1' && !process.env.AEGIS_OPERATOR_URL) {
    throw new Error('AEGIS_OPERATOR_URL is required under the UI test runner; the default operator port is forbidden.')
  }
  return{ plugins: [react(), tailwindcss()], server: { port: 5173, strictPort: true, proxy: {
    '/operator-api': { target: env.AEGIS_OPERATOR_URL || 'http://127.0.0.1:8002', changeOrigin: false },
  } } }
})
