# Agents and ownership

Three coding agents each own one layer of this framework. A fourth category, full-stack
scenarios, is shared. Charters live in `.claude/agents/`.

| Agent | Owns | Tests | CI job | Run locally |
| --- | --- | --- | --- | --- |
| `ui-test-agent` | `pages/`, `fixtures/` | `tests/ui/` | `ui-agent` | `npm run test:ui` |
| `api-test-agent` | `utils/api/` | `tests/api/` | `api-agent` | `npm run test:api` |
| `perf-test-agent` | `utils/perf.ts`, `utils/phases.ts`, `scripts/perf-summary.js` | `tests/perf/` | `performance` | `npm run test:perf` |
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

## Enforced boundaries
`npm run check:boundaries` fails CI when, for example, a UI test uses the `request` fixture, an API test
imports a page object, or a perf test drives clicks. It runs before any tests in every CI job.

## Handing work between agents
- Found a backend bug through the UI? Reproduce it in `tests/api/` (API agent), keep the journey in `tests/ui/`.
- Perf budget breached? The perf agent reports it with the measured numbers; it does not edit UI or API tests.
- New behaviour that needs both sides to agree? Add a step to a `tests/e2e/` scenario.
