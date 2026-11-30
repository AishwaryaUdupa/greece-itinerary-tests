import type { Route } from '@playwright/test';
import { test, expect } from '../../fixtures';

/**
 * NETWORK-INTERCEPT SCENARIOS (full stack)
 *
 * The browser is the frontend; page.route() lets the test play the backend and
 * the third parties. That lets us ask questions no happy-path test can:
 * what does a traveller see when the API is down, slow or returning errors,
 * when analytics scripts are blocked, or when images never arrive?
 * We also observe real traffic to check the backend contract the UI relies on.
 */

/** Record a measurement as a report annotation and a CI log line, so passing runs prove the intercepts fired. */
const note = (type: string, description: string) => {
  test.info().annotations.push({ type, description });
  console.log(`E2E-NOTE ${type}: ${description}`);
};

const firstPartyApi = (origin: string) => (url: URL) => url.origin === origin && url.pathname.startsWith('/api/');

// Telemetry/analytics a traveller's ad-blocker or flaky network commonly drops.
const THIRD_PARTY_TELEMETRY = /bugsnag|google-analytics|googletagmanager|doubleclick|facebook\.net|segment\.|mixpanel|hotjar|sentry|amplitude|clarity\.ms/i;

const outages: { name: string; respond: (route: Route) => Promise<void> }[] = [
  { name: 'is unreachable (connection aborted)', respond: (route) => route.abort('failed') },
  {
    name: 'returns HTTP 500',
    respond: (route) => route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"injected failure"}' }),
  },
];

test.describe('Backend failure injection', () => {
  for (const outage of outages) {
    test(`planner stays readable when the backend API ${outage.name} @e2e`, async ({ page, plannerPage, baseURL }) => {
      const origin = new URL(baseURL!).origin;
      let intercepted = 0;
      await page.route(firstPartyApi(origin), (route) => {
        intercepted++;
        return outage.respond(route);
      });

      await plannerPage.goto();
      await plannerPage.expectLoaded();
      const visibleText = (await page.locator('body').innerText()).trim();
      expect(visibleText.length, 'page is not a blank/error screen').toBeGreaterThan(200);
      note('api-calls-intercepted', String(intercepted));
    });
  }

  test('planner still loads when every API response is 3 seconds late @e2e', async ({ page, plannerPage, baseURL }) => {
    const origin = new URL(baseURL!).origin;
    await page.route(firstPartyApi(origin), async (route) => {
      try {
        const response = await route.fetch();
        await new Promise((r) => setTimeout(r, 3000));
        await route.fulfill({ response });
      } catch {
        /* the page or test finished while this response was still being delayed */
      }
    });

    const started = Date.now();
    await plannerPage.goto();
    await plannerPage.expectLoaded();
    note('ready-with-slow-api-ms', String(Date.now() - started));
    // Let any still-delayed responses finish quietly instead of erroring after the test ends.
    await page.unrouteAll({ behavior: 'ignoreErrors' });
  });
});

test.describe('Third-party and asset degradation', () => {
  test('a traveller with telemetry/ad-blocking can still pick a guide @e2e', async ({ page, guidesPage }) => {
    let blocked = 0;
    await page.route((url) => THIRD_PARTY_TELEMETRY.test(url.href), (route) => {
      blocked++;
      return route.abort('blockedbyclient');
    });

    await guidesPage.goto();
    await guidesPage.expectLoaded();
    await guidesPage.openFirstItinerary();
    await expect(page).toHaveURL(/\/view\//);
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
    note('third-party-requests-blocked', String(blocked));
  });

  test('planner is usable with no images (data-saver / slow network) and does not overflow @e2e', async ({ page, plannerPage }) => {
    let skipped = 0;
    await page.route('**/*', (route) => {
      if (route.request().resourceType() === 'image') {
        skipped++;
        return route.abort('blockedbyclient');
      }
      return route.continue();
    });

    await plannerPage.goto();
    await plannerPage.expectLoaded();
    const overflows = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
    expect(overflows, 'horizontal overflow without images').toBe(false);
    note('images-blocked', String(skipped));
  });
});

test.describe('Observed backend contract', () => {
  test('first-party API calls the planner makes never 5xx and return parseable JSON @e2e', async ({ page, plannerPage, baseURL }) => {
    const origin = new URL(baseURL!).origin;
    const calls: { url: string; status: number; json: boolean }[] = [];
    const pending: Promise<void>[] = [];

    page.on('response', (res) => {
      const url = new URL(res.url());
      if (url.origin !== origin || !url.pathname.startsWith('/api/')) return;
      pending.push(
        (async () => {
          let json = true;
          if ((res.headers()['content-type'] ?? '').includes('json')) {
            try {
              await res.json();
            } catch {
              json = false;
            }
          }
          calls.push({ url: `${res.request().method()} ${url.pathname}`, status: res.status(), json });
        })(),
      );
    });

    await plannerPage.goto();
    await plannerPage.expectLoaded();
    await page.waitForLoadState('load');
    await page.waitForTimeout(2000);
    await Promise.all(pending);

    note('api-calls-observed', `${calls.length}: ${calls.map((c) => `${c.status} ${c.url}`).slice(0, 8).join(' | ')}`);
    expect(calls.filter((c) => c.status >= 500).map((c) => `${c.status} ${c.url}`), 'API 5xx responses').toEqual([]);
    expect(calls.filter((c) => !c.json).map((c) => c.url), 'API responses claiming JSON that do not parse').toEqual([]);
  });
});
