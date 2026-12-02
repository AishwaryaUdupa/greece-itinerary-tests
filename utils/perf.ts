import { Browser, Page, TestInfo } from '@playwright/test';
import fs from 'fs';
import path from 'path';

/**
 * Performance budgets. Web-vitals ceilings follow Google's "poor" thresholds
 * (anything past these is a genuinely bad experience): TTFB 1.8s, LCP 4s, CLS 0.25.
 * Page-weight / request-count / API budgets are pragmatic ceilings for a content-heavy
 * travel site; override with env vars when you adopt your own targets.
 */
const n = (name: string, fallback: number) => Number(process.env[name] ?? fallback);

export const budgets = {
  ttfbMs: n('PERF_TTFB_MS', 1800),
  domContentLoadedMs: n('PERF_DCL_MS', 5000),
  loadMs: n('PERF_LOAD_MS', 10000),
  lcpMs: n('PERF_LCP_MS', 4000),
  cls: n('PERF_CLS', 0.25),
  maxRequests: n('PERF_MAX_REQUESTS', 250),
  // Travellers download TRANSFERRED (compressed) bytes, so that is what the budget gates.
  // Measured 2026-11-30: planner 5.7 MB, guides 3.7-4.1 MB, itinerary 3.9-4.2 MB; 7 MB leaves
  // headroom but still catches a regression of about 1.3 MB.
  maxTransferWeightMB: n('PERF_MAX_TRANSFER_MB', 7),
  // Decoded size (after decompression) drives parse/memory cost, not download. Informational: it
  // is recorded and only gated by a generous ceiling against runaway growth (measured 9-12.3 MB).
  maxDecodedWeightMB: n('PERF_MAX_WEIGHT_MB', 16),
  slow4gLoadMs: n('PERF_SLOW4G_LOAD_MS', 25000),
  // Slow 4G LCP is gated against a measured baseline, not Google's 2.5-4 s guidance, which this
  // site misses by design (measured 14.1-14.7 s; blocking the 2.4 MB promo video only reached 12.9 s).
  // Fail if it gets more than 20% worse than baseline; 10 s stays as an advisory target.
  slow4gLcpBaselineMs: n('PERF_SLOW4G_LCP_BASELINE_MS', 14500),
  slow4gLcpMs: n('PERF_SLOW4G_LCP_MS', Math.round(n('PERF_SLOW4G_LCP_BASELINE_MS', 14500) * 1.2)),
  slow4gLcpTargetMs: 10000,
  interactionMs: n('PERF_INTERACTION_MS', 3000),
  apiMedianMs: n('PERF_API_MEDIAN_MS', 2000),
};

export type NavMetrics = {
  ttfbMs: number;
  domContentLoadedMs: number;
  loadMs: number;
  lcpMs: number;
  cls: number;
};

/** Install LCP / CLS observers before any page script runs. Call before page.goto(). */
export async function installVitalsObservers(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const w = window as any;
    w.__perf = { lcp: 0, cls: 0 };
    try {
      new PerformanceObserver((list) => {
        const entries = list.getEntries();
        const last = entries[entries.length - 1] as any;
        if (last) w.__perf.lcp = last.renderTime || last.loadTime || last.startTime;
      }).observe({ type: 'largest-contentful-paint', buffered: true });
      new PerformanceObserver((list) => {
        for (const e of list.getEntries() as any[]) if (!e.hadRecentInput) w.__perf.cls += e.value;
      }).observe({ type: 'layout-shift', buffered: true });
    } catch {
      /* browser without these entry types */
    }
  });
}

/** Read navigation timing + vitals after the page has loaded and settled. */
export async function readNavMetrics(page: Page): Promise<NavMetrics> {
  await page.waitForLoadState('load');
  await page.waitForTimeout(2500); // let late LCP candidates and layout shifts land
  return page.evaluate(() => {
    const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming;
    const p = (window as any).__perf ?? { lcp: 0, cls: 0 };
    return {
      ttfbMs: Math.round(nav.responseStart),
      domContentLoadedMs: Math.round(nav.domContentLoadedEventEnd),
      loadMs: Math.round(nav.loadEventEnd),
      lcpMs: Math.round(p.lcp),
      cls: Math.round(p.cls * 1000) / 1000,
    };
  });
}

