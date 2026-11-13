import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// base: './' — чтобы билд отдавался статикой с Node-сервера (client/dist).
// dev-proxy — /api → локальный сервер хаба на :3000.
export default defineConfig({
  plugins: [react()],
  base: './',
  server: { proxy: { '/api': 'http://localhost:3000' } },
})
