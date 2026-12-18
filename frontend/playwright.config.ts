import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  testMatch: "*.spec.ts",
  timeout: 90000,
  workers: 1,
  use: {
    channel: "chrome",
    baseURL: process.env.BASE_URL || "http://127.0.0.1:8876",
    locale: "zh-CN",
    viewport: { width: 1440, height: 950 },
  },
});