export function median(values: number[]): number {
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

export function medianMetrics(runs: NavMetrics[]): NavMetrics {
  return {
    ttfbMs: median(runs.map((r) => r.ttfbMs)),
    domContentLoadedMs: median(runs.map((r) => r.domContentLoadedMs)),
    loadMs: median(runs.map((r) => r.loadMs)),
    lcpMs: median(runs.map((r) => r.lcpMs)),
    cls: median(runs.map((r) => r.cls)),
  };
}

/** Print a metric line (visible in CI logs), attach it to the test, and append to a JSONL file. */
export function record(testInfo: TestInfo, scenario: string, metrics: Record<string, number | string>): void {
  const row = { scenario, project: testInfo.project.name, build: process.env.SITE_BUILD ?? '', ...metrics };
  console.log(`PERF ${JSON.stringify(row)}`);
  testInfo.annotations.push({ type: 'perf', description: JSON.stringify(metrics) });
  const file = path.join('test-results', 'perf-metrics.jsonl');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.appendFileSync(file, JSON.stringify(row) + '\n');
}

/**
 * Third parties a first view does not need: payments (only needed at checkout), session
 * replay/logging, analytics and ad pixels. Used by the what-if experiments to measure what
 * deferring them would save. It never edits the site; it only stops these requests.
 */
export const deferrableThirdParties =
  /js\.stripe\.com|lr-ingest\.io|logrocket|googletagmanager|google-analytics|doubleclick|facebook\.net|connect\.facebook|clarity\.ms|hotjar|bugsnag|segment\.(io|com)|mixpanel|amplitude/i;

/** Tracks requests, transferred bytes (what travellers download) and decoded bytes (what the browser parses). */
export function trackWeight(page: Page) {
  let requests = 0;
  const rows: Promise<{ type: string; transfer: number; decoded: number }>[] = [];
  page.on('request', () => requests++);
  page.on('response', (res) => {
    rows.push(
      (async () => {
        try {
          const decoded = (await res.body()).length;
          await res.finished();
          const s = await res.request().sizes();
          return { type: res.request().resourceType(), transfer: s.responseBodySize + s.responseHeadersSize, decoded };
        } catch {
          return { type: '', transfer: 0, decoded: 0 };
        }
      })(),
    );
  });
  const mb = (b: number) => Math.round((b / 1048576) * 100) / 100;
  return {
    async finish() {
      const all = await Promise.all(rows);
      const sum = (f: (r: (typeof all)[number]) => boolean, k: 'transfer' | 'decoded') => all.filter(f).reduce((a, r) => a + r[k], 0);
      return {
        requests,
        transferMB: mb(sum(() => true, 'transfer')),
        decodedMB: mb(sum(() => true, 'decoded')),
        jsTransferMB: mb(sum((r) => r.type === 'script', 'transfer')),
        jsDecodedMB: mb(sum((r) => r.type === 'script', 'decoded')),
      };
    },
  };
}

const IGNORED_PAGE_ERRORS = [/ResizeObserver loop/i, /Script error\.?$/i, /Non-Error promise rejection/i, /bugsnag|access control checks/i];

export type MeasureOptions = {
  slow4g: boolean;
  /** abort matching requests (simulates not loading them) */
  blockWhen?: (url: string, resourceType: string) => boolean;
  /** runs before navigation; may return a function that adds extra columns to the result (for example mock-server stats) */
  prepare?: (page: Page) => Promise<(() => Record<string, number | string>) | void>;
};

/**
 * One cold page load, measured the same way every time: weight (transferred and decoded), vitals,
 * script errors and whether the page still shows a heading. Shared by every what-if experiment so
 * they compare like with like.
 */
export async function measurePage(browser: Browser, pagePath: string, opts: MeasureOptions): Promise<Record<string, number | string>> {
  const context = await browser.newContext(
    opts.slow4g
      ? { viewport: { width: 412, height: 915 }, isMobile: true, hasTouch: true, locale: 'en-US' }
      : { viewport: { width: 1280, height: 720 }, locale: 'en-US' },
  );
  const page = await context.newPage();
  const extras = (await opts.prepare?.(page)) ?? (() => ({}));
  let blocked = 0;
  if (opts.blockWhen) {
    await page.route('**/*', (route) => {
      const req = route.request();
      if (opts.blockWhen!(req.url(), req.resourceType())) {
        blocked++;
        return route.abort('blockedbyclient');
      }
      return route.continue();
    });
  }
  if (opts.slow4g) {
    const cdp = await context.newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: (1.6 * 1024 * 1024) / 8, uploadThroughput: (750 * 1024) / 8 });
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  }
  const scriptErrors: string[] = [];
  page.on('pageerror', (e) => {
    if (!IGNORED_PAGE_ERRORS.some((re) => re.test(e.message))) scriptErrors.push(e.message.split('\n')[0]);
  });
  await installVitalsObservers(page);
  const weight = trackWeight(page);
  await page.goto(pagePath, { waitUntil: 'load', timeout: 120_000 });
  const nav = await readNavMetrics(page);
  const w = await weight.finish();
  const headingVisible = await page.getByRole('heading').first().isVisible().catch(() => false);
  await context.close();
  return { ...w, lcpMs: nav.lcpMs, loadMs: nav.loadMs, requestsBlocked: blocked, scriptErrors: scriptErrors.length, headingVisible: headingVisible ? 'yes' : 'NO', ...extras() };
}
