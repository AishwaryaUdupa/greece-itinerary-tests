/**
 * VOUCHER ALLOCATION OVER THE ROUTE GRAPH.
 * Route stops are nodes (adjacency list). Each stop offers one brand voucher with a cost to us (paid at
 * issue, worst case) and a face value. Pass A walks the graph and issues the cheapest vouchers first
 * (min-heap by cost) until the voucher budget (CruiseBooking.maxVoucher) is exhausted. Pass B takes the
 * vouchers left over in a queue ordered by highest value (max-heap) and swaps one in for the lowest-value
 * issued voucher when the swap still fits the budget and does not lower the margin.
 * ALL STOPS, COSTS, VALUES AND RATES BELOW ARE ASSUMPTIONS.
 */
export type Voucher = { stop: string; brand: string; cost: number; value: number };
export type RouteGraph = Map<string, string[]>;

export const ROUTE: RouteGraph = new Map([
  ['Athens', ['Santorini']], ['Santorini', ['Mykonos']], ['Mykonos', ['Crete']],
  ['Crete', ['Rhodes']], ['Rhodes', ['Naxos']], ['Naxos', []],
]);
export const VOUCHERS: Voucher[] = [
  { stop: 'Athens', brand: 'Plaka cafe', cost: 3, value: 8 },
  { stop: 'Santorini', brand: 'Winery tasting', cost: 5, value: 12 },
  { stop: 'Mykonos', brand: 'Beach club', cost: 6, value: 15 },
  { stop: 'Crete', brand: 'Knossos guided tour', cost: 8, value: 20 },
  { stop: 'Rhodes', brand: 'Old town dinner', cost: 10, value: 30 },
  { stop: 'Naxos', brand: 'Spa day', cost: 14, value: 40 },
];

class Heap<T> {
  private a: T[] = [];
  constructor(private before: (x: T, y: T) => boolean) {}
  get size() { return this.a.length; }
  push(v: T) { this.a.push(v); let i = this.a.length - 1; while (i > 0) { const p = (i - 1) >> 1; if (!this.before(this.a[i], this.a[p])) break; [this.a[i], this.a[p]] = [this.a[p], this.a[i]]; i = p; } }
  pop(): T | undefined {
    if (!this.a.length) return undefined;
    const top = this.a[0], last = this.a.pop()!;
    if (this.a.length) { this.a[0] = last; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i; if (l < this.a.length && this.before(this.a[l], this.a[m])) m = l; if (r < this.a.length && this.before(this.a[r], this.a[m])) m = r; if (m === i) break; [this.a[m], this.a[i]] = [this.a[i], this.a[m]]; i = m; } }
    return top;
  }
}

const r2 = (n: number) => Math.round(n * 100) / 100;

/** Visit every stop reachable from `start` (breadth first) and collect its voucher. */
export function collect(graph: RouteGraph, vouchers: Voucher[], start = 'Athens', includeStart = true): Voucher[] {
  const byStop = new Map(vouchers.map((v) => [v.stop, v]));
  const seen = new Set([start]), q = [start], out: Voucher[] = [];
  while (q.length) {
    const s = q.shift()!;
    const v = byStop.get(s);
    if (v && (includeStart || s !== start)) out.push(v);
    for (const n of graph.get(s) ?? []) if (!seen.has(n)) { seen.add(n); q.push(n); }
  }
  return out;
}

export type Plan = {
  issued: Voucher[]; left: Voucher[]; spent: number; budget: number; value: number;
  margin: number; marginNoVoucher: number; steps: string[];
};
export type Rates = { price: number; cruiseCost: number; redemption: number; topUpMargin: number; deferred?: boolean; partnerShare?: number };

/** margin per traveller after vouchers. rates.partnerShare is the share of the voucher cost a partner brand pays (0 to 1). Default: cost paid at issue. With rates.deferred: cost is paid only for the redeemed share, settled at the end of the trip. A redeemed voucher brings cash top-up spend at the activities margin. */
export function marginWith(issued: Voucher[], r: Rates): number {
  const cost = issued.reduce((s, v) => s + v.cost, 0) * (r.deferred ? r.redemption : 1) * (1 - (r.partnerShare ?? 0));
  const uplift = issued.reduce((s, v) => s + v.value * r.redemption * r.topUpMargin, 0);
  return Math.round(((r.price - r.cruiseCost - cost + uplift) / r.price) * 10000) / 10000;
}

