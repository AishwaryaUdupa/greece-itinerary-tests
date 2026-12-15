/**
 * SELLING CYCLES WITH A LOCK.
 * A mutex serialises every purchase, so two buyers can never take the same slot. Each cycle sells `slots` places
 * at one rate and comes with the voucher bundle (funded in part by a partner brand). When the cycle's slots are
 * gone, the cycle ends and the next buyer is sold at the next selling rate (a step up, capped).
 * ALL RATES, SLOTS, SHARES AND VOUCHER TERMS ARE ASSUMPTIONS.
 */
import { marginWith, planDeferred } from './voucher-graph';
import type { Rates, Voucher } from './voucher-graph';

/** Promise-chain mutex: callers run one at a time, in the order they asked. */
export class Mutex {
  private tail: Promise<void> = Promise.resolve();
  async run<T>(fn: () => Promise<T> | T): Promise<T> {
    let release!: () => void;
    const next = new Promise<void>((r) => (release = r));
    const prev = this.tail;
    this.tail = prev.then(() => next);
    await prev;
    try { return await fn(); } finally { release(); }
  }
}

export type CycleConfig = { slots: number; step: number; maxUplift: number; partnerShare: number; floorMargin: number };
export const CYCLE_DEFAULTS: CycleConfig = { slots: 3, step: 0.05, maxUplift: 0.15, partnerShare: 0.5, floorMargin: 0.05 };
export type Sale = { buyer: string; cycle: number; slot: number; rate: number; uplift: number; voucherCost: number; margin: number };

const r2 = (n: number) => Math.round(n * 100) / 100;

export class CycleSelling {
  private lock = new Mutex();
  private sold = 0;
  readonly sales: Sale[] = [];
  readonly bundle: Voucher[];
  constructor(private base: Rates, private cfg: CycleConfig = CYCLE_DEFAULTS) {
    this.bundle = planDeferred(base, cfg.floorMargin).issued; // bundle fixed from the base price
  }
  /** Buy one place. The lock decides who is first; a full cycle ends and the next buyer pays the next rate. */
  async buy(buyer: string, delayMs = 0): Promise<Sale> {
    if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
    return this.lock.run(() => {
      const cycle = Math.floor(this.sold / this.cfg.slots);
      const slot = this.sold % this.cfg.slots;
      const uplift = Math.min(this.cfg.maxUplift, cycle * this.cfg.step);
      const rate = r2(this.base.price * (1 + uplift));
      const margin = marginWith(this.bundle, { ...this.base, price: rate, deferred: true, partnerShare: this.cfg.partnerShare });
      const sale = { buyer, cycle, slot, rate, uplift, voucherCost: r2(this.bundle.reduce((s, v) => s + v.cost, 0) * (1 - this.cfg.partnerShare)), margin };
      this.sold++; this.sales.push(sale);
      return sale;
    });
  }
}
