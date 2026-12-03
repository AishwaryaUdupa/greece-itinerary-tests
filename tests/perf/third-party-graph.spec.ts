import { test } from '@playwright/test';
import { record } from '../../utils/perf';
import { measurePhases } from '../../utils/phases';
import { routes } from '../../utils/routes';
import { closureOf, learn, loadGraph, saveGraph, stillLoading, stubbedRoots } from '../../utils/thirdPartyGraph';

/**
 * THIRD-PARTY DEPENDENCY MAP (measures, never fails).
 * For each page, which script or document asked for each third-party host, how many requests and how many KB.
 * The observed edges are merged into data/third-party-graph.json: a host or edge not seen before is LEARNED
 * (logged as GRAPHLEARN and kept as a test annotation), not reported as a failure. The map only grows.
 */
test.setTimeout(180_000);

const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];

for (const p of pages) {
  test(`third-party map: ${p.name} @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'uses the Chrome DevTools Protocol');
    const m = await measurePhases(browser, p.path, { slow4g: false });
    const edges = JSON.parse(String(m.thirdPartyEdges)) as { from: string; to: string; n: number; kb: number }[];
    console.log(`DEPGRAPH ${JSON.stringify({ page: p.name, edges })}`);

    const { graph, newNodes, newEdges } = learn(loadGraph(), edges);
    if (newNodes.length || newEdges.length) {
      saveGraph(graph);
      console.log(`GRAPHLEARN ${JSON.stringify({ page: p.name, newNodes, newEdges })}`);
      testInfo.annotations.push({ type: 'graph-learned', description: [...newNodes.map((n) => `node ${n}`), ...newEdges.map((e) => `edge ${e}`)].join('; ') });
    }

    // What do today's stubs already silence, and what would still load?
    const covered = closureOf(graph, stubbedRoots);
    record(testInfo, `third-party map: ${p.name}`, {
      requests: m.requests,
      transferMB: m.transferMB,
      graphNodes: Object.keys(graph).length,
      learnedNodes: newNodes.length,
      learnedEdges: newEdges.length,
      coveredByStubs: covered.length,
      stillLoadingHosts: stillLoading(graph, covered).length,
    });
  });
}
