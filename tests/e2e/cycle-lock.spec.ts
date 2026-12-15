import { test, expect } from '@playwright/test';
import { CycleSelling, CYCLE_DEFAULTS, Mutex } from '../../utils/booking/cycle-lock';
import { marginWith } from '../../utils/booking/voucher-graph';

const base = { price: 104, cruiseCost: 65, redemption: 0.5, topUpMargin: 0.25 };

test('the mutex runs callers one at a time, in the order they asked', async () => {
  const m = new Mutex();
  const log: number[] = [];
  await Promise.all([3, 2, 1, 0].map((i) => m.run(async () => { await new Promise((r) => setTimeout(r, i)); log.push(i); })));
  expect(log).toEqual([3, 2, 1, 0]);
});

test('ten simultaneous buyers each get a unique slot and no cycle oversells', async () => {
  const c = new CycleSelling(base);
  const sales = await Promise.all(Array.from({ length: 10 }, (_, i) => c.buy(`b${i}`, (i * 3) % 4)));
  expect(new Set(sales.map((s) => `${s.cycle}-${s.slot}`)).size).toBe(10);
  const per = new Map<number, number>();
  sales.forEach((s) => per.set(s.cycle, (per.get(s.cycle) ?? 0) + 1));
  for (const n of per.values()) expect(n).toBeLessThanOrEqual(CYCLE_DEFAULTS.slots);
});

test('when a cycle ends the next buyer pays the next selling rate, up to the cap', async () => {
  const c = new CycleSelling(base);
  const sales: Awaited<ReturnType<typeof c.buy>>[] = [];
  for (let i = 0; i < 12; i++) sales.push(await c.buy(`b${i}`));
  const rates = sales.map((s) => s.rate);
  expect(rates.slice(0, 3)).toEqual([104, 104, 104]);
  expect(rates[3]).toBeCloseTo(109.2, 2);
  expect(rates[rates.length - 1]).toBeCloseTo(104 * (1 + CYCLE_DEFAULTS.maxUplift), 2);
  for (let i = 1; i < rates.length; i++) expect(rates[i]).toBeGreaterThanOrEqual(rates[i - 1]);
});

test('a partner paying about a third of voucher cost brings margin back to the no-voucher level', () => {
  const none = (base.price - base.cruiseCost) / base.price;
  const withPartner = (f: number) => new CycleSelling(base, { ...CYCLE_DEFAULTS, partnerShare: f });
  const m = (f: number) => marginWith(withPartner(f).bundle, { ...base, deferred: true, partnerShare: f });
  expect(m(0)).toBeLessThan(none);
  expect(m(0.31)).toBeGreaterThanOrEqual(none - 0.001);
  expect(m(0.5)).toBeGreaterThan(none);
});
