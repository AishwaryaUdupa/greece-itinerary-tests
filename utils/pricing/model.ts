/**
 * ITINERARY PRICING MODEL (cost-plus with a season factor and a margin floor).
 * Deterministic and transparent: no machine learning, no training data. Every number is an
 * ASSUMPTION held in data/itinerary-costs.json until real collected prices replace it.
 */
export type Season = 'off' | 'shoulder' | 'peak';
export type Category = 'flights' | 'lodging' | 'transport' | 'activities';
export type Component = { name: string; category: Category; unitCost: number; quantity: number; location?: string };
export type Assumptions = {
  currency: string;
  /** margin on the selling price per category, e.g. 0.15 means price = cost / (1 - 0.15) */
  margin: Record<Category, number>;
  /** demand multiplier applied to the marked-up price */
  seasonFactor: Record<Season, number>;
  /** the selling price may never give less margin than this, whatever the season */
  floorMargin: number;
  /** what the "before" (baseline) approach charged: a flat markup on cost */
  baselineMarkup: number;
};
export type PricedLine = { name: string; category: Category; cost: number; price: number };
export type Quote = { season: Season; cost: number; price: number; margin: number; lines: PricedLine[] };

const round2 = (n: number) => Math.round(n * 100) / 100;

export function lineCost(c: Component): number {
  return round2(c.unitCost * c.quantity);
}

/** BEFORE: flat markup on cost, season ignored. */
export function baselineQuote(components: Component[], a: Assumptions): Quote {
  const lines = components.map((c) => ({ name: c.name, category: c.category, cost: lineCost(c), price: round2(lineCost(c) * (1 + a.baselineMarkup)) }));
  return summarise('shoulder', lines);
}

/** AFTER: category margin, then season factor, never below the floor margin. */
export function modelQuote(components: Component[], season: Season, a: Assumptions): Quote {
  const lines = components.map((c) => {
    const cost = lineCost(c);
    const marked = (cost / (1 - a.margin[c.category])) * a.seasonFactor[season];
    const floor = cost / (1 - a.floorMargin);
    return { name: c.name, category: c.category, cost, price: round2(Math.max(marked, floor)) };
  });
  return summarise(season, lines);
}

function summarise(season: Season, lines: PricedLine[]): Quote {
  const cost = round2(lines.reduce((s, l) => s + l.cost, 0));
  const price = round2(lines.reduce((s, l) => s + l.price, 0));
  return { season, cost, price, margin: price > 0 ? round2(((price - cost) / price) * 10000) / 10000 : 0, lines };
}
