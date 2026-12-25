import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:3000',
    // Uses a locally installed Chrome when present; otherwise run `npx playwright install chromium`.
    ...(process.env.PW_CHROME_PATH ? { launchOptions: { executablePath: process.env.PW_CHROME_PATH } } : {}),
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
  // Servers that already run are used as they are. Otherwise both start here, with their own database and without AI.
  webServer: process.env.E2E_BASE_URL ? undefined : [
    {
      command: `${process.env.PYTHON ?? 'python'} -m twiggy`, cwd: '../api', port: 4000, reuseExistingServer: true, timeout: 60_000,
      env: { DATABASE_URL: '', GROQ_API_KEY: '', GOOGLE_GENERATIVE_AI_API_KEY: '', SIM_SPEED: 'demo', ENV: 'test' },
    },
    { command: 'pnpm build && pnpm start', port: 3000, reuseExistingServer: true, timeout: 180_000 },
  ],
});
