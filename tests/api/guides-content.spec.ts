import { test, expect } from '@playwright/test';
import { routes } from '../../utils/routes';
import { extractItineraryPaths, extractTitle } from '../../utils/api/html';

/**
 * Backend-level content checks: what the server returns for the guides pages,
 * independent of any browser rendering.
 */
test('guides list serves a healthy set of well-formed itinerary links @smoke', async ({ request }) => {
  const res = await request.get(routes.guides);
  expect(res.status()).toBe(200);
  const paths = extractItineraryPaths(await res.text());
  // The list is curated and changes over time, so assert shape and volume, not specific guides.
  expect(paths.length, 'itinerary links in served HTML').toBeGreaterThanOrEqual(5);
  for (const p of paths) expect(p).toMatch(/^\/view\/[a-z0-9]+\/[^/]+$/i);
});

test('every itinerary linked from the guides list resolves (first 5)', async ({ request }) => {
  const res = await request.get(routes.guides);
  const paths = extractItineraryPaths(await res.text()).slice(0, 5);
  expect(paths.length).toBeGreaterThan(0);
  for (const p of paths) {
    const r = await request.get(p);
    expect(r.status(), `${p} returned ${r.status()}`).toBeLessThan(400);
  }
});

test('7-day itinerary has a descriptive page title', async ({ request }) => {
  const res = await request.get(routes.sevenDayItinerary);
  expect(res.status()).toBe(200);
  expect(extractTitle(await res.text())).toMatch(/greece/i);
});
