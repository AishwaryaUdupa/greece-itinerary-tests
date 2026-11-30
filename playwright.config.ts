import { defineConfig, devices } from '@playwright/test';
import dotenv from 'dotenv';

dotenv.config();

// Travel planner under test. Wanderlog's Greece trip planner by default.
const BASE_URL = process.env.BASE_URL || 'https://wanderlog.com';
const CI = !!process.env.CI;
// Sharded CI runs write a blob report per shard; a later job merges them into one HTML/JUnit report.
const BLOB = process.env.PW_BLOB === '1';
// Workers per runner. Politeness budget = shards x workers, each shard on its own runner/IP.
const WORKERS = Number(process.env.PW_WORKERS ?? 2);

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  forbidOnly: CI,
  retries: CI ? 2 : 0,
  workers: CI ? WORKERS : undefined, // be polite to a third-party site
  globalSetup: './global-setup.ts', // staggers shard start so runners do not hit the site at the same instant
  timeout: 45_000,
  expect: { timeout: 10_000 },

  reporter: BLOB
    ? [['blob'], ['list']]
    : [
    ['list'],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
    ['junit', { outputFile: 'test-results/junit.xml' }],
    ['json', { outputFile: 'test-results/results.json' }],
  ],

  use: {
    baseURL: BASE_URL,
    locale: 'en-US',
    timezoneId: 'Europe/Athens',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },

  projects: [
    // Desktop traveller planning at a laptop
    { name: 'desktop-chrome', testDir: './tests/ui', use: { ...devices['Desktop Chrome'] } },
    { name: 'desktop-firefox', testDir: './tests/ui', use: { ...devices['Desktop Firefox'] } },
    // Traveller browsing on a phone while commuting
    { name: 'mobile-chrome', testDir: './tests/ui', use: { ...devices['Pixel 7'] } },
    { name: 'mobile-safari', testDir: './tests/ui', use: { ...devices['iPhone 14'] } },
    // API agent: HTTP-level backend checks (no browser)
    { name: 'availability', testDir: './tests/api' },
    // Full-stack scenarios: backend + frontend asserted together in one test
    { name: 'e2e', testDir: './tests/e2e', use: { ...devices['Desktop Chrome'] } },
    // Performance budgets (run alone with --workers=1; see .github/workflows/performance.yml)
    { name: 'performance', testDir: './tests/perf', retries: 0, use: { ...devices['Desktop Chrome'] } },
  ],
});
