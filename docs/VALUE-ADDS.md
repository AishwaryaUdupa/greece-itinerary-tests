# Value adds

Features built on top of the pricing model. All numbers use assumed costs and voucher terms from `data/itinerary-costs.json` and `utils/booking/voucher-graph.ts`, not collected prices.

## Voucher spend cap
**What it does:** limits the expected cost of brand vouchers given to cruise travellers to a chosen share of the gross margin on the booking (`voucherCap()` and `planDeferred()` in `utils/booking/voucher-graph.ts`). Vouchers are paid for only when redeemed, settled at the end of the trip, and only stops after the cruise (found by breadth-first search) can be redeemed.

**Why it helps:** it protects the margin while still giving travellers a reason to buy at later stops.

Peak season, per traveller (price EUR 104, cost EUR 65, 50% redemption):

| Cap (share of gross margin) | Vouchers issued | Face value | Margin | If all redeemed |
| --- | --- | --- | --- | --- |
| 0% (no vouchers) | none | 0 | 37.5% | 37.5% |
| 10% | Beach club | 15 | 36.4% | 35.3% |
| 20% | Beach club, Knossos tour | 35 | 35.0% | 32.5% |
| 50% or 100% | four vouchers | 105 | 31.9% | 26.2% |

**Limit:** a cap reduces the margin lost to vouchers. It does not raise the margin above the no-voucher level unless a partner brand funds the voucher (see selling cycles below) or its face value is far above its cost.

## Selling cycles, a lock and a partner brand
**What it does:** every cruise purchase goes through a lock (`utils/booking/cycle-lock.ts`), so two buyers never take the same slot. A cycle sells 3 places at one rate. When it is full, the next buyer pays the next selling rate (a 5% step, capped at 15%). Each cycle carries the voucher bundle, and a partner brand pays a share of the voucher cost.

**Peak margin per traveller (50% redemption, four vouchers):**

| Partner pays | Cycle 1 (EUR 104) | Cycle 2 (EUR 109.20) | Cycle 3 (EUR 114.40) |
| --- | --- | --- | --- |
| 0% | 31.9% | 35.1% | 38.0% |
| 31% | 37.5% | 40.5% | 43.2% |
| 50% | 41.0% | 43.8% | 46.4% |
| 100% | 50.1% | 52.5% | 54.6% |

With no vouchers the margin is 37.5% in cycle 1 and 40.5% in cycle 2.

**Reading it:** partner funding of about 31% brings the margin back to the no-voucher level, and more beats it. The higher rate in later cycles raises the margin by raising the price, with no demand loss modelled, so it is not a like-for-like gain. The lock works inside one process; a real service needs a database lock. The 5% step, 15% cap, 3 slots, partner shares and voucher terms are assumptions.

## Memory pruning (Meko memory-graph design)
**What it does:** removes memory nodes and links that add cost or noise but little value, so the shared graph stays small and trustworthy. It is a proposal in `docs/meko-memory-graph/`, not a built Meko feature.

**What gets pruned**
- Cold nodes: never retrieved and with no strong links (archived, not deleted).
- Weak edges: links rarely used when memories are retrieved together.
- Superseded nodes: older versions replaced by a newer memory, for example calculator v1 replaced by v2.
- Duplicates: near-identical memories merged into one.

**Why it helps:** lower storage and search cost per customer, fewer tokens read by agents, and less risk of acting on stale facts.

**Care needed:** keep a record of what was pruned so it can be restored, and never prune the only record of a decision or assumption just because it is old. The saving has not been measured here.

## Queens pricing (depth-first search over price tiers)

Each buyer is a row and each price tier a column (8 tiers, 104 to 119.60). Two buyers attack if they share a price or sit on the same diagonal, so prices cannot form a straight ladder. Depth-first search with backtracking places one buyer per row; `utils/booking/queens-pricing.ts` (`solve`, `placementMargin`).

**Results (peak, per traveller):** n=8 has 92 valid placements (15,720 nodes), n=10 has 724; every placement earns the same revenue, 894.40. Margin at 0 / 31% / 50% partner funding: flat 104 = 31.9 / 37.5 / 41.0; cycles 3-3-2 = 34.7 / 40.1 / 43.5; queens = 36.6 / 41.9 / 45.1.

**Care needed:** the gain comes from finer price tiers, not from the queens rule. It assumes buyers accept up to +15%; demand loss is not modelled, so treat the figures as an upper bound. Tiers and partner shares are assumptions.

## Related
- Memory-graph design: `docs/meko-memory-graph/README.md`
- Currency pressure feedback: `utils/pricing/pressure-feedback.ts`
- Share-fall alert: `bank-shares/pressure_alert.py`
- Pricing calculator: `tools/pricing-ui/index.html`
