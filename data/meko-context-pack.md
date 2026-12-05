# Greece itinerary tests: context pack
Generated from data/perf-history.jsonl and data/third-party-graph.json (2026-12-05).

## State
- 9 CI runs stored (428 rows); latest run 47016371719 at 2026-12-03T02:01:36Z.
- Third-party graph: 18 hosts, 17 edges. New hosts or edges are learned (GRAPHLEARN), never failures.

## Medians across stored runs (Greece trip planner)
- Slow 4G LCP, as shipped: 14316 ms
- Desktop page weight, as shipped: 5.74 MB; with third parties routed to the mock server: 5.1 MB (saves 0.64 MB).
- Slow 4G LCP, LCP image first + video lazy + third parties mocked: 5908 ms

## Rules agents must keep
- Layers: UI, API, perf and e2e agents stay in their own folders (npm run check:boundaries).
- Only third-party, non-essential scripts may be stubbed; never the site's own bundles.
- Savings accrue to the site under test (its CDN, LogRocket and CI bills), not to Meko; do not claim otherwise.

