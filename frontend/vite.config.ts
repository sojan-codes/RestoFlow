import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

const backend = process.env.RMS_BACKEND_URL ?? 'http://127.0.0.1:8010'

// "npm run preview" shows the built site with the same Content Security Policy as the real
// one, so a page that breaks it is noticed here. The line in the Caddyfile is the only source.
function policy() {
  const file = readFileSync(new URL('../deploy/Caddyfile', import.meta.url), 'utf8')
  const found = /Content-Security-Policy "([^"]+)"/.exec(file)?.[1]
  if (!found) throw new Error('deploy/Caddyfile has no Content-Security-Policy')
  return found.replace('; upgrade-insecure-requests', '') // There is no HTTPS on localhost.
}

// Where the site is opened. The backend puts the same address into QR codes and emails, so there
// is one setting for both. Only this one line of the file is used here.
const address =
  process.env.FRONTEND_URL ||
  loadEnv('development', fileURLToPath(new URL('../backend', import.meta.url)), 'FRONTEND_URL')
    .FRONTEND_URL ||
  'http://localhost:5173'
const { hostname } = new URL(address)
const onlyHere = ['localhost', '127.0.0.1'].includes(hostname)

const proxy = {
  '/api': { target: backend },
  '/media': { target: backend },
  '/ws': { target: backend, ws: true },
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    // Other devices get in only when the address above is one they can reach. IPv4 only, because
    // an IPv6 address can be reachable from the internet. The backend itself stays on this
    // computer: everything goes through the proxy here.
    host: onlyHere ? 'localhost' : '0.0.0.0',
    allowedHosts: [hostname],
    // The browser sees one origin, as in production, so session cookies and CSRF
    // work without any CORS setup.
    proxy,
  },
  preview: {
    port: 4173,
    strictPort: true,
    proxy,
    headers: { 'Content-Security-Policy': policy() },
  },
  test: { environment: 'jsdom' },
})
