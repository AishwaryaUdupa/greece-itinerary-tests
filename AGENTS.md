# Agents and ownership

Three coding agents each own one layer of this framework. A fourth category, full-stack
scenarios, is shared. Charters live in `.claude/agents/`.

| Agent | Owns | Tests | CI job | Run locally |
| --- | --- | --- | --- | --- |
| `ui-test-agent` | `pages/`, `fixtures/` | `tests/ui/` | `ui-agent` | `npm run test:ui` |
| `api-test-agent` | `utils/api/` | `tests/api/` | `api-agent` | `npm run test:api` |
| `perf-test-agent` | `utils/perf.ts`, `utils/phases.ts`, `utils/history.ts`, `utils/thirdPartyGraph.ts`, `scripts/perf-summary.js`, `scripts/perf-history.js`, `scripts/graph-learn.js`, `data/` | `tests/perf/` | `performance` | `npm run test:perf` |
| shared (UI + API) | `utils/routes.ts` | `tests/e2e/` | `fullstack` | `npm run test:e2e` |
| `api-test-agent` (shared mock layer) | `mock/` | `tests/api/mock-layer.spec.ts` | `api-agent` | `npm run test:api` |

## Contract between agents
- **Routes**: every URL path lives in `utils/routes.ts`. Change it there, once.
- **API helpers** in `utils/api/` are the API agent's; e2e tests may import them, so changing a signature needs the API agent.
- **Page objects** in `pages/` are the UI agent's; e2e tests may use them through fixtures.
- **Full-stack tests** (`tests/e2e/`) assert the backend and the frontend together in one test. Both the UI and the API agent must agree to a change there.

## Mock layer (`mock/`)
A reusable local mock server that e2e tests and performance experiments plug into. One responsibility per class:

| Class | Single responsibility |
| --- | --- |
| `StubCatalog` | which third-party hosts can be stubbed, and with what script (pure data and lookup) |
| `MockServer` | a local HTTP server serving those stubs. **Singleton**: one per worker process |
| `StubInterceptor` | wiring a browser page so recognised requests are answered by the mock server |
| `StubStats` | counting what was served |

Tests opt in with the `mockLayer` fixture; the server itself is a worker-scoped fixture so its lifetime matches the singleton.
Only third-party, non-essential scripts may be stubbed, never the site's own bundles. The layer must not depend on tests, pages or fixtures.

## Performance history (`data/perf-history.jsonl`)
One row per scenario per CI run, appended with `node scripts/perf-history.js ingest <runId>` after a run. The Slow 4G LCP gate uses the median and spread of the last 10 rows (`utils/history.ts`), capped by the fixed budget; with fewer than 5 rows it falls back to the fixed budget. Each row carries the site build id (`SITE_BUILD`). The long load-phase tests are tagged `@phases` and are skipped on pushes when the site build has not changed.

## Enforced boundaries
`npm run check:boundaries` fails CI when, for example, a UI test uses the `request` fixture, an API test
imports a page object, or a perf test drives clicks. It runs before any tests in every CI job.

## Handing work between agents
- Found a backend bug through the UI? Reproduce it in `tests/api/` (API agent), keep the journey in `tests/ui/`.
- Perf budget breached? The perf agent reports it with the measured numbers; it does not edit UI or API tests.
- New behaviour that needs both sides to agree? Add a step to a `tests/e2e/` scenario.

## Third-party graph (`data/third-party-graph.json`)
Host -> adjacency list of hosts it requests (`$document` = page HTML, `$site-script` = script on the site's own domain). `utils/thirdPartyGraph.ts` loads it, walks it (`closure`) and merges new observations (`learn`). A new host or edge is learned and logged as `GRAPHLEARN`, never a failure. `node --experimental-strip-types scripts/graph-learn.js <runId>` merges a CI run's `DEPGRAPH` lines into the file.

## Meko context loop (`scripts/meko-context.js`)
Meko is the project's context layer. Before starting, an agent searches Meko for the latest context pack and the findings stored with it; after a CI run it regenerates the pack and stores it back.
1. After `node scripts/perf-history.js ingest <runId>` and `scripts/graph-learn.js <runId>`, run `npm run meko:context` (writes `data/meko-context-pack.md`, about 1 KB).
2. Store the pack with Meko `memory_add` (and `memory_update` when the same fact changes), in the project's datapack.
3. Next session: `context_search` / `memory_search` for "greece itinerary tests context pack" before reading history files.
Keep findings honest: savings accrue to the site under test, not to Meko.
