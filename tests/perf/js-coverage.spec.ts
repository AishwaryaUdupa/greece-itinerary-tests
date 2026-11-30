import { test } from '@playwright/test';
import { record } from '../../utils/perf';
import { routes } from '../../utils/routes';

/**
 * Can the JavaScript be made smaller? Decoded size is what the browser parses
 * after decompression; it is NOT what travellers download (that is the transferred
 * size). But code that is shipped and never run is the main thing a site can cut:
 * it shrinks the download AND the parse/execute cost. Chrome's JS coverage tells us
 * how much of each script ran during a normal page load.
 *
 * Measures only (no assertions). "Unused at load" is an upper bound for what
 * code-splitting could defer: some of it runs later, on interaction.
 */
const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];
const kb = (b: number) => Math.round(b / 1024);
const mb = (b: number) => Math.round((b / 1048576) * 100) / 100;

test.setTimeout(120_000);

for (const p of pages) {
  test(`${p.name} JavaScript coverage @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'JS coverage uses the Chrome DevTools Protocol');
    const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, locale: 'en-US' });
    const page = await context.newPage();

    // transferred bytes per script URL, to convert "unused decoded bytes" into download savings
    const transfer = new Map<string, number>();
    const pending: Promise<void>[] = [];
    page.on('response', (res) => {
      if (res.request().resourceType() !== 'script') return;
      pending.push(
        (async () => {
          try {
            await res.finished();
            const s = await res.request().sizes();
            transfer.set(res.url(), s.responseBodySize + s.responseHeadersSize);
          } catch {
            /* ignore */
          }
        })(),
      );
    });

    await page.coverage.startJSCoverage({ resetOnNavigation: false });
    await page.goto(p.path, { waitUntil: 'load' });
    await page.waitForTimeout(2500);
    const coverage = await page.coverage.stopJSCoverage();
    await Promise.all(pending);
    await context.close();

    let totalBytes = 0;
    let usedBytes = 0;
    let estSavedTransfer = 0;
    const scripts = coverage
      .filter((c) => c.url && !c.url.startsWith('blob:') && !c.url.startsWith('chrome'))
      .map((c) => {
        const total = c.source?.length ?? 0;
        // V8 reports nested ranges (an unused block inside a used function). Mark every
        // character with the innermost range covering it: apply widest ranges first.
        const marks = new Uint8Array(total);
        const ranges = (c.functions ?? []).flatMap((f) => f.ranges).sort((x, y) => y.endOffset - y.startOffset - (x.endOffset - x.startOffset));
        for (const r of ranges) marks.fill(r.count > 0 ? 1 : 0, r.startOffset, Math.min(r.endOffset, total));
        const usedClamped = marks.reduce((acc, v) => acc + v, 0);
        const t = transfer.get(c.url) ?? 0;
        const unused = total - usedClamped;
        const saved = total > 0 && t > 0 ? (unused / total) * t : 0;
        totalBytes += total;
        usedBytes += usedClamped;
        estSavedTransfer += saved;
        return { url: c.url, decodedKb: kb(total), unusedKb: kb(unused), unusedPct: total ? Math.round((unused / total) * 100) : 0, transferKb: kb(t), estSavedTransferKb: kb(saved) };
      });

    console.log(
      `COVERAGE ${JSON.stringify({
        scenario: p.name,
        scripts: scripts.length,
        top8ByUnused: scripts.sort((a, b) => b.unusedKb - a.unusedKb).slice(0, 8).map((s) => ({ ...s, url: s.url.slice(0, 100) })),
      })}`,
    );

    const unusedBytes = totalBytes - usedBytes;
    record(testInfo, `coverage: ${p.name}`, {
      jsDecodedMB: mb(totalBytes),
      jsUnusedMB: mb(unusedBytes),
      unusedPct: totalBytes ? Math.round((unusedBytes / totalBytes) * 100) : 0,
      estTransferSavedMB: mb(estSavedTransfer),
    });
  });
}
