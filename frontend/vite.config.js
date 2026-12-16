import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// The dev server proxies /api to FastAPI, so the browser talks to one origin
// (no CORS in development). 127.0.0.1, not "localhost": on macOS "localhost"
// can resolve to IPv6 ::1 while uvicorn listens on IPv4 (found in Stage 1).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true, // also listen on the LAN so a phone can test camera capture
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
})
