import { test, expect } from '../../fixtures';
import fs from 'fs';
import { routes } from '../../utils/routes';
import { extractTitle } from '../../utils/api/html';
import { baselineQuote, modelQuote, type Assumptions, type Component, type Season } from '../../utils/pricing/model';

/**
 * FULL-STACK SCENARIO: price the real Greece 7-day itinerary, before and after the pricing model.
 * The backend serves the itinerary page; the browser shows it; the quote is built from
 * data/itinerary-costs.json (ASSUMED costs) and compared before vs after.
 * The page is checked live; the numbers are NOT live prices. Replace the fixture with collected prices.
 */
const fx = JSON.parse(fs.readFileSync('data/itinerary-costs.json', 'utf8')) as {
  route: string; days: number; assumptions: Assumptions; components: Component[];
};
const seasons: Season[] = ['off', 'shoulder', 'peak'];

test('the priced itinerary is the real 7-day Greece page, served and shown consistently @e2e @smoke', async ({ request, page, baseURL }) => {
  expect(fx.route).toBe(routes.sevenDayItinerary);
  const res = await request.get(fx.route);
  expect(res.status()).toBe(200);
  const backendTitle = extractTitle(await res.text());
  expect(backendTitle).toMatch(/greece/i);

  await page.goto(fx.route);
  await expect(page).toHaveTitle(/greece/i);
  expect(new URL(page.url()).origin).toBe(new URL(baseURL!).origin);
  expect(fx.days).toBe(7);
});

test('before vs after: model quote per season, with a comparison table @e2e', async ({}, testInfo) => {
  const before = baselineQuote(fx.components, fx.assumptions);
  const rows = seasons.map((s) => ({ s, q: modelQuote(fx.components, s, fx.assumptions) }));

  const table = [
    '| Season | Cost | Before (flat markup) | After (model) | Change | Margin after |',
    '|---|---|---|---|---|---|',
    ...rows.map(({ s, q }) => `| ${s} | ${q.cost.toFixed(2)} | ${before.price.toFixed(2)} | ${q.price.toFixed(2)} | ${(((q.price - before.price) / before.price) * 100).toFixed(1)}% | ${(q.margin * 100).toFixed(1)}% |`),
  ].join('\n');
  await testInfo.attach('price-comparison.md', { body: table, contentType: 'text/markdown' });

  // cost is the same either way: only the selling price differs
  for (const { q } of rows) expect(q.cost).toBe(before.cost);
  // seasonal ordering: off < shoulder < peak
  expect(rows[0].q.price).toBeLessThan(rows[1].q.price);
  expect(rows[1].q.price).toBeLessThan(rows[2].q.price);
  // every season keeps at least the floor margin
  for (const { q } of rows) expect(q.margin).toBeGreaterThanOrEqual(fx.assumptions.floorMargin - 1e-4);
});

test('model quote is consistent: totals equal the sum of lines, and it is deterministic @e2e', async () => {
  for (const s of seasons) {
    const a = modelQuote(fx.components, s, fx.assumptions);
    const b = modelQuote(fx.components, s, fx.assumptions);
    expect(b).toEqual(a);
    expect(a.price).toBeCloseTo(a.lines.reduce((t, l) => t + l.price, 0), 2);
    for (const l of a.lines) expect(l.price).toBeGreaterThan(l.cost);
  }
});

test('floor margin protects the price when the season factor is deep off-peak @e2e', async () => {
  const harsh: Assumptions = { ...fx.assumptions, seasonFactor: { ...fx.assumptions.seasonFactor, off: 0.5 } };
  const q = modelQuote(fx.components, 'off', harsh);
  for (const l of q.lines) expect(l.price).toBeGreaterThanOrEqual(Math.round((l.cost / (1 - harsh.floorMargin)) * 100) / 100 - 0.01);
});
