import { test, expect } from '../../fixtures';
import { routes } from '../../utils/routes';

/**
 * A page can "load" and still be broken: uncaught script errors, or the site's
 * own requests failing. Those are the bugs users report as "it's not working"
 * and that no assertion on visible text catches. One cheap check per key page,
 * across every browser/device project.
 */
const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];

// Known benign browser noise that says nothing about the product.
const IGNORED_ERRORS = [/ResizeObserver loop/i, /Script error\.?$/i, /Non-Error promise rejection/i];

for (const p of pages) {
  test(`${p.name} loads without script errors or failing first-party requests @smoke`, async ({ page, guidesPage, baseURL }) => {
    const origin = new URL(baseURL!).origin;
    const scriptErrors: string[] = [];
    const failedRequests: string[] = [];

    page.on('pageerror', (e) => {
      if (!IGNORED_ERRORS.some((re) => re.test(e.message))) scriptErrors.push(e.message.split('\n')[0]);
    });
    page.on('response', (res) => {
      if (res.url().startsWith(origin) && res.status() >= 500) failedRequests.push(`${res.status()} ${res.url()}`);
    });

    await page.goto(p.path);
    if (p.path === routes.guides) await guidesPage.dismissLanguagePrompt();
    await page.waitForLoadState('load');
    await page.waitForTimeout(1500); // let deferred scripts and lazy requests run

    expect(failedRequests, 'first-party requests that returned 5xx').toEqual([]);
    expect(scriptErrors, 'uncaught script errors').toEqual([]);
  });
}
