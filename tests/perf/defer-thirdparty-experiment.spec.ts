import { test } from '@playwright/test';
import { deferrableThirdParties, installVitalsObservers, readNavMetrics, record, trackWeight } from '../../utils/perf';
import { routes } from '../../utils/routes';

/**
 * WHAT-IF EXPERIMENT (measures, asserts nothing): how much would travellers save if the site
 * did not load payments, session-replay and analytics scripts up front?
 *
 * We cannot change the site's code, so the experiment stops those requests in the browser
 * and measures the same page again. That is the upper bound for "lazy-load them", and the
 * script-error and heading checks show whether the page still works without them.
 */
test.setTimeout(180_000);

const IGNORED = [/ResizeObserver loop/i, /Script error\.?$/i, /Non-Error promise rejection/i, /bugsnag|access control checks/i];

const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];
const variants = [
  { name: 'as shipped', defer: false },
  { name: 'third parties deferred', defer: true },
];

async function run(browser: import('@playwright/test').Browser, path: string, opts: { defer: boolean; slow4g: boolean; blockMedia?: boolean }) {
  const context = await browser.newContext(
    opts.slow4g
      ? { viewport: { width: 412, height: 915 }, isMobile: true, hasTouch: true, locale: 'en-US' }
      : { viewport: { width: 1280, height: 720 }, locale: 'en-US' },
  );
  const page = await context.newPage();
  let blocked = 0;
  await page.route('**/*', (route) => {
    const req = route.request();
    if ((opts.defer && deferrableThirdParties.test(req.url())) || (opts.blockMedia && req.resourceType() === 'media')) {
      blocked++;
      return route.abort('blockedbyclient');
    }
    return route.continue();
  });
  if (opts.slow4g) {
    const cdp = await context.newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: (1.6 * 1024 * 1024) / 8, uploadThroughput: (750 * 1024) / 8 });
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  }
  const scriptErrors: string[] = [];
  page.on('pageerror', (e) => {
    if (!IGNORED.some((re) => re.test(e.message))) scriptErrors.push(e.message.split('\n')[0]);
  });
  await installVitalsObservers(page);
  const weight = trackWeight(page);
  await page.goto(path, { waitUntil: 'load', timeout: 120_000 });
  const nav = await readNavMetrics(page);
  const w = await weight.finish();
  const headingVisible = await page.getByRole('heading').first().isVisible().catch(() => false);
  await context.close();
  return { ...w, lcpMs: nav.lcpMs, loadMs: nav.loadMs, requestsBlocked: blocked, scriptErrors: scriptErrors.length, headingVisible: headingVisible ? 'yes' : 'NO' };
}

for (const p of pages) {
  for (const v of variants) {
    test(`${p.name}, desktop, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
      test.skip(browserName !== 'chromium', 'uses Chromium');
      const r = await run(browser, p.path, { defer: v.defer, slow4g: false });
      record(testInfo, `whatif: ${p.name} desktop, ${v.name}`, r);
    });
  }
}

const slowVariants = [
  { name: 'as shipped', defer: false, blockMedia: false },
  { name: 'third parties deferred', defer: true, blockMedia: false },
  { name: 'deferred + promo video lazy', defer: true, blockMedia: true },
];
for (const v of slowVariants) {
  test(`Greece trip planner, Slow 4G, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'throttling uses the Chrome DevTools Protocol');
    const r = await run(browser, routes.planner, { defer: v.defer, slow4g: true, blockMedia: v.blockMedia });
    record(testInfo, `whatif: Greece trip planner Slow 4G, ${v.name}`, r);
  });
}
