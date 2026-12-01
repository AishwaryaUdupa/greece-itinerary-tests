import { test, expect } from '@playwright/test';
import { MockServer, StubCatalog } from '../../mock';

/**
 * The mock layer is shared infrastructure, so it gets its own contract tests: one instance per
 * process, idempotent start, valid working stubs, and a catalog that never touches the site's own code.
 */
const catalog = new StubCatalog();

test.afterAll(async () => {
  await MockServer.instance().stop();
});

test('MockServer is a singleton and start() is idempotent @smoke', async () => {
  const a = MockServer.instance();
  const b = MockServer.instance();
  expect(a).toBe(b);
  const [first, second] = await Promise.all([a.start(), b.start()]);
  expect(first).toBe(second);
  expect(await a.start()).toBe(first);
  expect(a.running).toBe(true);
});

for (const id of catalog.ids()) {
  test(`stub "${id}" is served as small, valid JavaScript`, async ({ request }) => {
    const base = await MockServer.instance().start();
    const res = await request.get(`${base}/stub/${id}`);
    expect(res.status()).toBe(200);
    expect(res.headers()['content-type']).toContain('javascript');
    const body = await res.text();
    expect(body.length).toBeLessThan(2048);
    expect(() => new Function(body)).not.toThrow();
  });
}

test('unknown stubs return 404', async ({ request }) => {
  const base = await MockServer.instance().start();
  expect((await request.get(`${base}/stub/does-not-exist`)).status()).toBe(404);
});

test('catalog matches third-party hosts and never the site\'s own bundles', async () => {
  expect(catalog.match('https://js.stripe.com/v3')?.id).toBe('stripe');
  expect(catalog.match('https://cdn.lr-ingest.io/logger.min.js')?.id).toBe('logrocket');
  expect(catalog.match('https://www.googletagmanager.com/gtag/js?id=G-X')?.id).toBe('google-tag');
  expect(catalog.match('https://itin-compiled.azureedge.net/7b227f67/compiled/main.js')).toBeUndefined();
  expect(catalog.match('https://wanderlog.com/api/link')).toBeUndefined();
});
