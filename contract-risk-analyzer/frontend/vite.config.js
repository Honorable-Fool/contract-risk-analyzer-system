import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const API = 'http://127.0.0.1:8000'

// The browser only talks to :5173; Vite forwards API calls to FastAPI.
// Cookies therefore stay same-origin. The Origin header is forwarded untouched,
// so the backend's OriginCheckMiddleware does its real job (see ALLOWED_ORIGINS
// and ALLOWED_ORIGIN_REGEX in config.py for the tunnel cases).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,   // fail loudly instead of hopping to 5174 (the backend's origin check only allows 5173)
    allowedHosts: [
      '.trycloudflare.com',                    // backup quick tunnel
      'riveting-borax-hammock.ngrok-free.dev', // permanent ngrok link
    ],
    proxy: {
      '/auth':      API,
      '/contracts': API,
      '/me':        API,
      '/health':    API,
    },
  },
})