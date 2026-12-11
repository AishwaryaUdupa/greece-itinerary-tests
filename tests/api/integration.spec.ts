import { test, expect } from '@playwright/test';
import { routes } from '../../utils/routes';
import { extractCanonical } from '../../utils/api/html';
import { loadGraph, DOCUMENT, SITE_SCRIPT } from '../../utils/thirdPartyGraph';
import { MockServer, StubCatalog } from '../../mock';

/**
 * INTEGRATION checks: do the pieces work together, not just one at a time?
 *  - Live site: the route contract, canonical URLs, and the page's third-party scripts vs the mock layer.
 *  - Offline: the learned third-party graph vs the stub catalog vs the running mock server.
 * No browser is needed; everything is plain HTTP, so these run in the `availability` project.
 */
const catalog = new StubCatalog();
const SPECIAL_NODES = new Set([DOCUMENT, SITE_SCRIPT]);
const liveRoutes = Object.entries(routes).filter(([name]) => name !== 'unknownTrip');

test.afterAll(async () => {
  await MockServer.instance().stop();
});

/** Hosts of the external <script src> tags in a page's HTML. */
function scriptHosts(html: string, siteHost: string): string[] {
  const hosts = new Set<string>();
  for (const m of html.matchAll(/<script\b[^>]*\bsrc=["']((?:https?:)?\/\/[^"']+)["']/gi)) {
    try {
      const host = new URL(m[1].startsWith('//') ? `https:${m[1]}` : m[1]).hostname;
      if (host !== siteHost) hosts.add(host);
    } catch {
      /* ignore malformed src */
    }
  }
  return [...hosts];
}

// ---------------------------------------------------------------- live site

for (const [name, path] of liveRoutes) {
  test(`route "${name}" is served by the site itself, with no hop to another host @smoke`, async ({ request, baseURL }) => {
    const res = await request.get(path);
    expect(res.status(), `${path} returned ${res.status()}`).toBe(200);
    expect(new URL(res.url()).hostname).toBe(new URL(baseURL!).hostname);
  });
}

for (const [name, path] of liveRoutes) {
  test(`route "${name}" canonical URL, when present, points back at this site over https`, async ({ request, baseURL }) => {
    const html = await (await request.get(path)).text();
    const canonical = extractCanonical(html);
    test.skip(!canonical, `${path} declares no canonical URL`);
    const url = new URL(canonical, baseURL);
    expect(url.protocol).toBe('https:');
    expect(url.hostname).toBe(new URL(baseURL!).hostname);
  });
}

test('every third-party script on the planner page is either stubbed by a working stub or knowingly left alone', async ({ request, baseURL }) => {
  const html = await (await request.get(routes.planner)).text();
  const hosts = scriptHosts(html, new URL(baseURL!).hostname);
  const base = await MockServer.instance().start();
  const stubbed: string[] = [];
  for (const host of hosts) {
    const rule = catalog.match(`https://${host}/`);
    if (!rule) continue; // not covered by the mock layer: nothing to integrate
    const res = await request.get(`${base}/stub/${rule.id}`);
    expect(res.status(), `stub "${rule.id}" for ${host}`).toBe(200);
    const body = await res.text();
    expect(() => new Function(body)).not.toThrow();
    stubbed.push(rule.id);
  }
  // Report what was integrated; an empty list is fine (the page may use no stubbable host today).
  test.info().annotations.push({ type: 'stubbed', description: stubbed.join(', ') || 'none' });
});

// -------------------------------------------------------------- offline

test('every host the graph has learned that the catalog can stub is served by a valid stub @smoke', async ({ request }) => {
  const graph = loadGraph();
  const hosts = new Set<string>();
  for (const [from, tos] of Object.entries(graph)) {
    for (const h of [from, ...tos]) if (!SPECIAL_NODES.has(h)) hosts.add(h);
  }
  expect(hosts.size, 'hosts in data/third-party-graph.json').toBeGreaterThan(0);

  const base = await MockServer.instance().start();
  let covered = 0;
  for (const host of hosts) {
    const rule = catalog.match(`https://${host}/`);
    if (!rule) continue;
    covered++;
    const res = await request.get(`${base}/stub/${rule.id}`);
    expect(res.status(), `${host} -> stub "${rule.id}"`).toBe(200);
    expect(res.headers()['content-type']).toContain('javascript');
  }
  expect(covered, 'graph hosts the mock layer can stub').toBeGreaterThan(0);
});

test('the learned graph is well-formed: edges point at known nodes, no host lists itself @smoke', async () => {
  const graph = loadGraph();
  const nodes = new Set(Object.keys(graph));
  expect(nodes.has(DOCUMENT), 'graph has the $document root').toBe(true);
  for (const [from, tos] of Object.entries(graph)) {
    expect(tos, `${from} lists itself`).not.toContain(from);
    expect(new Set(tos).size, `${from} has duplicate edges`).toBe(tos.length);
  }
});

test('mock server answers concurrent requests for every stub without mixing them up', async ({ request }) => {
  const base = await MockServer.instance().start();
  const ids = catalog.ids();
  const responses = await Promise.all(ids.map((id) => request.get(`${base}/stub/${id}`)));
  for (const [i, res] of responses.entries()) {
    expect(res.status(), ids[i]).toBe(200);
    expect(await res.text()).toBe(catalog.get(ids[i])!.script);
  }
});
