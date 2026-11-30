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

// Browser/third-party noise that says nothing about the product.
const IGNORED_ERRORS = [/ResizeObserver loop/i, /Script error\.?$/i, /Non-Error promise rejection/i, /bugsnag|access control checks/i];

// KNOWN product defects, reported as annotations so they stay visible. Any other
// error fails the test. Remove an entry when the site fixes it.
const KNOWN_ERRORS = [
  { re: /You must be logged in/i, why: 'anonymous visitors trigger an unhandled auth rejection' },
  { re: /Minified React error #418/i, why: 'React hydration mismatch (server HTML differs from client render)' },
];

for (const p of pages) {
  test(`${p.name} loads without new script errors or failing first-party requests @smoke`, async ({ page, guidesPage, baseURL }, testInfo) => {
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
    const known = scriptErrors.filter((e) => KNOWN_ERRORS.some((k) => k.re.test(e)));
    for (const e of known) {
      const why = KNOWN_ERRORS.find((k) => k.re.test(e))!.why;
      testInfo.annotations.push({ type: 'known-script-error', description: `${e.slice(0, 80)} (${why})` });
    }
    expect(scriptErrors.filter((e) => !known.includes(e)), 'NEW uncaught script errors').toEqual([]);
  });
}
