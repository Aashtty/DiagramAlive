import { defineConfig } from 'vite'
const target = 'http://127.0.0.1:' + (process.env.DIAGRAMALIVE_PORT || '8000')
export default defineConfig({
  server: { host: '127.0.0.1', proxy: { '/api': target } },
  preview: { host: '127.0.0.1', proxy: { '/api': target } },
})
