/**
 * CURRENCY PRESSURE AS A FEEDBACK WEIGHT ON PRICE.
 * Pressure label (calm/watch/stress) -> level p in [0,1] -> costs rise by costSensitivity * p while the published
 * price list is still the old one. Each loop measures the margin error against the calm-case margin and nudges a
 * weight w (the price uplift): w += rate * error. This is a feedback (error-correcting) loop, not a trained network.
 * ALL SENSITIVITIES, THE RATE, THE CAP AND THE DEMAND ELASTICITY ARE ASSUMPTIONS.
 */
import { modelQuote } from './model';
import type { Assumptions, Component, Season } from './model';

export type Pressure = 'calm' | 'watch' | 'stress';
export const LEVEL: Record<Pressure, number> = { calm: 0, watch: 0.5, stress: 1 };
export type FeedbackConfig = { costSensitivity: number; rate: number; maxWeight: number; elasticity: number; loops: number };
export const DEFAULTS: FeedbackConfig = { costSensitivity: 0.08, rate: 2, maxWeight: 0.15, elasticity: 1, loops: 50 };
export type Outcome = {
  pressure: Pressure; weight: number; loops: number;
  cost: number; priceNoFeedback: number; priceFeedback: number;
  marginTarget: number; marginNoFeedback: number; marginFeedback: number;
  profitNoFeedback: number; profitFeedback: number; // per traveller, after an assumed demand response
};
const r4 = (n: number) => Math.round(n * 10000) / 10000;
const r2 = (n: number) => Math.round(n * 100) / 100;

export function feedback(components: Component[], season: Season, a: Assumptions, pressure: Pressure, cfg: FeedbackConfig = DEFAULTS): Outcome {
  const calm = modelQuote(components, season, a);                    // published price list, set while calm
  const target = (calm.price - calm.cost) / calm.price;
  const shock = 1 + cfg.costSensitivity * LEVEL[pressure];
  const cost = r2(calm.cost * shock);                                // what the trip now costs us
  let w = 0, used = 0;
  for (; used < cfg.loops; used++) {
    const margin = (calm.price * (1 + w) - cost) / (calm.price * (1 + w));
    const next = Math.min(cfg.maxWeight, Math.max(0, w + cfg.rate * (target - margin)));
    if (Math.abs(next - w) < 1e-6) break;
    w = next;
  }
  const pF = r2(calm.price * (1 + w));
  const demand = (uplift: number) => Math.max(0, 1 - cfg.elasticity * uplift);
  return {
    pressure, weight: r4(w), loops: used, cost, priceNoFeedback: calm.price, priceFeedback: pF, marginTarget: r4(target),
    marginNoFeedback: r4((calm.price - cost) / calm.price), marginFeedback: r4((pF - cost) / pF),
    profitNoFeedback: r2(calm.price - cost), profitFeedback: r2(demand(w) * (pF - cost)),
  };
}
