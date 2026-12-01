import { test } from '@playwright/test';
import { deferrableThirdParties, measurePage, record } from '../../utils/perf';
import { routes } from '../../utils/routes';

/**
 * WHAT-IF EXPERIMENT (measures, asserts nothing): how much would travellers save if the site
 * did not load payments, session-replay and analytics scripts up front? Blocks those requests
 * and measures the same page again (see mock-routing-experiment for the stubbed variant).
 */
test.setTimeout(180_000);

const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];
const variants = [
  { name: 'as shipped', blockWhen: undefined },
  { name: 'third parties deferred', blockWhen: (url: string) => deferrableThirdParties.test(url) },
];

for (const p of pages) {
  for (const v of variants) {
    test(`${p.name}, desktop, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
      test.skip(browserName !== 'chromium', 'uses Chromium');
      record(testInfo, `whatif: ${p.name} desktop, ${v.name}`, await measurePage(browser, p.path, { slow4g: false, blockWhen: v.blockWhen }));
    });
  }
}

const slowVariants = [
  { name: 'as shipped', blockWhen: undefined },
  { name: 'third parties deferred', blockWhen: (url: string) => deferrableThirdParties.test(url) },
  { name: 'deferred + promo video lazy', blockWhen: (url: string, type: string) => deferrableThirdParties.test(url) || type === 'media' },
];
for (const v of slowVariants) {
  test(`Greece trip planner, Slow 4G, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'throttling uses the Chrome DevTools Protocol');
    record(testInfo, `whatif: Greece trip planner Slow 4G, ${v.name}`, await measurePage(browser, routes.planner, { slow4g: true, blockWhen: v.blockWhen }));
  });
}
