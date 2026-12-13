import { defineConfig } from '@playwright/test'

const url = process.env.DIAGRAMALIVE_URL || 'http://127.0.0.1:5173'
export default defineConfig({
  testDir: './tests',
  retries: 0,
  workers: 2,
  use: {
    baseURL: url,
    reducedMotion: 'reduce',
    launchOptions: { executablePath: process.env.CHROME_PATH || undefined },
  },
  webServer: process.env.DIAGRAMALIVE_URL ? undefined : {
    command: 'npm run dev -- --host 127.0.0.1 --port 5173 --strictPort',
    url,
    reuseExistingServer: true,
    timeout: 25_000,
  },
})
