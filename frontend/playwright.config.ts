import { defineConfig, devices } from '@playwright/test'

// Browser tests of each milestone's journey. Needs the docker compose services (Postgres,
// Mailpit, mock OIDC). Starts its own backend (port 8001, database tessera_e2e, reset on every
// run) with the background worker beside it, and Vite (port 5174), so it never touches dev
// servers or dev data.
const API_PORT = 8001
const WEB_PORT = 5174
const python = process.env.E2E_PYTHON ?? '.venv/bin/python'

export default defineConfig({
  testDir: './e2e',
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    ...devices['Desktop Chrome'],
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: [
    {
      cwd: '../backend',
      // The worker (ticket emails, scheduled jobs) runs in the background of the same command,
      // so Playwright stops it with the API.
      command: `${python} scripts/prepare_e2e_db.py && (${python} -m app.worker & ${python} -m uvicorn app.main:app --port ${API_PORT})`,
      url: `http://localhost:${API_PORT}/healthz`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        TESSERA_DATABASE_URL:
          process.env.E2E_DATABASE_URL ?? 'postgresql+psycopg://tessera:tessera@localhost:55432/tessera_e2e',
        TESSERA_PUBLIC_BASE_URL: `http://tessera.localhost:${WEB_PORT}`,
        TESSERA_BASE_DOMAIN: 'tessera.localhost',
        TESSERA_EMAIL_BACKEND: 'smtp',
        TESSERA_SALES_EMAIL: 'sales@tessera.localhost', // pilot requests (marketing.spec.ts)
        TESSERA_SMTP_HOST: 'localhost',
        TESSERA_SMTP_PORT: '1025',
        // Payment is simulated with a signed webhook (see the spec); no Stripe calls are made.
        TESSERA_STRIPE_SECRET_KEY: '',
        TESSERA_STRIPE_PRICE_ID: '',
        TESSERA_STRIPE_WEBHOOK_SECRET: 'whsec_e2e',
        // Ticket emails: batch for 8 s (not 2 minutes), long enough for a comment then a status
        // change in the UI to share one email, and check every second.
        TESSERA_NOTIFY_BATCH_SECONDS: '8',
        TESSERA_WORKER_POLL_SECONDS: '1',
      },
    },
    {
      command: `npx vite --port ${WEB_PORT} --strictPort`,
      url: `http://localhost:${WEB_PORT}/signup`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { TESSERA_API_URL: `http://localhost:${API_PORT}` },
    },
  ],
})
