import { test } from '@playwright/test';
import { installVitalsObservers, readNavMetrics, record } from '../../utils/perf';
import { routes } from '../../utils/routes';

/**
 * EXPERIMENT (measures, asserts nothing): is the large promo media file the
 * reason the planner misses its Slow 4G LCP budget? Same throttled phone,
 * twice: untouched, then with `media` requests blocked.
 */
test.setTimeout(180_000);

const variants = [
  { name: 'as shipped', blockMedia: false },
  { name: 'promo media blocked', blockMedia: true },
];

for (const v of variants) {
  test(`Slow 4G planner load, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'throttling uses the Chrome DevTools Protocol');
    const context = await browser.newContext({
      viewport: { width: 412, height: 915 },
      isMobile: true,
      hasTouch: true,
      locale: 'en-US',
    });
    const page = await context.newPage();
    let blocked = 0;
    if (v.blockMedia) {
      await page.route('**/*', (route) => {
        if (route.request().resourceType() === 'media') {
          blocked++;
          return route.abort('blockedbyclient');
        }
        return route.continue();
      });
    }
    const cdp = await context.newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.emulateNetworkConditions', {
      offline: false,
      latency: 150,
      downloadThroughput: (1.6 * 1024 * 1024) / 8,
      uploadThroughput: (750 * 1024) / 8,
    });
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
    await installVitalsObservers(page);

    await page.goto(routes.planner, { waitUntil: 'load', timeout: 120_000 });
    const m = await readNavMetrics(page);
    await context.close();
    record(testInfo, `experiment: Slow 4G planner, ${v.name}`, { ...m, mediaRequestsBlocked: blocked });
  });
}
