import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Local development:
//   public site:      http://tessera.localhost:5173
//   a company:        http://<slug>.tessera.localhost:5173
// *.localhost resolves to 127.0.0.1 in browsers, so no DNS setup is needed.
// API calls are proxied to FastAPI with the original Host header kept (changeOrigin: false),
// because the backend decides which company a request belongs to from that header.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    allowedHosts: ['.tessera.localhost'],
    proxy: {
      '/api': { target: process.env.TESSERA_API_URL ?? 'http://localhost:8000', changeOrigin: false, xfwd: true },
    },
  },
})
