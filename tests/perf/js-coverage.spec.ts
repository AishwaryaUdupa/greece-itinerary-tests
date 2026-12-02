import { test } from '@playwright/test';
import fs from 'fs';
import path from 'path';
import { record } from '../../utils/perf';
import { deadFunctions, intervalBytes, unusedIntervals } from '../../utils/coverage';
import { routes } from '../../utils/routes';

/**
 * Can the JavaScript be made smaller? Decoded size is what the browser parses after
 * decompression; it is NOT what travellers download (that is the transferred size).
 * But code that is shipped and never run is the main thing a site can cut: it shrinks
 * the download AND the parse/execute cost.
 *
 * Measures only (no assertions). Writes test-results/unused-code-<page>.json: per script,
 * the unused share, the estimated download saving, and the biggest never-called functions,
 * i.e. a worklist for whoever owns the bundle. "Unused at load" is an upper bound for what
 * code-splitting could defer: some of it runs later, on interaction.
 */
const pages = [
  { name: 'Greece trip planner', path: routes.planner, slug: 'planner' },
  { name: 'Greece guides list', path: routes.guides, slug: 'guides' },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary, slug: 'itinerary' },
];
const kb = (b: number) => Math.round(b / 1024);
const mb = (b: number) => Math.round((b / 1048576) * 100) / 100;
const siteOwned = (host: string) => /wanderlog|itin-/.test(host);

test.setTimeout(120_000);

for (const p of pages) {
  test(`${p.name} JavaScript coverage @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'JS coverage uses the Chrome DevTools Protocol');
    const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, locale: 'en-US' });
    const page = await context.newPage();

    // transferred bytes per script URL, to turn "unused decoded bytes" into download savings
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
    let unusedBytes = 0;
    let estSaved = 0;
    let thirdPartySaved = 0;
    const scripts = coverage
      .filter((c) => c.url && !c.url.startsWith('blob:') && !c.url.startsWith('chrome'))
      .map((c) => {
        const source = c.source ?? '';
        const total = source.length;
        const functions = c.functions ?? [];
        const intervals = unusedIntervals(total, functions);
        const unused = intervalBytes(intervals);
        const t = transfer.get(c.url) ?? 0;
        const saved = total > 0 && t > 0 ? (unused / total) * t : 0;
        const host = new URL(c.url).hostname;
        totalBytes += total;
        unusedBytes += unused;
        estSaved += saved;
        if (!siteOwned(host)) thirdPartySaved += saved;
        return {
          url: c.url,
          owner: siteOwned(host) ? 'site' : 'third-party',
          decodedKb: kb(total),
          unusedKb: kb(unused),
          unusedPct: total ? Math.round((unused / total) * 100) : 0,
          transferKb: kb(t),
          estSavedTransferKb: kb(saved),
          unusedRegions: intervals.length,
          neverCalledFunctions: deadFunctions(source, functions, 5),
        };
      })
      .sort((a, b) => b.unusedKb - a.unusedKb);

    fs.mkdirSync('test-results', { recursive: true });
    fs.writeFileSync(
      path.join('test-results', `unused-code-${p.slug}.json`),
      JSON.stringify({ page: p.name, totalDecodedMB: mb(totalBytes), unusedMB: mb(unusedBytes), estDownloadSavedMB: mb(estSaved), scripts: scripts.slice(0, 25) }, null, 2),
    );
    console.log(
      `COVERAGE ${JSON.stringify({
        scenario: p.name,
        scripts: scripts.length,
        top8ByUnused: scripts.slice(0, 8).map((s) => ({ ...s, url: s.url.slice(0, 100), neverCalledFunctions: s.neverCalledFunctions.length })),
        topDeadFunctions: scripts.slice(0, 3).flatMap((s) => s.neverCalledFunctions.slice(0, 2).map((f) => ({ script: s.url.slice(-50), ...f }))),
      })}`,
    );

    // One log line per script so the full list can be read straight from the CI log.
    for (const s of scripts.slice(0, 20)) {
      console.log(
        `COVSCRIPT ${JSON.stringify({
          page: p.name,
          url: s.url.replace(/^https?:\/\//, '').slice(0, 110),
          owner: s.owner,
          decodedKb: s.decodedKb,
          unusedKb: s.unusedKb,
          unusedPct: s.unusedPct,
          transferKb: s.transferKb,
          estSavedKb: s.estSavedTransferKb,
          regions: s.unusedRegions,
          biggestNeverCalled: s.neverCalledFunctions.slice(0, 2).map((f) => `${f.name} ${kb(f.bytes)}KB: ${f.preview.slice(0, 60)}`),
        })}`,
      );
    }

    record(testInfo, `coverage: ${p.name}`, {
      jsDecodedMB: mb(totalBytes),
      jsUnusedMB: mb(unusedBytes),
      unusedPct: totalBytes ? Math.round((unusedBytes / totalBytes) * 100) : 0,
      estTransferSavedMB: mb(estSaved),
      thirdPartyShareOfSavingsPct: estSaved ? Math.round((thirdPartySaved / estSaved) * 100) : 0,
    });
  });
}
