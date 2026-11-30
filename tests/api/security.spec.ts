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

/**
 * KNOWN GAPS: at the time of writing the site sends neither header. They are
 * marked test.fail(): the suite stays green while the gap exists, and turns red
 * ("expected to fail but passed") the day it is fixed, which is the cue to
 * delete the marker and keep the test as a regression guard.
 */
test('responses send HSTS (known gap)', async ({ request }) => {
  test.fail(true, 'Site does not currently send Strict-Transport-Security');
  const h = (await request.get(routes.planner)).headers();
  expect(h['strict-transport-security'], 'HSTS').toMatch(/max-age=\d{6,}/);
});

test('responses send X-Content-Type-Options: nosniff (known gap)', async ({ request }) => {
  test.fail(true, 'Site does not currently send X-Content-Type-Options');
  const h = (await request.get(routes.planner)).headers();
  expect(h['x-content-type-options'], 'X-Content-Type-Options').toBe('nosniff');
});

test('error pages do not leak server internals', async ({ request }) => {
  const res = await request.get(routes.unknownTrip);
  const body = await res.text();
  expect(body).not.toMatch(/stack trace|at \S+ \(\/|node_modules|ECONNREFUSED/i);
  expect(res.headers()['x-powered-by'] ?? '').not.toMatch(/\d+\.\d+/);
});
