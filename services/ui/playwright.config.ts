// End-to-end smoke test (Guide §10): register → profile → validate → verdict card, against a RUNNING system.
//   E2E_BASE_URL=http://localhost:8080 npx playwright test          (docker compose / cluster ingress)
// Chromium: `npx playwright install chromium` once, or set CHROME_PATH to an installed Chrome.
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  expect: { timeout: 120_000 },
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    launchOptions: process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {},
  },
});
