import { test, expect } from '../../fixtures';
import { routes } from '../../utils/routes';
import { extractItineraryPaths, extractTitle, normalise } from '../../utils/api/html';

/**
 * FULL-STACK SCENARIO: backend and frontend verified together in one test.
 *
 * A traveller opens the Greece guides and picks an itinerary. The backend is
 * asked directly what it serves, the browser is asked what it shows, and the
 * test asserts the two agree at each step, and that no backend call fails
 * while the UI runs.
 */
test('guides the backend serves are the guides the UI shows, and the opened itinerary matches @e2e @smoke', async ({
  request,
  page,
  guidesPage,
  baseURL,
}) => {
  const origin = new URL(baseURL!).origin;
  const serverErrors: string[] = [];
  page.on('response', (res) => {
    if (res.url().startsWith(origin) && res.status() >= 500) serverErrors.push(`${res.status()} ${res.url()}`);
  });

  // BACKEND: what does the server say the guides list contains?
  const backendPaths = await test.step('backend: guides list HTML', async () => {
    const res = await request.get(routes.guides);
    expect(res.status()).toBe(200);
    const paths = extractItineraryPaths(await res.text());
    expect(paths.length, 'itinerary links served by backend').toBeGreaterThan(0);
    return paths;
  });

  // FRONTEND: what does the traveller actually see?
  const target = await test.step('frontend: guides list renders the same itineraries', async () => {
    await guidesPage.goto();
    await expect(guidesPage.itineraryLinks.first()).toBeVisible();
    const uiPaths = await guidesPage.itineraryLinks.evaluateAll((links) =>
      links.map((a) => new URL((a as HTMLAnchorElement).href).pathname),
    );
    const shared = uiPaths.filter((p) => backendPaths.includes(p));
    expect(shared.length, 'itineraries present in both backend HTML and UI').toBeGreaterThan(0);
    return shared[0];
  });

  // FRONTEND ACTION: open it, as a traveller would
  await test.step('frontend: open the itinerary', async () => {
    await page.locator(`a[href*="${target}"]`).filter({ hasText: /\S/ }).first().click();
    await expect(page).toHaveURL(new RegExp(target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  });

  // BACKEND vs FRONTEND: the page the UI landed on is the one the backend serves
  await test.step('backend and frontend agree on the opened itinerary', async () => {
    const res = await request.get(target);
    expect(res.status()).toBeLessThan(400);
    const backendTitle = normalise(extractTitle(await res.text()));
    expect(backendTitle.length).toBeGreaterThan(0);
    // The app updates the title after hydration, so poll instead of reading it once.
    await expect.poll(async () => normalise(await page.title()), { timeout: 15_000 }).toBe(backendTitle);
  });

  expect(serverErrors, `backend 5xx during UI journey: ${serverErrors.join(', ')}`).toEqual([]);
});
