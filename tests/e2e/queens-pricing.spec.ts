import { test, expect } from '@playwright/test';
import { attacks, placementMargin, solve, tiers } from '../../utils/booking/queens-pricing';
import { marginWith, planDeferred } from '../../utils/booking/voucher-graph';

const base = { price: 104, cruiseCost: 65, redemption: 0.5, topUpMargin: 0.25 };
const bundle = planDeferred(base, 0.05).issued;

test('the solver finds the known number of non-attacking placements', () => {
  expect(solve(4).solutions).toHaveLength(2);
  expect(solve(6).solutions).toHaveLength(4);
  expect(solve(8).solutions).toHaveLength(92);
});

test('every placement has distinct prices and no straight price ladder', () => {
  for (const p of solve(8).solutions) {
    expect(new Set(p).size).toBe(8);
    for (let i = 0; i < 8; i++) for (let j = i + 1; j < 8; j++) expect(attacks(i, p[i], j, p[j])).toBe(false);
  }
});

test('tiers run from the base price to the capped top price', () => {
  const t = tiers(104, 0.15, 8);
  expect(t[0]).toBe(104);
  expect(t[7]).toBeCloseTo(119.6, 2);
});

test('the no-attack rule alone does not change revenue or margin: every solution has the same total', () => {
  const prices = tiers(104, 0.15, 8);
  const totals = new Set(solve(8).solutions.map((p) => placementMargin(p, prices, bundle, { ...base, partnerShare: 0.5 }).revenue));
  expect(totals.size).toBe(1);
});

test('the gain over the flat price comes from the higher average price, not from the queens rule', () => {
  const prices = tiers(104, 0.15, 8);
  const r = { ...base, partnerShare: 0.5 };
  const q = placementMargin(solve(8, 1).solutions[0], prices, bundle, r);
  expect(q.margin).toBeGreaterThan(marginWith(bundle, { ...r, price: 104, deferred: true }));
});
