import { test, expect } from '@playwright/test';
import { routes } from '../../utils/routes';
import { extractCanonical, extractMeta, extractTitle } from '../../utils/api/html';

/**
 * Search visibility is how travellers find a trip planner, so a page that
 * silently loses its title, description, canonical or indexability costs real
 * traffic long before anyone notices. Cheap to run, high blast radius.
 */
const landingPages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];

for (const p of landingPages) {
  test.describe(`SEO: ${p.name}`, () => {
    test(`has a search-ready title, description and canonical @smoke`, async ({ request }) => {
      const res = await request.get(p.path);
      expect(res.status()).toBe(200);
      const html = await res.text();

      const title = extractTitle(html);
      expect.soft(title.length, `title "${title}"`).toBeGreaterThanOrEqual(10);
      expect.soft(title.length, `title too long to display "${title}"`).toBeLessThanOrEqual(90);

      const description = extractMeta(html, 'description');
      expect.soft(description.length, 'meta description length').toBeGreaterThanOrEqual(50);

      const canonical = extractCanonical(html);
      expect.soft(canonical, 'canonical link').toMatch(/^https:\/\//);
      expect.soft(new URL(canonical || 'https://x.invalid').pathname, 'canonical path').toBe(p.path);
    });

    test(`is indexable and shareable`, async ({ request }) => {
      const html = await (await request.get(p.path)).text();
      expect(extractMeta(html, 'robots'), 'robots meta must not block indexing').not.toMatch(/noindex/i);
      expect.soft(extractMeta(html, 'og:title'), 'og:title').not.toBe('');
      expect.soft(extractMeta(html, 'og:image'), 'og:image').not.toBe('');
    });
  });
}

test('robots.txt exists and does not block the whole site @smoke', async ({ request }) => {
  const res = await request.get('/robots.txt');
  expect(res.status()).toBe(200);
  const body = await res.text();
  expect(body).not.toMatch(/^\s*Disallow:\s*\/\s*$/im);
});

test('an XML sitemap is advertised and reachable', async ({ request }) => {
  const robots = await (await request.get('/robots.txt')).text();
  const sitemapUrl = robots.match(/^\s*Sitemap:\s*(\S+)/im)?.[1];
  expect(sitemapUrl, 'Sitemap: line in robots.txt').toBeTruthy();
  const res = await request.get(sitemapUrl!);
  expect(res.status()).toBe(200);
  expect(await res.text()).toMatch(/<(urlset|sitemapindex)\b/);
});
