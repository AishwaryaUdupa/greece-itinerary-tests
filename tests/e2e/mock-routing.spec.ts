import { test, expect } from '../../fixtures';

/**
 * FULL-STACK WITH THE MOCK LAYER: the browser runs the real site, but payments, session-replay and
 * analytics are served by our mock server. Proves the layer is reusable in journeys, not just in
 * measurements, and that the app keeps working without the real third parties.
 */
const IGNORED = [/ResizeObserver loop/i, /Script error\.?$/i, /Non-Error promise rejection/i, /bugsnag|access control checks/i];

test('planner works end to end with third parties served by the mock server @e2e', async ({ page, plannerPage, mockLayer }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => {
    if (!IGNORED.some((re) => re.test(e.message))) errors.push(e.message.split('\n')[0]);
  });

  await plannerPage.goto();
  await plannerPage.expectLoaded();
  await page.waitForLoadState('load');
  await page.waitForTimeout(1500);

  console.log(`E2E-NOTE mock-stubs: ${JSON.stringify(mockLayer.summary())} kinds=${mockLayer.ids.join(',')}`);
  expect(mockLayer.totalRequests, 'stubbed script requests served by the mock server').toBeGreaterThanOrEqual(2);
  expect(mockLayer.totalBytes, 'bytes of stub code served').toBeLessThan(10 * 1024);
  expect(errors, 'script errors with stubs in place of the real third parties').toEqual([]);
});

test('a traveller can still open a guide with third parties mocked @e2e', async ({ page, guidesPage, mockLayer }) => {
  await guidesPage.goto();
  await guidesPage.expectLoaded();
  await guidesPage.openFirstItinerary();
  await expect(page).toHaveURL(/\/view\//);
  await expect(page.getByRole('heading').first()).toBeVisible();
  console.log(`E2E-NOTE mock-stubs-guides: ${JSON.stringify(mockLayer.summary())}`);
  expect(mockLayer.totalRequests).toBeGreaterThanOrEqual(1);
});
