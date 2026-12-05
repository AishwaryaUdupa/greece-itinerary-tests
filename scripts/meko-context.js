// Builds the context pack that agents keep in Meko (the project's context layer).
//   node scripts/meko-context.js            prints the pack (markdown) to stdout
//   node scripts/meko-context.js --write    also writes data/meko-context-pack.md
// The pack is small on purpose: what an agent needs to resume work without re-reading 400+ history rows.
// Agents store it in Meko memory after a run and search Meko for it before starting (see AGENTS.md).
const fs = require('fs');
const HIST = 'data/perf-history.jsonl';
const GRAPH = 'data/third-party-graph.json';

const rows = fs.existsSync(HIST) ? fs.readFileSync(HIST, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)) : [];
const graph = fs.existsSync(GRAPH) ? JSON.parse(fs.readFileSync(GRAPH, 'utf8')) : { nodes: {} };
const nodes = graph.nodes || graph;

const median = (a) => {
  const s = a.filter((x) => typeof x === 'number').sort((x, y) => x - y);
  return s.length ? s[Math.floor((s.length - 1) / 2)] : null;
};
const metric = (scenario, key) => median(rows.filter((r) => r.scenario === scenario).map((r) => r[key]));
const fmt = (v, unit = '') => (v == null ? 'n/a' : `${v}${unit}`);

const runs = [...new Map(rows.map((r) => [r.runId, r.ts])).entries()].sort((a, b) => String(a[1]).localeCompare(String(b[1])));
const last = runs[runs.length - 1];
const edgeCount = Object.values(nodes).reduce((n, v) => n + (Array.isArray(v) ? v.length : 0), 0);

const planner = 'mock: Greece trip planner desktop';
const asShipped = metric(`${planner}, as shipped`, 'transferMB');
const routed = metric(`${planner}, routed to mock server`, 'transferMB');
const saved = asShipped != null && routed != null ? +(asShipped - routed).toFixed(2) : null;

const lines = [
  '# Greece itinerary tests: context pack',
  `Generated from data/perf-history.jsonl and data/third-party-graph.json (${new Date().toISOString().slice(0, 10)}).`,
  '',
  '## State',
  `- ${runs.length} CI runs stored (${rows.length} rows); latest run ${last ? last[0] : 'n/a'} at ${last ? last[1] : 'n/a'}.`,
  `- Third-party graph: ${Object.keys(nodes).length} hosts, ${edgeCount} edges. New hosts or edges are learned (GRAPHLEARN), never failures.`,
  '',
  '## Medians across stored runs (Greece trip planner)',
  `- Slow 4G LCP, as shipped: ${fmt(metric('slow-4g: Greece trip planner', 'lcpMs'), ' ms')}`,
  `- Desktop page weight, as shipped: ${fmt(asShipped, ' MB')}; with third parties routed to the mock server: ${fmt(routed, ' MB')} (saves ${fmt(saved, ' MB')}).`,
  `- Slow 4G LCP, LCP image first + video lazy + third parties mocked: ${fmt(metric('phases: Greece trip planner, LCP image first + video lazy + third parties mocked', 'lcpMs'), ' ms')}`,
  '',
  '## Rules agents must keep',
  '- Layers: UI, API, perf and e2e agents stay in their own folders (npm run check:boundaries).',
  '- Only third-party, non-essential scripts may be stubbed; never the site\'s own bundles.',
  '- Savings accrue to the site under test (its CDN, LogRocket and CI bills), not to Meko; do not claim otherwise.',
  '',
];

const out = lines.join('\n');
if (process.argv.includes('--write')) fs.writeFileSync('data/meko-context-pack.md', out + '\n');
console.log(out);
