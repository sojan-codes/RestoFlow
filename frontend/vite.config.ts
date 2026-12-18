import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const backend = process.env.RMS_BACKEND_URL ?? 'http://127.0.0.1:8010'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    // The browser sees one origin, as in production, so session cookies and CSRF
    // work without any CORS setup.
    proxy: {
      '/api': { target: backend },
      '/media': { target: backend },
      '/ws': { target: backend, ws: true },
    },
  },
  test: { environment: 'jsdom' },
})
