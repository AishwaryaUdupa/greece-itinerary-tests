import { test, expect } from '@playwright/test';
import fx from '../../data/itinerary-costs.json';
import type { Assumptions, Component } from '../../utils/pricing/model';
import { feedback, DEFAULTS } from '../../utils/pricing/pressure-feedback';

const a = fx.assumptions as Assumptions;
const comps = fx.components as Component[];

test('calm pressure leaves the price and margin unchanged', () => {
  const o = feedback(comps, 'peak', a, 'calm');
  expect(o.weight).toBe(0);
  expect(o.priceFeedback).toBe(o.priceNoFeedback);
});

test('stress cuts the margin without feedback and the feedback weight restores it', () => {
  const o = feedback(comps, 'peak', a, 'stress');
  expect(o.marginNoFeedback).toBeLessThan(o.marginTarget);
  expect(o.marginFeedback).toBeCloseTo(o.marginTarget, 3);
  expect(o.weight).toBeGreaterThan(0);
  expect(o.weight).toBeLessThanOrEqual(DEFAULTS.maxWeight);
});

test('profit improves with feedback only while demand is not too elastic', () => {
  const low = feedback(comps, 'peak', a, 'stress', { ...DEFAULTS, elasticity: 1 });
  const high = feedback(comps, 'peak', a, 'stress', { ...DEFAULTS, elasticity: 4 });
  expect(low.profitFeedback).toBeGreaterThan(low.profitNoFeedback);
  expect(high.profitFeedback).toBeLessThan(high.profitNoFeedback);
});

test('the weight never exceeds the cap even when the shock is large', () => {
  const o = feedback(comps, 'peak', a, 'stress', { ...DEFAULTS, costSensitivity: 0.5 });
  expect(o.weight).toBe(DEFAULTS.maxWeight);
});
