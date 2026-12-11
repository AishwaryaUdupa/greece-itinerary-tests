# Getting started: install and use the project

A step-by-step guide to running the Playwright test framework, the pricing model tests and the bank-shares GO / NO GO agent.

## 1. What you need
- Node.js 22 (the version CI uses; check with `node -v`) and npm
- Git
- Python 3.9+ (only for the `bank-shares/` agent; it uses the standard library only)
- Internet access (UI, API and performance tests call the live site)

## 2. Get the code
```bash
git clone https://github.com/AishwaryaUdupa/greece-itinerary-tests.git
cd greece-itinerary-tests
```

## 3. Install
```bash
npm install
npm run install:browsers    # Playwright browsers; on Linux this also installs system libraries
```
If the browser install fails behind a corporate proxy or an application-control policy, run the API-only tests (step 5) which need no browser.

## 4. Configure (optional)
Copy nothing by default: the target is Wanderlog's Greece planner. To test another site, create a `.env` file:
```
BASE_URL=https://your-travel-site.example
```
Page objects in `pages/` and paths in `utils/routes.ts` may need adapting for a different site.

## 5. Run the tests
| Goal | Command |
| --- | --- |
| Everything | `npm test` |
| Quick smoke check | `npm run test:smoke` |
| HTTP/API checks only (no browser) | `npm run test:api` |
| Browser journeys (Chrome, Firefox, mobile) | `npm run test:ui` |
| Full-stack and pricing scenarios | `npm run test:e2e` |
| Performance budgets | `npm run test:perf` |
| Accessibility scans | `npm run test:a11y` |
| Watch a run in a browser window | `npm run test:headed` |
| Interactive UI mode | `npm run test:ui-mode` |

Run one file: `npx playwright test tests/e2e/itinerary-pricing.spec.ts`.

## 6. Read the results
```bash
npm run report              # opens the HTML report (playwright-report/)
```
JUnit and JSON results are written to `test-results/`. Failed tests keep a screenshot, video and trace.

## 7. Check the code
```bash
npm run lint:types          # TypeScript check
npm run check:boundaries    # UI, API and performance layers stay separate
```

## 8. Use the pricing model
- `utils/pricing/model.ts`: cost-plus price model (margins per category, season factors, margin floor)
- `data/itinerary-costs.json`: assumed costs (placeholders; replace with your real costs)
- `tests/e2e/itinerary-pricing.spec.ts`: compares the itinerary price before and after the model

Edit the costs file, then run `npx playwright test tests/e2e/itinerary-pricing.spec.ts`.

## 9. Use the bank-shares GO / NO GO agent
No installation needed beyond Python.
```bash
cd bank-shares
python3 fx_pressure_graph.py    # optional: refreshes pressure.json (calm / watch / stress)
python3 go_nogo.py              # prints GO or NO GO per bank
```
- `banks.csv` holds the bank inputs. Share prices in it are assumption-driven estimates, not market quotes: enter a real quote before relying on any result.
- A `stress` currency label forces NO GO; a missing label gives a warning.
- A person must make the final trading decision. This is not financial advice.

## 10. Continuous integration
Pushes to `main` run the GitHub Actions workflow (UI, API, performance and full-stack jobs). Check the Actions tab for results.

## Troubleshooting
| Problem | Fix |
| --- | --- |
| `browserType.launch: Executable doesn't exist` | Run `npm run install:browsers` again |
| Tests are blocked or rate-limited by the site | Lower workers: `PW_WORKERS=1 npm test` |
| `npm install` fails | Delete `node_modules`, then run it again |
| Python script says file not found | Run it from inside `bank-shares/` |
