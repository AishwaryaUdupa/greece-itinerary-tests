import { test, expect } from '@playwright/test';
import fx from '../../data/itinerary-costs.json';
import { Assumptions, Component } from '../../utils/pricing/model';
import { CruiseBooking, MinHeap, splitParty, drain } from '../../utils/booking/cruise-queue';

const a = fx.assumptions as Assumptions;
const comps = fx.components as Component[];
const mk = () => new CruiseBooking(comps, a, 'shoulder');

test('heap returns bookings in arrival order', () => {
  const h = new MinHeap();
  [5, 1, 4, 2, 3].forEach((s) => h.push({ id: `b${s}`, party: 1, seq: s }));
  expect([1, 2, 3, 4, 5].map(() => h.pop()!.seq)).toEqual([1, 2, 3, 4, 5]);
});

test('splitParty keeps groups of at least 3', () => {
  expect(splitParty(3)).toEqual([3]);
  expect(splitParty(7)).toEqual([3, 4]);
  expect(splitParty(9)).toEqual([3, 3, 3]);
  expect(splitParty(2)).toEqual([2]);
});

test('queue empties when three members fill in; 1 and 2 wait at the baseline price', async () => {
  const c = mk();
  await c.book('solo', 1);
  expect(c.groups).toHaveLength(0);
  expect(c.waiting).toBe(1);
  await c.book('pair', 2);
  expect(c.groups).toHaveLength(1);
  expect(c.groups[0].members).toBe(3);
  expect(c.waiting).toBe(0);
  expect(c.groups[0].pricing).toBe('model');
});

test('a family of 3 is allocated the new model price', async () => {
  const c = mk();
  await c.book('family', 3);
  expect(c.groups[0].total).toBeCloseTo(c.modelPrice * 3, 2);
});

test('a large party is split and allocated in parallel', async () => {
  const c = mk();
  await c.book('crowd', 9);
  expect(c.groups.map((g) => g.members)).toEqual([3, 3, 3]);
  expect(c.groups.reduce((s, g) => s + g.members, 0)).toBe(9);
});

test('concurrent bookings never lose or double-count a traveller', async () => {
  const c = mk();
  const parties = [1, 2, 1, 4, 2, 7, 1, 3, 2, 1];
  await Promise.all(parties.map((p, i) => c.book(`p${i}`, p, (i * 7) % 5)));
  const total = parties.reduce((s, p) => s + p, 0);
  const grouped = c.groups.reduce((s, g) => s + g.members, 0);
  expect(grouped + c.waiting).toBe(total);
  expect(c.waiting).toBeLessThan(3);
  for (const g of c.groups) expect(g.members).toBeGreaterThanOrEqual(3);
});

test('rejects an invalid party size', async () => {
  await expect(mk().book('bad', 0)).rejects.toThrow();
});

test('a voucher within the floor margin keeps the margin at or above the floor', async () => {
  for (const season of ['off', 'shoulder', 'peak'] as const) {
    const max = new CruiseBooking(comps, a, season).maxVoucher();
    const c = new CruiseBooking(comps, a, season, max);
    expect(c.netMarginPerPerson).toBeGreaterThanOrEqual(a.floorMargin - 0.0005);
    const over = new CruiseBooking(comps, a, season, max + 1);
    expect(over.netMarginPerPerson).toBeLessThan(a.floorMargin);
  }
});

test('each allocated group carries its voucher value and net margin', async () => {
  const c = new CruiseBooking(comps, a, 'peak', 10);
  await c.book('family', 3);
  expect(c.groups[0].voucher).toBe(30);
  expect(c.groups[0].netMargin).toBeCloseTo((104 - 65 - 10) / 104, 3);
});