/** Budget of voucher cost (face cost per traveller) that keeps the margin >= minMargin. Deferred: only the redeemed share is paid, so the budget grows by 1 / redemption. */
export function maxVoucherDeferred(r: Rates, minMargin: number): number {
  const headroom = Math.max(0, r.price * (1 - minMargin) - r.cruiseCost);
  return r2(headroom / r.redemption);
}

/** Deferred settlement: vouchers can only be redeemed at stops AFTER the cruise stop, found by breadth-first search. */
/**
 * SPEND CAP: expected voucher cost (redeemed share) may not exceed `capShare` of the gross margin on the booking
 * (price - cruise cost). capShare = 1 means no extra cap beyond the margin floor.
 */
export function voucherCap(r: Rates, minMargin: number, capShare: number): number {
  const gross = Math.max(0, r.price - r.cruiseCost);
  return Math.min(maxVoucherDeferred(r, minMargin), r2((capShare * gross) / r.redemption));
}

export function planDeferred(r: Rates, minMargin: number, cruiseStop = 'Santorini', graph = ROUTE, vouchers = VOUCHERS, capShare = 1): Plan {
  const dr = { ...r, deferred: true };
  const reachable = collect(graph, vouchers, cruiseStop, false);
  const p = plan(voucherCap(r, minMargin, capShare), dr, graph, reachable);
  p.steps.unshift(`BFS from ${cruiseStop}: ${reachable.map((v) => v.stop).join(' > ')}`);
  return p;
}

export function plan(budget: number, r: Rates, graph = ROUTE, vouchers = VOUCHERS): Plan {
  const steps: string[] = [];
  const cheap = new Heap<Voucher>((x, y) => x.cost < y.cost);
  vouchers.forEach((v) => cheap.push(v));
  const issued: Voucher[] = [], left: Voucher[] = [];
  let spent = 0, exhausted = false;
  // Pass A: cheapest first until the budget is exhausted
  for (let v = cheap.pop(); v; v = cheap.pop()) {
    if (!exhausted && spent + v.cost <= budget) { issued.push(v); spent = r2(spent + v.cost); steps.push(`A issue ${v.brand} (cost ${v.cost}), spent ${spent}`); }
    else { exhausted = true; left.push(v); }
  }
  if (exhausted) steps.push(`A budget exhausted at ${spent} of ${budget}; ${left.length} vouchers left`);
  // Pass B: queue of leftovers, highest value first; swap in when it fits and the margin does not fall
  const queue = new Heap<Voucher>((x, y) => x.value > y.value);
  left.forEach((v) => queue.push(v));
  const stillLeft: Voucher[] = [];
  for (let v = queue.pop(); v; v = queue.pop()) {
    const lowest = [...issued].sort((x, y) => x.value - y.value)[0];
    if (!lowest || v.value <= lowest.value) { stillLeft.push(v); continue; }
    const next = issued.filter((x) => x !== lowest).concat(v);
    const cost = next.reduce((s, x) => s + x.cost, 0);
    if (cost <= budget && marginWith(next, r) >= marginWith(issued, r)) {
      steps.push(`B swap ${lowest.brand} -> ${v.brand}, margin ${marginWith(issued, r)} -> ${marginWith(next, r)}`);
      issued.splice(0, issued.length, ...next); spent = r2(cost); stillLeft.push(lowest);
    } else { steps.push(`B keep ${lowest.brand}; ${v.brand} would ${cost > budget ? 'break the budget' : 'lower the margin'}`); stillLeft.push(v); }
  }
  return { issued, left: stillLeft, spent, budget, value: issued.reduce((s, v) => s + v.value, 0), margin: marginWith(issued, r), marginNoVoucher: marginWith([], r), steps };
}
