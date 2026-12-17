import {defineConfig} from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  use: {
    baseURL: process.env.PROMETHEUS_WEB_URL ?? "http://localhost:3000",
    channel: process.env.PROMETHEUS_BROWSER_CHANNEL || undefined,
    trace: "retain-on-failure",
  },
  expect: {timeout: 20_000},
});
