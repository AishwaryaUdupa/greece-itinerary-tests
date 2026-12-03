import { test } from '@playwright/test';
import { record } from '../../utils/perf';
import { measurePhases } from '../../utils/phases';
import { routes } from '../../utils/routes';

/**
 * THIRD-PARTY DEPENDENCY MAP (measures, asserts nothing).
 * For each page, which script or document asked for each third-party host, how many requests and how many KB.
 * A chain such as "googletagmanager.com > some-tracker.com" shows one third party loading another.
 */
test.setTimeout(180_000);

const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];

for (const p of pages) {
  test(`third-party map: ${p.name} @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'uses the Chrome DevTools Protocol');
    const m = await measurePhases(browser, p.path, { slow4g: false });
    console.log(`DEPGRAPH ${JSON.stringify({ page: p.name, edges: JSON.parse(String(m.thirdPartyEdges)) })}`);
    record(testInfo, `third-party map: ${p.name}`, { requests: m.requests, transferMB: m.transferMB });
  });
}
