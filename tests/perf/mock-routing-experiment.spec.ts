import { test } from '@playwright/test';
import { MockServer, StubInterceptor } from '../../mock';
import { deferrableThirdParties, measurePage, record } from '../../utils/perf';
import { routes } from '../../utils/routes';

/**
 * MOCK-ROUTING EXPERIMENT (measures, asserts nothing): does serving the non-essential third-party
 * scripts from the local mock server reduce what the browser downloads and parses, and does it
 * keep the page healthier than simply blocking them? Three variants per page, same measurement:
 *   as shipped | blocked (requests aborted) | routed to the mock server (tiny working stubs)
 * The mock layer is the same one the full-stack tests use.
 */
test.setTimeout(180_000);

const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];

test.afterAll(async () => {
  await MockServer.instance().stop();
});

const variants = (slow4g: boolean) => [
  { name: 'as shipped', opts: { slow4g } },
  { name: 'blocked', opts: { slow4g, blockWhen: (url: string) => deferrableThirdParties.test(url) } },
  {
    name: 'routed to mock server',
    opts: {
      slow4g,
      prepare: async (page: import('@playwright/test').Page) => {
        const stats = await new StubInterceptor(MockServer.instance()).install(page);
        return () => stats.summary();
      },
    },
  },
];

for (const p of pages) {
  for (const v of variants(false)) {
    test(`${p.name}, desktop, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
      test.skip(browserName !== 'chromium', 'uses Chromium');
      record(testInfo, `mock: ${p.name} desktop, ${v.name}`, await measurePage(browser, p.path, v.opts));
    });
  }
}
for (const v of variants(true)) {
  test(`Greece trip planner, Slow 4G, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'throttling uses the Chrome DevTools Protocol');
    record(testInfo, `mock: Greece trip planner Slow 4G, ${v.name}`, await measurePage(browser, routes.planner, v.opts));
  });
}
