import type { Page } from '@playwright/test';
import { MockServer } from './MockServer';
import { StubCatalog } from './StubCatalog';
import { StubStats } from './StubStats';

/**
 * Owns ONE thing: wiring a browser page to the mock server. Any request the catalog
 * recognises is answered from the mock server (a real local HTTP hop) instead of the
 * third party. Scripts get the stub; other requests to those hosts (beacons, pixels)
 * get an empty 204, because no one is listening.
 */
export class StubInterceptor {
  constructor(
    private readonly server: MockServer,
    private readonly catalog: StubCatalog = new StubCatalog(),
    private readonly stats: StubStats = new StubStats(),
  ) {}

  async install(page: Page): Promise<StubStats> {
    const base = await this.server.start();
    await page.route(
      (url) => this.catalog.match(url.href) !== undefined,
      async (route) => {
        const request = route.request();
        const rule = this.catalog.match(request.url())!;
        if (request.resourceType() !== 'script') {
          await route.fulfill({ status: 204, headers: { 'access-control-allow-origin': '*' } });
          return;
        }
        const body = await (await fetch(`${base}/stub/${rule.id}`)).text();
        this.stats.record(rule.id, Buffer.byteLength(body));
        await route.fulfill({ status: 200, contentType: 'application/javascript; charset=utf-8', headers: { 'access-control-allow-origin': '*' }, body });
      },
    );
    return this.stats;
  }
}
