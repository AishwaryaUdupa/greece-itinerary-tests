/**
 * QUEENS PRICING: depth-first search with backtracking.
 * Board: row r = the r-th buyer in arrival order, column c = a price tier (tier 0 is the base price, tier n-1 is
 * the capped top price). A queen at (r, c) means buyer r pays tier c. Two queens attack each other when they share
 *  - a column: two buyers pay the same price, or
 *  - a diagonal: the gap between their tiers equals the gap between their arrival positions, i.e. the prices lie on
 *    a straight ladder that a patient buyer could predict.
 * A solution is a placement of n non-attacking queens. The DFS places one queen per row, tries tiers from the highest
 * price down, prunes any square that is attacked, and backtracks when a row has no safe square.
 * ALL TIERS, THE CAP AND THE VOUCHER TERMS ARE ASSUMPTIONS; demand at higher prices is NOT modelled.
 */
import { marginWith } from './voucher-graph';
import type { Rates, Voucher } from './voucher-graph';

export type Placement = number[]; // placement[r] = tier chosen for buyer r

export function tiers(base: number, cap: number, n: number): number[] {
  if (n === 1) return [base];
  return Array.from({ length: n }, (_, i) => Math.round(base * (1 + (cap * i) / (n - 1)) * 100) / 100);
}

export function attacks(r1: number, c1: number, r2: number, c2: number): boolean {
  return c1 === c2 || Math.abs(r1 - r2) === Math.abs(c1 - c2);
}

export type Search = { solutions: Placement[]; nodes: number };

/** DFS over rows. `limit` stops early after that many solutions (use Infinity to count them all). */
export function solve(n: number, limit = Infinity): Search {
  const solutions: Placement[] = [];
  const placed: number[] = [];
  let nodes = 0;
  const dfs = (row: number): void => {
    if (solutions.length >= limit) return;
    if (row === n) { solutions.push([...placed]); return; }
    for (let c = n - 1; c >= 0; c--) {            // highest price first
      nodes++;
      let safe = true;
      for (let r = 0; r < row; r++) if (attacks(r, placed[r], row, c)) { safe = false; break; }
      if (!safe) continue;                         // prune
      placed[row] = c;
      dfs(row + 1);
      placed.pop();                                // backtrack
    }
  };
  dfs(0);
  return { solutions, nodes };
}

/** Revenue-weighted margin of a placement, with the partner-funded voucher bundle. */
export function placementMargin(p: Placement, prices: number[], bundle: Voucher[], rates: Rates): { revenue: number; margin: number; avgPrice: number } {
  let revenue = 0, profit = 0;
  for (const c of p) {
    const price = prices[c];
    const m = marginWith(bundle, { ...rates, price, deferred: true });
    revenue += price; profit += price * m;
  }
  return { revenue: Math.round(revenue * 100) / 100, margin: profit / revenue, avgPrice: Math.round((revenue / p.length) * 100) / 100 };
}
