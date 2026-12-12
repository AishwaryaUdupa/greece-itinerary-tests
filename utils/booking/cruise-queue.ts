/**
 * SANTORINI CRUISE BOOKING QUEUE.
 * Rule: a group of at least 3 travellers is allocated the new pricing model; anyone still waiting is
 * priced with the baseline (flat markup) until enough people join. Bookings are held in a min-heap
 * ordered by arrival number. The queue is drained recursively whenever 3 members are present, and a
 * large party is split into several groups that are allocated in parallel.
 * The cost and prices are ASSUMPTIONS from data/itinerary-costs.json.
 */
import { baselineQuote, modelQuote } from '../pricing/model';
import type { Assumptions, Component, Season } from '../pricing/model';

export const MIN_GROUP = 3;
export type Booking = { id: string; party: number; seq: number };
export type Group = { ids: string[]; members: number; seasonPrice: number; total: number; pricing: 'model'; voucher: number; netMargin: number };
const r2 = (n: number) => Math.round(n * 100) / 100;

/** Min-heap keyed by arrival number (seq), so the earliest booking leaves first. */
export class MinHeap {
  private a: Booking[] = [];
  get size() { return this.a.length; }
  get members() { return this.a.reduce((s, b) => s + b.party, 0); }
  push(b: Booking) {
    this.a.push(b);
    let i = this.a.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (this.a[p].seq <= this.a[i].seq) break;
      [this.a[p], this.a[i]] = [this.a[i], this.a[p]];
      i = p;
    }
  }
  pop(): Booking | undefined {
    if (!this.a.length) return undefined;
    const top = this.a[0], last = this.a.pop()!;
    if (this.a.length) {
      this.a[0] = last;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1, r = l + 1;
        let m = i;
        if (l < this.a.length && this.a[l].seq < this.a[m].seq) m = l;
        if (r < this.a.length && this.a[r].seq < this.a[m].seq) m = r;
        if (m === i) break;
        [this.a[m], this.a[i]] = [this.a[i], this.a[m]];
        i = m;
      }
    }
    return top;
  }
}

/** Split one large party into floor(n/3) groups of 3; the remainder joins the last group. */
export function splitParty(n: number): number[] {
  if (n < MIN_GROUP) return [n];
  const k = Math.floor(n / MIN_GROUP);
  const sizes = Array(k).fill(MIN_GROUP);
  sizes[k - 1] += n - k * MIN_GROUP;
  return sizes;
}

/** Recursively empty the queue: take bookings in arrival order until 3 members are present, then recurse. */
export function drain(heap: MinHeap, out: { ids: string[]; members: number }[] = []) {
  if (heap.members < MIN_GROUP) return out;
  const ids: string[] = [];
  let members = 0;
  while (members < MIN_GROUP) {
    const b = heap.pop()!;
    ids.push(b.id);
    members += b.party;
  }
  if (ids.length === 1) {
    // one large party: split into groups of 3 (allocated in parallel by the caller)
    for (const size of splitParty(members)) out.push({ ids: [...ids], members: size });
  } else out.push({ ids, members });
  return drain(heap, out);
}

export class CruiseBooking {
  private heap = new MinHeap();
  private seq = 0;
  readonly groups: Group[] = [];
  private cruise: Component;
  /** voucherValue: face value per traveller of the brand voucher (a cost to us, valid at later stops on the route; assumed fully redeemed). */
  constructor(private components: Component[], private a: Assumptions, private season: Season, private voucherValue = 0, cruiseName = 'Santorini sunset cruise, Oia and caldera') {
    const c = components.find((x) => x.name === cruiseName);
    if (!c) throw new Error('cruise component not found');
    this.cruise = c;
  }
  /** per-person price under the new model for this season */
  get modelPrice() { return modelQuote([{ ...this.cruise, quantity: 1 }], this.season, this.a).price; }
  /** per-person price a waiting traveller sees (baseline flat markup) */
  get waitingPrice() { return baselineQuote([{ ...this.cruise, quantity: 1 }], this.a).price; }
  get waiting() { return this.heap.members; }
  /** margin per traveller after paying for the voucher */
  get netMarginPerPerson() { const p = this.modelPrice; return p > 0 ? r2(((p - this.cruise.unitCost - this.voucherValue) / p) * 10000) / 10000 : 0; }
  /** largest voucher per traveller that keeps the margin at or above `minMargin` (default: the floor margin) */
  maxVoucher(minMargin = this.a.floorMargin) { return Math.max(0, r2(this.modelPrice * (1 - minMargin) - this.cruise.unitCost)); }

  /** Arrival number is taken synchronously, so concurrent callers still get a strict order. */
  async book(id: string, party: number, delayMs = 0): Promise<void> {
    if (!Number.isInteger(party) || party < 1) throw new Error('party must be a whole number of 1 or more');
    if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
    this.heap.push({ id, party, seq: this.seq++ });
    const formed = drain(this.heap); // synchronous: no other booking can interleave
    // allocate every formed group in parallel
    const priced = await Promise.all(formed.map(async (g) => ({
      ids: g.ids, members: g.members, seasonPrice: this.modelPrice,
      total: r2(this.modelPrice * g.members), pricing: 'model' as const,
      voucher: r2(this.voucherValue * g.members), netMargin: this.netMarginPerPerson,
    })));
    this.groups.push(...priced);
  }
}
