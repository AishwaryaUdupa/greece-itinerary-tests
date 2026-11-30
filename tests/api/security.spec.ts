import { test, expect } from '@playwright/test';
import { routes } from '../../utils/routes';

/**
 * Baseline transport and header hygiene. These protect every visitor and take
 * milliseconds; a regression usually means a proxy or CDN config changed.
 */
test('plain HTTP is redirected to HTTPS @smoke', async ({ playwright, baseURL }) => {
  test.skip(!baseURL!.startsWith('https://'), 'only meaningful against an HTTPS site');
  const http = baseURL!.replace('https://', 'http://');
  const ctx = await playwright.request.newContext({ baseURL: http, maxRedirects: 0 });
  const res = await ctx.get(routes.planner);
  expect([301, 302, 307, 308]).toContain(res.status());
  expect(res.headers()['location']).toMatch(/^https:\/\//);
  await ctx.dispose();
});

test('responses carry baseline security headers', async ({ request }) => {
  const res = await request.get(routes.planner);
  const h = res.headers();
  expect.soft(h['strict-transport-security'], 'HSTS').toMatch(/max-age=\d{6,}/);
  expect.soft(h['x-content-type-options'], 'X-Content-Type-Options').toBe('nosniff');
});

test('error pages do not leak server internals', async ({ request }) => {
  const res = await request.get(routes.unknownTrip);
  const body = await res.text();
  expect(body).not.toMatch(/stack trace|at \S+ \(\/|node_modules|ECONNREFUSED/i);
  expect(res.headers()['x-powered-by'] ?? '').not.toMatch(/\d+\.\d+/);
});
