import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8011',
        changeOrigin: true,
        // Eval /run can exceed 3min (full graph × cases); keep long timeouts
        timeout: 900_000,
        proxyTimeout: 900_000,
        configure: (proxy) => {
          proxy.on('error', (err, _req, res) => {
            // Surface ECONNREFUSED as JSON instead of opaque HTML Bad Gateway
            const r = res as { writeHead?: (code: number, h: Record<string, string>) => void; end?: (b: string) => void }
            if (r?.writeHead && r?.end && !('headersSent' in r && (r as { headersSent?: boolean }).headersSent)) {
              r.writeHead(502, { 'Content-Type': 'application/json' })
              r.end(
                JSON.stringify({
                  detail: {
                    code: 'E_GATEWAY',
                    message:
                      '后端未就绪（8011）。请启动：uv run uvicorn offerpilot.main:app --reload --reload-dir src --host 127.0.0.1 --port 8011',
                  },
                }),
              )
            } else {
              console.error('[vite proxy]', err.message)
            }
          })
        },
      },
    },
  },
})
