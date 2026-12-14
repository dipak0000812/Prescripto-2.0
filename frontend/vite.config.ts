import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const apiTarget = process.env.VITE_PROXY_TARGET ?? 'http://127.0.0.1:8000'
const proxiedPaths = [
  '/auth',
  '/account',
  '/sessions',
  '/requests',
  '/waitlists',
  '/events',
  '/family',
  '/family-profiles',
  '/notifications',
  '/admin',
  '/operator',
  '/providers',
  '/provider-applications',
  '/provider',
  '/demo',
  '/twilio',
  '/dev',
  '/health',
  '/runtime-config.js',
]

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      proxiedPaths.map((path) => [
        path,
        {
          target: apiTarget,
          changeOrigin: true,
          ...(path !== '/health' && path !== '/runtime-config.js'
            ? {
                bypass(req) {
                  const accept = req.headers.accept ?? ''
                  if (
                    req.method === 'GET' &&
                    accept.includes('text/html') &&
                    !accept.includes('text/event-stream')
                  ) {
                    return '/index.html'
                  }
                },
              }
            : {}),
        },
      ]),
    ),
  },
})
