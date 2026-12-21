# Greece Itinerary Test Framework

Playwright (TypeScript) tests that exercise the way real travellers plan a trip to
Greece on a travel-planning site. Default target: [Wanderlog](https://wanderlog.com)'s
Greece trip planner. Point `BASE_URL` at a different site and adapt the page objects to reuse it.

**New here?** See [docs/GETTING-STARTED.md](docs/GETTING-STARTED.md) for step-by-step install and usage.
See [docs/VALUE-ADDS.md](docs/VALUE-ADDS.md) for the voucher spend cap and other pricing add-ons.

## Quick start: steps to run each part

| Part | Needs | Steps |
|---|---|---|
| Playwright tests (framework, pricing, booking) | Node 20+ | `npm ci`, `npm run install:browsers`, `npm run check:boundaries`, `npm run test:critical`. Everything: `npm test`. Performance: `npm run test:perf`. |
| Bank share GO / NO GO | Python 3.10+ | `python3 bank-shares/go_nogo.py` (reads `banks.csv` and `pressure.json`). Share-fall alert: `python3 bank-shares/pressure_alert.py`. |
| Trader ERP (gateway, queue, workers, roles) | Python 3.10+, `pytest` | `cd trader-erp`, `python3 -m pytest tests -q` (73 tests, no network, no Kafka needed). |
| Trader desk and NO GO dashboard pages | any browser | Open `trader-erp/web/index.html` and `trader-erp/web/nogo.html`. Nothing is sent anywhere; the page only queues emails in memory. |
| Real Kafka (optional, not run in this project) | Docker, `pip install confluent-kafka` | `cd trader-erp/kafka_queue`, `docker compose up -d`, `./create-topics.sh`, then use `kafka_broker.py` in place of the in-memory broker. |
| Deck and demo video | none, files are in `docs/` | `docs/pricing-to-go-nogo-end-to-end.pptx` (16 slides), `docs/demo.mp4` (8:52, captions), `docs/demo-voiceover.mp4` (with a robotic text-to-speech voice). For a human voice, record `docs/narration.md` and run `scripts/add-voiceover.sh voice.m4a`. |

Everything about prices, costs, volatility, limits and fees is an assumption until real data replaces it. Not financial advice. The trader ERP places no orders.

## Real-world journeys covered

| # | Traveller goal | What is verified |
| --- | --- | --- |
| 1 | "I want to start planning" | Greece planner loads; asks for start/end dates; Log in / Sign up reachable |
| 2 | "Where should I go / what should I see?" | Top destinations and attractions shown, each with a Save button |
| 3 | "Shortlist places for my itinerary" | Saving a place updates the "N places saved" counter or prompts sign-in; Create trip is offered |
| 4 | "Pick dates and plan" | Plan trip never dead-ends (progresses, prompts sign-in, or validates dates) |
| 5 | "How did others plan Greece?" | Guides list opens a real itinerary; a 7-day itinerary is browsable |
| 6 | "I plan on my phone" | No horizontal overflow on mobile viewports |
| - | Availability (HTTP) | Greece and Crete pages return 200 HTML and mention the destination |

Projects: desktop Chrome and Firefox, mobile Chrome (Pixel 7) and Safari (iPhone 14), an HTTP-only `availability` project, `e2e` (full-stack) and `performance`.
Locale is `en-US` and timezone `Europe/Athens`.

## Three agents, one framework

Each layer is owned by its own coding agent (charters in `.claude/agents/`, summary in `AGENTS.md`):

| Agent | Layer | Run | CI job |
| --- | --- | --- | --- |
| `ui-test-agent` | browser journeys (`tests/ui`, `pages`, `fixtures`) | `npm run test:ui` | `ui-agent` |
| `api-test-agent` | HTTP/backend (`tests/api`, `utils/api`) | `npm run test:api` | `api-agent` |
| `perf-test-agent` | budgets and vitals (`tests/perf`, `utils/perf.ts`) | `npm run test:perf` | `performance` |
| shared | full-stack scenarios (`tests/e2e`) | `npm run test:e2e` | `fullstack` |

`npm run check:boundaries` enforces the split (for example, UI tests may not use the `request` fixture).
URL paths live in one place, `utils/routes.ts`.

### Full-stack scenario
`tests/e2e/guides-fullstack.spec.ts` asks the backend what the guides list contains, checks the browser
shows the same itineraries, opens one as a traveller would, then confirms the backend page and the UI page
agree (title), with no backend 5xx during the journey.

## Return-on-investment tests
Added because they guard what costs the most when it breaks, for the least upkeep:

| Test | Layer | Why it pays off |
| --- | --- | --- |
| `tests/api/seo.spec.ts` | API | Lost title/description/canonical/indexability quietly kills search traffic |
| `tests/api/security.spec.ts` | API | HTTPS redirect, HSTS, nosniff, no leaked internals; milliseconds to run |
| `tests/ui/accessibility.spec.ts` | UI | axe scan per key page; critical violations fail, serious ones are annotated |
| `tests/ui/runtime-health.spec.ts` | UI | Catches pages that "load" but throw script errors or hit 5xx on first-party calls |

### Known findings on the site under test
These are real defects the new tests surfaced. They are baselined (reported, not failing) so the suite
only goes red on regressions; each baseline entry is documented in the test that holds it.

- No `Strict-Transport-Security` or `X-Content-Type-Options` headers (`security.spec.ts`, `test.fail`).
- Critical accessibility rules: `button-name` on all pages, `image-alt` on the guides list, `label` and
  `aria-allowed-attr` on itinerary pages (`accessibility.spec.ts`).
- Uncaught "You must be logged in" for anonymous visitors on itinerary pages, and a React hydration
  mismatch (#418) in some browsers (`runtime-health.spec.ts`).
- Itinerary views are intentionally `noindex`, so they are excluded from the indexability check.

Pipeline shape: `npm run test:critical` (`@smoke`, Chrome only) gates every pull request via `pr-fast.yml`;
the full cross-browser suite runs on main and nightly.

## Mock layer
`mock/` serves tiny working stubs for non-essential third parties (payments, session replay, analytics) from a local
singleton server, so full-stack tests and experiments can run the real site without the real third parties.
Use the `mockLayer` fixture (`tests/e2e/mock-routing.spec.ts`). See `AGENTS.md` for the class responsibilities.

## Performance tests
11 tests under `tests/perf` (cold-load medians, web vitals, page weight, Slow 4G + 4x CPU throttle,
interaction feedback, server latency and compression). Budgets are in `utils/perf.ts` and overridable
via `PERF_*` environment variables. CI summary tables come from `scripts/perf-summary.js`.

## Meko as the context layer
Demo video: [`docs/demo.mp4`](docs/demo.mp4) (4:34) · submission summary: [`docs/SUBMISSION.md`](docs/SUBMISSION.md)

Coding agents (UI, API, perf) work on this repo across many sessions. Meko is where what they learn persists, so a new session starts from facts, not from re-reading 400+ history rows.

| What | Where it lives in Meko | Produced by |
| --- | --- | --- |
| Run-by-run savings table and cost-to-serve/margin model | datapack artifacts (`run-savings-table.xlsx`) | perf agent from `data/perf-history.jsonl` |
| Third-party graph (hosts, adjacency lists) | datapack artifact + memory | `scripts/graph-learn.js` |
| Findings and decisions (what is measured vs assumed) | memory entries | agents, via `memory_add` |
| Context pack (state, medians, rules) | memory | `npm run meko:context` |

Loop: search Meko before work, run tests, ingest the CI run, regenerate the pack (`npm run meko:context`), store it back. Details in `AGENTS.md`.

Measured so far (9 CI runs): routing third parties to the local mock server saves about 0.64 MB (11%) per planner view; deferring the promo video and mocking third parties moves Slow 4G LCP on the planner from about 14.3 s to about 5.9 s with the LCP image prioritised. Savings accrue to the site under test, not to Meko.

## Setup
```
npm ci
npm run install:browsers
npm run check:boundaries
npm run test:critical      # fast gate
npm run test:perf          # performance project, then summary
npm run meko:context       # regenerate the Meko context pack
```
Set `BASE_URL` to test a different site (default: Wanderlog Greece planner).

## Layout

```
playwright.config.ts            projects, reporters, trace/screenshot/video on failure
pages/                          BasePage, GreeceTripPlannerPage, GreeceGuidesPage
fixtures/index.ts               plannerPage, guidesPage fixtures (import test/expect from here)
tests/ui/greece-trip-planning.spec.ts   traveller journeys
tests/api/availability.spec.ts          page availability checks
.github/workflows/playwright.yml        CI (push, PR, manual, daily)
```

## Run

```bash
npm install
npx playwright install --with-deps
cp .env.example .env
npm test                 # everything
npm run test:smoke       # @smoke only
npx playwright test --project=mobile-chrome
npm run report           # open HTML report
```

## Caveats

- Tests run against a live third-party site. Locators are role/text based, but the
  site can change or rate-limit CI traffic; the daily scheduled run exists to catch drift.
- Journey 3 and 4 accept either outcome (action succeeds or a sign-in prompt appears)
  because anonymous behaviour may differ from site to site.
