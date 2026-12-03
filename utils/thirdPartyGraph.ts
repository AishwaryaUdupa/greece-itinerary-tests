import fs from 'fs';
import path from 'path';

/**
 * THIRD-PARTY GRAPH: each host is a node, stored as a hashmap key; its value is the adjacency list of
 * hosts it requests. Special nodes: `$document` (the page HTML) and `$site-script` (a script served from
 * the site's own domain). The map only grows: a host or edge not seen before is LEARNED, never a failure.
 */
export type Graph = Record<string, string[]>;
export type Edge = { from: string; to: string };
export type GraphFile = { version: 1; updated: string; nodes: Graph };

export const GRAPH_FILE = path.join('data', 'third-party-graph.json');
export const DOCUMENT = '$document';
export const SITE_SCRIPT = '$site-script';

/** Map the labels written by measurePhases onto stable node names; drop self-loops and unknowns. */
export function normalizeEdge(e: Edge): Edge | null {
  const label = (s: string) => (s === 'page HTML' ? DOCUMENT : /^site:/.test(s) ? SITE_SCRIPT : s);
  const from = label(e.from);
  const to = label(e.to);
  if (!from || !to || from === to) return null;
  return { from, to };
}

export function loadGraph(file = GRAPH_FILE): Graph {
  try {
    const parsed = JSON.parse(fs.readFileSync(file, 'utf8')) as GraphFile;
    return parsed.nodes ?? {};
  } catch {
    return {}; // first run: start empty and learn everything
  }
}

export function saveGraph(graph: Graph, file = GRAPH_FILE): void {
  const nodes: Graph = {};
  for (const k of Object.keys(graph).sort()) nodes[k] = [...new Set(graph[k])].sort();
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const body: GraphFile = { version: 1, updated: new Date().toISOString().slice(0, 10), nodes };
  fs.writeFileSync(file, JSON.stringify(body, null, 2) + '\n');
}

/** Everything reachable from `root` (root included), by depth-first traversal. Cycles are safe. */
export function closure(graph: Graph, root: string): string[] {
  const seen = new Set<string>();
  const stack = [root];
  while (stack.length) {
    const n = stack.pop()!;
    if (seen.has(n)) continue;
    seen.add(n);
    for (const child of graph[n] ?? []) if (!seen.has(child)) stack.push(child);
  }
  return [...seen];
}

/** Union of closures: what stubbing all of these roots also silences. */
export function closureOf(graph: Graph, roots: string[]): string[] {
  return [...new Set(roots.flatMap((r) => closure(graph, r)))];
}

/** Hosts reachable from `$document` that are not in `covered`: what would still load. */
export function stillLoading(graph: Graph, covered: string[]): string[] {
  const cov = new Set(covered);
  return closure(graph, DOCUMENT).filter((n) => n !== DOCUMENT && !cov.has(n));
}

/** Merge observed edges into the graph. Returns the new graph plus what was learned. Never throws. */
export function learn(graph: Graph, observed: Edge[]): { graph: Graph; newNodes: string[]; newEdges: string[] } {
  const next: Graph = Object.fromEntries(Object.entries(graph).map(([k, v]) => [k, [...v]]));
  const newNodes: string[] = [];
  const newEdges: string[] = [];
  const ensure = (n: string) => {
    if (!next[n]) {
      next[n] = [];
      newNodes.push(n);
    }
  };
  for (const raw of observed) {
    const e = normalizeEdge(raw);
    if (!e) continue;
    ensure(e.from);
    ensure(e.to);
    if (!next[e.from].includes(e.to)) {
      next[e.from].push(e.to);
      newEdges.push(`${e.from} > ${e.to}`);
    }
  }
  return { graph: next, newNodes, newEdges };
}

/** Hosts the mock layer stubs today; their subtrees need no separate rule. */
export const stubbedRoots = ['js.stripe.com', 'cdn.lr-ingest.io', 'www.googletagmanager.com', 'cdn.amplitude.com'];
