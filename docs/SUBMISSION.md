# ContextCon: Remember Everything, submission

**Project:** Greece itinerary tests: a test framework whose agents remember what they learn
**Repo:** https://github.com/AishwaryaUdupa/greece-itinerary-tests (public)
**Demo video (4:34):** `docs/demo.mp4` in this repo (slide walkthrough with captions; script in `docs/narration.md`)

## What it is
A Playwright + TypeScript framework with three coding agents (UI, API, performance) that tests real traveller journeys on a trip-planning site and, on every CI run, measures page weight, timing and third-party cost.

## How it uses Meko
Meko is the context layer for the agents. It holds the run-by-run savings table, the third-party graph, the cost-to-serve and Meko-revenue models (artifacts), the findings and decisions (memory), and a 1 KB context pack. Loop: search Meko, run tests, ingest the CI run, `npm run meko:context`, store the pack back. See `AGENTS.md` and the README section "Meko as the context layer".

## Measured results (9 CI runs, 428 history rows)
- Routing third parties to a local mock server: about 0.64 MB (11%) and 1 s saved per planner view.
- Slow 4G LCP on the planner: about 14.3 s as shipped, about 5.9 s with the LCP image first, promo video lazy and third parties mocked.
- Third-party graph: 18 hosts, 17 edges; new nodes or edges are learned, never failures.

## Honest limits
- The framework itself does not call a Meko API; agents use Meko through its tools. 
- Dollar figures (video egress, LogRocket sampling, CI cost, margin) are labelled assumptions until real invoices replace them.
- Meko's own revenue from this project is the plan fee only (Free $0; Standard $25 at 11 to 50 datapacks).
