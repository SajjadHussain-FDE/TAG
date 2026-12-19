import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// Strict Content-Security-Policy for the platform operator page, production build only (Vite's dev server needs inline scripts).
// Also send it (plus frame-ancestors 'none') as a real HTTP header from whatever serves the built files.
const PLATFORM_CSP =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; " +
  "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'"
const platformCsp = (): Plugin => ({
  name: 'platform-csp',
  apply: 'build',
  transformIndexHtml: (html, ctx) =>
    ctx.filename.endsWith('platform.html')
      ? html.replace('<head>', `<head>\n    <meta http-equiv="Content-Security-Policy" content="${PLATFORM_CSP}" />`)
      : html,
})

export default defineConfig({
  plugins: [react(), tailwindcss(), platformCsp()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  server: { proxy: { '/api': 'http://localhost:8000' } },
  build: {
    rollupOptions: {
      // Two separate pages: the tenant app and the platform operator dashboard share no code path for auth or storage.
      input: { main: path.resolve(__dirname, 'index.html'), platform: path.resolve(__dirname, 'platform.html') },
    },
  },
})
