// Prints a readable table from test-results/perf-metrics.jsonl
const fs = require('fs');
const file = 'test-results/perf-metrics.jsonl';
if (!fs.existsSync(file)) { console.log('No perf metrics recorded.'); process.exit(0); }
const rows = fs.readFileSync(file, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l));
const groups = {};
for (const r of rows) (groups[r.scenario.split(':')[0]] ||= []).push(r);
const fmt = (v) => (v === undefined ? '-' : String(v));
const table = (title, cols, items) => {
  console.log(`\n### ${title}`);
  const header = ['Scenario', ...cols.map((c) => c[1])];
  const body = items.map((r) => [r.scenario.split(': ').slice(1).join(': '), ...cols.map((c) => fmt(r[c[0]]))]);
  const w = header.map((h, i) => Math.max(h.length, ...body.map((b) => b[i].length)));
  const line = (a) => '| ' + a.map((x, i) => x.padEnd(w[i])).join(' | ') + ' |';
  console.log(line(header)); console.log('|' + w.map((x) => '-'.repeat(x + 2)).join('|') + '|');
  body.forEach((b) => console.log(line(b)));
};
const nav = [['ttfbMs', 'TTFB ms'], ['domContentLoadedMs', 'DCL ms'], ['loadMs', 'Load ms'], ['lcpMs', 'LCP ms'], ['cls', 'CLS']];
if (groups.load) table('Cold page loads (median of 3)', nav, groups.load);
if (groups['slow-4g']) table('Slow 4G + 4x CPU throttle (mobile)', nav, groups['slow-4g']);
if (groups.breakdown) table('Weight breakdown (transferred vs decoded)', [['requests', 'Requests'], ['transferMB', 'Transfer MB'], ['decodedMB', 'Decoded MB'], ['thirdPartyTransferMB', '3rd-party MB'], ['imagesTransferMB', 'Images MB'], ['scriptsTransferMB', 'Scripts MB']], groups.breakdown);
if (groups.experiment) table('Experiment: Slow 4G planner, with and without promo media', [...nav, ['mediaRequestsBlocked', 'Media blocked']], groups.experiment);
if (groups.coverage) table('JavaScript shipped vs run at load (Chrome coverage)', [['jsDecodedMB', 'JS decoded MB'], ['jsUnusedMB', 'Unused MB'], ['unusedPct', 'Unused %'], ['estTransferSavedMB', 'Est. download saved MB'], ['thirdPartyShareOfSavingsPct', '3rd-party share %']], groups.coverage);
if (groups.whatif) table('What-if: defer non-essential third parties (payments, session replay, analytics)', [['requests', 'Requests'], ['requestsBlocked', 'Blocked'], ['transferMB', 'Transfer MB'], ['decodedMB', 'Decoded MB'], ['jsDecodedMB', 'JS decoded MB'], ['lcpMs', 'LCP ms'], ['scriptErrors', 'Script errors'], ['headingVisible', 'Heading ok']], groups.whatif);
if (groups.mock) table('Mock routing: as shipped vs blocked vs routed to the mock server', [['requests', 'Requests'], ['transferMB', 'Transfer MB'], ['decodedMB', 'Decoded MB'], ['jsDecodedMB', 'JS decoded MB'], ['lcpMs', 'LCP ms'], ['scriptErrors', 'Script errors'], ['headingVisible', 'Heading ok'], ['stubsServed', 'Stubs served'], ['stubBytes', 'Stub bytes']], groups.mock);
if (groups.phases) {
  table('Load phases on Slow 4G (ms from navigation start)', [['ttfbMs', 'TTFB'], ['fcpMs', 'FCP'], ['lcpMs', 'LCP'], ['lcpElement', 'LCP el.'], ['loadMs', 'Load'], ['mainBundleKB', 'Main bundle KB'], ['mainBundleDoneMs', 'Bundle done'], ['msFromMainBundleToLcp', 'Bundle to LCP'], ['scriptChainDepth', 'Chain depth'], ['lastApiBeforeLcpMs', 'Last API before LCP'], ['lcpImageKB', 'LCP img KB'], ['lcpImageStartMs', 'LCP img start'], ['lcpImageDoneMs', 'LCP img done']], groups.phases);
  table('Load phases: bytes competing before LCP, and main-thread cost', [['mbBeforeLcp', 'MB before LCP'], ['scriptMbBeforeLcp', 'Script MB'], ['imageMbBeforeLcp', 'Image MB'], ['deferrableMbBeforeLcp', 'Telemetry/payments MB'], ['otherDomainMbBeforeLcp', 'Other-domain MB'], ['mediaMbBeforeLcp', 'Media MB'], ['mbAfterLcp', 'MB after LCP'], ['scriptMs', 'Script ms'], ['layoutAndStyleMs', 'Layout+style ms'], ['mainThreadBusyMs', 'Main thread ms'], ['longTasks', 'Long tasks'], ['blockingMs', 'Blocking ms']], groups.phases);
}
if (groups.weight) table('Page weight', [['requests', 'Requests'], ['transferMB', 'Transferred MB'], ['decodedMB', 'Decoded MB']], groups.weight);
if (groups.interaction) table('Interaction', [['feedbackMs', 'Feedback ms']], groups.interaction);
if (groups.http) table('Server response (5 requests)', [['medianMs', 'Median ms'], ['maxMs', 'Max ms'], ['encoding', 'Encoding']], groups.http);
