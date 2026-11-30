import { test as base, expect } from '@playwright/test';
import { GreeceTripPlannerPage } from '../pages/GreeceTripPlannerPage';
import { GreeceGuidesPage } from '../pages/GreeceGuidesPage';

type Fixtures = {
  plannerPage: GreeceTripPlannerPage;
  guidesPage: GreeceGuidesPage;
  rateLimitGuard: void;
};

/** Import `test` and `expect` from here, not from @playwright/test. */
export const test = base.extend<Fixtures>({
  /**
   * Watches every test for HTTP 429 (Too Many Requests). A rate-limited run fails in
   * confusing ways (missing elements, timeouts), so surface the real cause: annotate
   * the test and log a RATE-LIMITED line. Set FAIL_ON_RATE_LIMIT=1 to fail instead.
   */
  rateLimitGuard: [
    async ({ page }, use, testInfo) => {
      const hits: string[] = [];
      page.on('response', (res) => {
        if (res.status() === 429) hits.push(res.url());
      });
      await use();
      if (hits.length) {
        const msg = `${hits.length} x HTTP 429, first: ${hits[0]}`;
        testInfo.annotations.push({ type: 'rate-limited', description: msg });
        console.log(`RATE-LIMITED ${testInfo.title}: ${msg}`);
        if (process.env.FAIL_ON_RATE_LIMIT === '1') throw new Error(`Site rate-limited this test: ${msg}`);
      }
    },
    { auto: true },
  ],

  plannerPage: async ({ page }, use) => {
    await use(new GreeceTripPlannerPage(page));
  },
  guidesPage: async ({ page }, use) => {
    await use(new GreeceGuidesPage(page));
  },
});

export { expect };
