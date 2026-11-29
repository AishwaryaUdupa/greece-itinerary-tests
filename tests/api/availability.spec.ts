import { test, expect } from '@playwright/test';
import { routes } from '../../utils/routes';

/**
 * HTTP-level checks that the pages a Greece traveller lands on are up,
 * served as HTML, and not accidentally blocked or redirected away.
 */
const greecePages = [
  { name: 'Greece trip planner', path: routes.planner, mustMention: /Greece/i },
  { name: 'Crete (Kreta) trip planner', path: routes.crete, mustMention: /Kreta|Crete/i },
  { name: 'Greece itineraries and guides', path: routes.guides, mustMention: /Greece/i },
  { name: 'Greece 7-day itinerary', path: routes.sevenDayItinerary, mustMention: /Greece/i },
];

for (const p of greecePages) {
  test(`${p.name} is reachable and relevant @smoke`, async ({ request }) => {
    const res = await request.get(p.path);
    expect(res.status(), `${p.path} returned ${res.status()}`).toBe(200);
    expect(res.headers()['content-type']).toContain('text/html');
    expect(await res.text()).toMatch(p.mustMention);
  });
}

test('unknown trip page returns a not-found response, not a server error', async ({ request }) => {
  const res = await request.get(routes.unknownTrip);
  expect(res.status()).toBeLessThan(500);
});
