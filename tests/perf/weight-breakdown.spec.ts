import { test } from '@playwright/test';
import { record } from '../../utils/perf';
import { routes } from '../../utils/routes';

/**
 * Where does the page weight come from? The weight budget counts decoded bytes,
 * but travellers pay for transferred (compressed) bytes, and much of the load may
 * be third-party or images. This test measures; it asserts nothing, so it can
 * guide budget decisions without adding failures. Output: one summary row per
 * scenario in perf-metrics.jsonl, plus a detailed `BREAKDOWN {json}` log line.
 */
const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];
const viewports = [
  { name: 'desktop', opts: { viewport: { width: 1280, height: 720 } } },
  { name: 'mobile', opts: { viewport: { width: 412, height: 915 }, isMobile: true, hasTouch: true } },
];

type Row = { url: string; type: string; status: number; encoding: string; transfer: number; decoded: number; party: 'first' | 'third' };
const mb = (b: number) => Math.round((b / 1024 / 1024) * 100) / 100;
const kb = (b: number) => Math.round(b / 1024);

test.setTimeout(120_000);

for (const vp of viewports) {
  for (const p of pages) {
    test(`${p.name} (${vp.name}) weight breakdown @perf`, async ({ browser }, testInfo) => {
      const origin = new URL(testInfo.project.use.baseURL!).origin;
      const context = await browser.newContext({ ...vp.opts, locale: 'en-US' });
      const page = await context.newPage();
      const rows: Row[] = [];
      const pending: Promise<void>[] = [];

      page.on('response', (res) => {
        pending.push(
          (async () => {
            try {
              const req = res.request();
              const body = await res.body().catch(() => Buffer.alloc(0));
              await res.finished();
              const s = await req.sizes();
              rows.push({
                url: res.url(),
                type: req.resourceType(),
                status: res.status(),
                encoding: res.headers()['content-encoding'] ?? 'none',
                transfer: s.responseBodySize + s.responseHeadersSize,
                decoded: body.length,
                party: new URL(res.url()).origin === origin ? 'first' : 'third',
              });
            } catch {
              /* aborted/redirected responses carry no body */
            }
          })(),
        );
      });

      await page.goto(p.path, { waitUntil: 'load' });
      await page.waitForTimeout(2500);
      await Promise.all(pending);
      await context.close();

      const sum = (f: (r: Row) => boolean, k: 'transfer' | 'decoded') => rows.filter(f).reduce((a, r) => a + r[k], 0);
      const all = () => true;
      const byType: Record<string, { n: number; transferMB: number; decodedMB: number }> = {};
      for (const r of rows) {
        const t = (byType[r.type] ??= { n: 0, transferMB: 0, decodedMB: 0 });
        t.n++;
        t.transferMB += r.transfer / 1048576;
        t.decodedMB += r.decoded / 1048576;
      }
      for (const t of Object.values(byType)) {
        t.transferMB = Math.round(t.transferMB * 100) / 100;
        t.decodedMB = Math.round(t.decodedMB * 100) / 100;
      }
      const thirdHosts: Record<string, number> = {};
      for (const r of rows.filter((x) => x.party === 'third')) {
        const h = new URL(r.url).hostname;
        thirdHosts[h] = (thirdHosts[h] ?? 0) + r.transfer;
      }
      const textual = (r: Row) => ['document', 'script', 'stylesheet', 'fetch', 'xhr'].includes(r.type);
      const detail = {
        scenario: `${p.name} (${vp.name})`,
        byType,
        top10: [...rows]
          .sort((a, b) => b.transfer - a.transfer)
          .slice(0, 10)
          .map((r) => ({ kb: kb(r.transfer), decodedKb: kb(r.decoded), type: r.type, enc: r.encoding, party: r.party, url: r.url.slice(0, 110) })),
        thirdPartyTopHostsKb: Object.entries(thirdHosts)
          .sort((a, b) => b[1] - a[1])
          .slice(0, 6)
          .map(([h, b]) => `${h}: ${kb(b)}`),
        uncompressedText: rows
          .filter((r) => textual(r) && r.encoding === 'none' && r.decoded > 20 * 1024)
          .map((r) => ({ kb: kb(r.decoded), url: r.url.slice(0, 110) })),
        imagesOver200Kb: rows.filter((r) => r.type === 'image' && r.transfer > 200 * 1024).length,
      };
      console.log(`BREAKDOWN ${JSON.stringify(detail)}`);

      record(testInfo, `breakdown: ${p.name} (${vp.name})`, {
        requests: rows.length,
        transferMB: mb(sum(all, 'transfer')),
        decodedMB: mb(sum(all, 'decoded')),
        thirdPartyTransferMB: mb(sum((r) => r.party === 'third', 'transfer')),
        imagesTransferMB: mb(sum((r) => r.type === 'image', 'transfer')),
        scriptsTransferMB: mb(sum((r) => r.type === 'script', 'transfer')),
      });
    });
  }
}
