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

**Limit:** a cap reduces the margin lost to vouchers. It does not raise the margin above the no-voucher level unless a partner brand funds the voucher or its face value is far above its cost.

## Memory pruning (Meko memory-graph design)
**What it does:** removes memory nodes and links that add cost or noise but little value, so the shared graph stays small and trustworthy. It is a proposal in `docs/meko-memory-graph/`, not a built Meko feature.

**What gets pruned**
- Cold nodes: never retrieved and with no strong links (archived, not deleted).
- Weak edges: links rarely used when memories are retrieved together.
- Superseded nodes: older versions replaced by a newer memory, for example calculator v1 replaced by v2.
- Duplicates: near-identical memories merged into one.

**Why it helps:** lower storage and search cost per customer, fewer tokens read by agents, and less risk of acting on stale facts.

**Care needed:** keep a record of what was pruned so it can be restored, and never prune the only record of a decision or assumption just because it is old. The saving has not been measured here.

## Related
- Memory-graph design: `docs/meko-memory-graph/README.md`
- Currency pressure feedback: `utils/pricing/pressure-feedback.ts`
- Share-fall alert: `bank-shares/pressure_alert.py`
- Pricing calculator: `tools/pricing-ui/index.html`
