import { defineConfig, devices } from '@playwright/test'

// Three processes, all started fresh for every run so the demo data is always clean:
// a fake Claude API, the real backend on its own `app_e2e` database, and the production
// build of the review screen.
const backend = 'uv run --directory ../backend python -m'

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? 'github' : 'list',
  use: {
    baseURL: 'http://localhost:5174',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      name: 'Fake model',
      command: `${backend} e2e.fake_anthropic`,
      url: 'http://127.0.0.1:8790',
      reuseExistingServer: false,
    },
    {
      name: 'API',
      command: `${backend} e2e.serve`,
      url: 'http://127.0.0.1:8001/health',
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      name: 'Review screen',
      command: 'npm run build && npx vite preview --port 5174 --strictPort',
      url: 'http://localhost:5174',
      env: { API_URL: 'http://127.0.0.1:8001' },
      reuseExistingServer: false,
    },
  ],
})
