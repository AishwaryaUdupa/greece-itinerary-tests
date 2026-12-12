import { test, expect } from '@playwright/test';
import fx from '../../data/itinerary-costs.json';
import type { Assumptions, Component } from '../../utils/pricing/model';
import { CruiseBooking } from '../../utils/booking/cruise-queue';
import { collect, marginWith, plan, planDeferred, ROUTE, VOUCHERS } from '../../utils/booking/voucher-graph';

const a = fx.assumptions as Assumptions;
const comps = fx.components as Component[];
const peak = new CruiseBooking(comps, a, 'peak');
const rates = { price: peak.modelPrice, cruiseCost: 65, redemption: 0.5, topUpMargin: a.margin.activities };

test('graph walk visits every stop once, in route order', () => {
  expect(collect(ROUTE, VOUCHERS).map((v) => v.stop)).toEqual(['Athens', 'Santorini', 'Mykonos', 'Crete', 'Rhodes', 'Naxos']);
});

test('cheapest-first issuing never exceeds the peak budget and leaves the dearest voucher', () => {
  const p = plan(peak.maxVoucher(), rates);
  expect(p.spent).toBeLessThanOrEqual(p.budget);
  expect(p.left.map((v) => v.brand)).toContain('Spa day');
  expect(p.margin).toBeGreaterThanOrEqual(a.floorMargin);
});

test('vouchers cost margin: with these assumptions the margin does not improve', () => {
  const p = plan(peak.maxVoucher(), rates);
  expect(p.margin).toBeLessThan(p.marginNoVoucher);
  expect(marginWith([], rates)).toBe(p.marginNoVoucher);
});

test('a bigger redemption top-up can make a voucher margin-neutral or better', () => {
  const rich = { ...rates, redemption: 1, topUpMargin: 0.9 };
  const one = [{ stop: 'Athens', brand: 'Plaka cafe', cost: 3, value: 8 }];
  expect(marginWith(one, rich)).toBeGreaterThan(marginWith([], rates) - 0.05);
});

test('BFS from the cruise stop only reaches later stops', () => {
  expect(collect(ROUTE, VOUCHERS, 'Santorini', false).map((v) => v.stop)).toEqual(['Mykonos', 'Crete', 'Rhodes', 'Naxos']);
});

test('settling at the end of the trip improves the margin over paying at issue', () => {
  const now = plan(peak.maxVoucher(), rates);
  const d = planDeferred(rates, a.floorMargin);
  expect(d.margin).toBeGreaterThan(now.margin);
  expect(d.value).toBeGreaterThan(now.value);
  expect(d.margin).toBeLessThan(d.marginNoVoucher); // still below no vouchers on these assumptions
  // worst case: every voucher redeemed still respects the floor
  expect(marginWith(d.issued, { ...rates, redemption: 1, deferred: true })).toBeGreaterThanOrEqual(a.floorMargin);
});
