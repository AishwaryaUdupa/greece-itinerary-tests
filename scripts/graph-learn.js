// node --experimental-strip-types scripts/graph-learn.js <runId>
// Merge the DEPGRAPH lines of a CI run into data/third-party-graph.json. Adds nodes and edges; never removes.
import { execFileSync } from 'child_process';
import { learn, loadGraph, saveGraph } from '../utils/thirdPartyGraph.ts';

const runId = process.argv[2];
if (!runId) { console.error('usage: graph-learn.js <runId>'); process.exit(1); }
const log = execFileSync('gh', ['run', 'view', runId, '--log'], { encoding: 'utf8', maxBuffer: 1 << 28 });
const edges = [];
for (const line of log.split('\n')) {
  const i = line.indexOf('DEPGRAPH ');
  if (i < 0) continue;
  try { edges.push(...JSON.parse(line.slice(i + 9)).edges); } catch { /* skip */ }
}
const { graph, newNodes, newEdges } = learn(loadGraph(), edges);
saveGraph(graph);
console.log(`observed ${edges.length} edges; learned ${newNodes.length} nodes, ${newEdges.length} edges`);
for (const e of newEdges) console.log('  + ' + e);
