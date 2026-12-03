import type { Browser, Page } from '@playwright/test';
import { deferrableThirdParties, trackWeight } from './perf';

/**
 * Where does a cold load spend its time? Measures the phases of one page load so we can say
 * "the network is the bottleneck" or "the CPU is" from data instead of guessing.
 *
 * Network side comes from the Chrome DevTools Protocol (request start/end and compressed bytes, which
 * the in-page Resource Timing API hides for cross-origin requests). Browser side comes from paint,
 * largest-contentful-paint and long-task observers plus Chrome's own main-thread counters.
 * Owned by the perf agent. Measures only; asserts nothing.
 */
export type PhaseOptions = {
  slow4g: boolean;
  blockWhen?: (url: string, resourceType: string) => boolean;
  prepare?: (page: Page) => Promise<void>;
};

type Req = { url: string; type: string; start: number; firstByte: number; end: number; bytes: number; initiatorUrl: string; initiatorType: string };

const mb = (b: number) => Math.round((b / 1048576) * 100) / 100;
const ms = (v: number) => Math.round(v);
const registrable = (host: string) => host.split('.').slice(-2).join('.');

export async function measurePhases(browser: Browser, pagePath: string, opts: PhaseOptions): Promise<Record<string, number | string>> {
  const context = await browser.newContext(
    opts.slow4g
      ? { viewport: { width: 412, height: 915 }, isMobile: true, hasTouch: true, locale: 'en-US' }
      : { viewport: { width: 1280, height: 720 }, locale: 'en-US' },
  );
  const page = await context.newPage();
  await opts.prepare?.(page);
  let blocked = 0;
  if (opts.blockWhen) {
    await page.route('**/*', (route) => {
      const r = route.request();
      if (opts.blockWhen!(r.url(), r.resourceType())) {
        blocked++;
        return route.abort('blockedbyclient');
      }
      // fallback (not continue) so an earlier handler, such as the mock server's, still gets the request
      return route.fallback();
    });
  }

  const cdp = await context.newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Performance.enable');
  if (opts.slow4g) {
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: (1.6 * 1024 * 1024) / 8, uploadThroughput: (750 * 1024) / 8 });
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  }

  const reqs = new Map<string, Req>();
  let t0 = -1;
  cdp.on('Network.requestWillBeSent', (e: any) => {
    if (t0 < 0 && e.type === 'Document') t0 = e.timestamp;
    const initiator = e.initiator ?? {};
    const initiatorUrl = initiator.url ?? initiator.stack?.callFrames?.[0]?.url ?? '';
    reqs.set(e.requestId, { url: e.request.url, type: e.type ?? '', start: e.timestamp, firstByte: 0, end: 0, bytes: 0, initiatorUrl, initiatorType: initiator.type ?? '' });
  });
  cdp.on('Network.responseReceived', (e: any) => {
    const r = reqs.get(e.requestId);
    if (r) r.firstByte = e.timestamp;
  });
  cdp.on('Network.loadingFinished', (e: any) => {
    const r = reqs.get(e.requestId);
    if (r) {
      r.end = e.timestamp;
      r.bytes = e.encodedDataLength ?? 0;
    }
  });

  await page.addInitScript(() => {
    const w = window as any;
    w.__ph = { fcp: 0, lcp: 0, lcpEl: '', lcpUrl: '', tasks: [] as [number, number][] };
    try {
      new PerformanceObserver((l) => {
        for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') w.__ph.fcp = e.startTime;
      }).observe({ type: 'paint', buffered: true });
      new PerformanceObserver((l) => {
        const e = l.getEntries().at(-1) as any;
        if (e) {
          w.__ph.lcp = e.renderTime || e.loadTime || e.startTime;
          w.__ph.lcpEl = (e.element?.tagName ?? '').toLowerCase();
          w.__ph.lcpUrl = e.url ?? '';
        }
      }).observe({ type: 'largest-contentful-paint', buffered: true });
      new PerformanceObserver((l) => {
        for (const e of l.getEntries()) w.__ph.tasks.push([e.startTime, e.duration]);
      }).observe({ type: 'longtask', buffered: true });
    } catch {
      /* entry type not supported */
    }
  });

  const weight = trackWeight(page);
  await page.goto(pagePath, { waitUntil: 'load', timeout: 120_000 });
  await page.waitForTimeout(3000); // late LCP candidates and the API calls that follow the first render
  const ph = await page.evaluate(() => {
    const w = window as any;
    const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming;
    return { ...w.__ph, ttfb: nav.responseStart, load: nav.loadEventEnd, dcl: nav.domContentLoadedEventEnd, host: location.hostname };
  });
  const counters = Object.fromEntries(((await cdp.send('Performance.getMetrics')) as any).metrics.map((m: any) => [m.name, m.value]));
  const w = await weight.finish();
  await context.close();

  // ---- derive phases (all milliseconds from navigation start) ----
  const rel = (t: number) => (t > 0 && t0 > 0 ? (t - t0) * 1000 : 0);
  const done = [...reqs.values()].filter((r) => r.end > 0);
  const firstParty = (url: string) => {
    try {
      return registrable(new URL(url).hostname) === registrable(ph.host);
    } catch {
      return true;
    }
  };
  const beforeLcp = done.filter((r) => rel(r.end) <= ph.lcp);
  const sumBytes = (rows: Req[]) => rows.reduce((a, r) => a + r.bytes, 0);

  const scripts = done.filter((r) => r.type === 'Script');
  const mainBundle = [...scripts].sort((a, b) => b.bytes - a.bytes)[0];
  const apis = done.filter((r) => (r.type === 'Fetch' || r.type === 'XHR') && firstParty(r.url) && /\/api\//.test(r.url));
  const apisBeforeLcp = apis.filter((r) => rel(r.start) <= ph.lcp);
  const lastApiEnd = apisBeforeLcp.length ? Math.max(...apisBeforeLcp.map((r) => rel(r.end))) : 0;

  // How many hops deep is the longest script chain that started before LCP? (a script loaded by a script, and so on)
  const byUrl = new Map(done.map((r) => [r.url, r]));
  const depth = (r: Req, seen = new Set<string>()): number => {
    const parent = r.initiatorUrl ? byUrl.get(r.initiatorUrl) : undefined;
    if (!parent || parent === r || seen.has(r.url)) return 0;
    seen.add(r.url);
    return 1 + depth(parent, seen);
  };
  const chainDepth = Math.max(0, ...scripts.filter((r) => rel(r.start) <= ph.lcp).map((r) => depth(r)));

  const tasks = (ph.tasks as [number, number][]).filter(([start]) => start >= ph.fcp);
  const tbt = tasks.reduce((a, [, d]) => a + Math.max(0, d - 50), 0);
  const lcpReq = ph.lcpUrl ? done.find((r) => r.url === ph.lcpUrl) : undefined;
  const hostMb = new Map<string, number>();
  for (const r of beforeLcp) {
    const h = (() => { try { return new URL(r.url).hostname; } catch { return 'other'; } })();
    hostMb.set(h, (hostMb.get(h) ?? 0) + r.bytes);
  }
  const topHosts = [...hostMb.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3).map(([h, b]) => `${h} ${mb(b)}MB`).join(' | ');
  const label = (r: Req) => {
    try {
      const u = new URL(r.url);
      return `${r.type} ${u.hostname}${u.pathname.slice(-40)} ${Math.round(r.bytes / 1024)}KB`;
    } catch {
      return `${r.type} ${r.url.slice(0, 40)}`;
    }
  };
  const afterLcp = done.filter((r) => rel(r.end) > ph.lcp).sort((a, b) => b.bytes - a.bytes);
  const topAfterLcp = afterLcp.slice(0, 8).map(label).join(' | ');
  const topBeforeLcp = [...beforeLcp].sort((a, b) => b.bytes - a.bytes).slice(0, 8).map(label).join(' | ');
  // Who asked for each third-party resource? Edge = requester -> third-party host, with count and size.
  const hostOf = (u: string) => {
    try {
      return new URL(u).hostname;
    } catch {
      return '';
    }
  };
  const own = (h: string) => /wanderlog/i.test(h);
  const parentLabel = (r: Req) => {
    if (r.initiatorType === 'parser') return 'page HTML';
    if (!r.initiatorUrl) return r.initiatorType === 'script' ? 'script (unknown)' : r.initiatorType || 'other';
    const h = hostOf(r.initiatorUrl);
    return own(h) ? `site:${(r.initiatorUrl.split('/').pop() ?? '').split('?')[0].replace(/[0-9a-f]{8,}/g, '#').slice(0, 24)}` : h;
  };
  const edgeMap = new Map<string, { from: string; to: string; n: number; bytes: number }>();
  for (const r of done) {
    const to = hostOf(r.url);
    if (!to || own(to)) continue;
    const from = parentLabel(r);
    const key = `${from}>${to}`;
    const e = edgeMap.get(key) ?? { from, to, n: 0, bytes: 0 };
    e.n++;
    e.bytes += r.bytes;
    edgeMap.set(key, e);
  }
  const thirdPartyEdges = JSON.stringify(
    [...edgeMap.values()]
      .sort((a, b) => b.bytes - a.bytes)
      .slice(0, 30)
      .map((e) => ({ from: e.from, to: e.to, n: e.n, kb: Math.round(e.bytes / 1024) })),
  );
  const waitedAfterBundle = mainBundle ? Math.max(0, ph.lcp - rel(mainBundle.end)) : 0;

  return {
    ttfbMs: ms(ph.ttfb),
    fcpMs: ms(ph.fcp),
    lcpMs: ms(ph.lcp),
    // everything the page fetched, from the same load as the timings
    transferMB: w.transferMB,
    decodedMB: w.decodedMB,
    jsTransferMB: w.jsTransferMB,
    jsDecodedMB: w.jsDecodedMB,
    requests: w.requests,
    lcpElement: ph.lcpEl || 'unknown',
    loadMs: ms(ph.load),
    // network: what competed for the pipe before the first meaningful render
    mbBeforeLcp: mb(sumBytes(beforeLcp)),
    scriptMbBeforeLcp: mb(sumBytes(beforeLcp.filter((r) => r.type === 'Script'))),
    imageMbBeforeLcp: mb(sumBytes(beforeLcp.filter((r) => r.type === 'Image'))),
    // telemetry/payments/analytics only (the list the what-if experiments defer), not every other domain
    deferrableMbBeforeLcp: mb(sumBytes(beforeLcp.filter((r) => deferrableThirdParties.test(r.url)))),
    otherDomainMbBeforeLcp: mb(sumBytes(beforeLcp.filter((r) => !firstParty(r.url)))),
    topHostsBeforeLcp: topHosts,
    thirdPartyEdges,
    topBeforeLcp,
    topAfterLcp,
    lcpUrl: ph.lcpUrl,
    lcpImageKB: lcpReq ? Math.round(lcpReq.bytes / 1024) : 0,
    lcpImageStartMs: lcpReq ? ms(rel(lcpReq.start)) : 0,
    lcpImageDoneMs: lcpReq ? ms(rel(lcpReq.end)) : 0,
    mediaMbBeforeLcp: mb(sumBytes(beforeLcp.filter((r) => r.type === 'Media'))),
    mbAfterLcp: mb(sumBytes(done) - sumBytes(beforeLcp)),
    requestsBeforeLcp: beforeLcp.length,
    // critical path
    mainBundleKB: mainBundle ? Math.round(mainBundle.bytes / 1024) : 0,
    mainBundleDoneMs: mainBundle ? ms(rel(mainBundle.end)) : 0,
    msFromMainBundleToLcp: ms(waitedAfterBundle),
    scriptChainDepth: chainDepth,
    apiCalls: apis.length,
    apiCallsBeforeLcp: apisBeforeLcp.length,
    lastApiBeforeLcpMs: ms(lastApiEnd),
    // browser: main-thread cost, with the 4x CPU throttle applied when slow4g
    scriptMs: ms((counters.ScriptDuration ?? 0) * 1000),
    layoutAndStyleMs: ms(((counters.LayoutDuration ?? 0) + (counters.RecalcStyleDuration ?? 0)) * 1000),
    mainThreadBusyMs: ms((counters.TaskDuration ?? 0) * 1000),
    longTasks: tasks.length,
    blockingMs: ms(tbt),
    requestsBlocked: blocked,
  };
}
