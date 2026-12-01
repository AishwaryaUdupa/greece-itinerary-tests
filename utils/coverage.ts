/**
 * Turns Chrome's raw JS coverage into something a developer can act on.
 *
 * V8 reports nested ranges: a function that ran, containing blocks that never did.
 * We keep the result as a sorted list of merged "never ran" intervals (compact, and
 * cheap to query) and a de-duplicated list of whole functions that never ran, each
 * with its size and a source preview. That is the worklist for code-splitting or
 * removal: "this 41 KB function at offset 812,004 is shipped but never called".
 */
export type CovRange = { startOffset: number; endOffset: number; count: number };
export type CovFunction = { functionName: string; isBlockCoverage?: boolean; ranges: CovRange[] };
export type Interval = [start: number, end: number];

/** Merged, sorted [start, end) intervals of source that never executed. Innermost range wins. */
export function unusedIntervals(total: number, functions: CovFunction[]): Interval[] {
  if (total === 0) return [];
  const ranges = functions.flatMap((f) => f.ranges).sort((a, b) => b.endOffset - b.startOffset - (a.endOffset - a.startOffset));
  const ran = new Uint8Array(total); // 0 = never ran; widest ranges applied first, narrower ones override
  for (const r of ranges) ran.fill(r.count > 0 ? 1 : 0, r.startOffset, Math.min(r.endOffset, total));
  const out: Interval[] = [];
  let start = -1;
  for (let i = 0; i <= total; i++) {
    const unused = i < total && ran[i] === 0;
    if (unused && start < 0) start = i;
    if (!unused && start >= 0) {
      out.push([start, i]);
      start = -1;
    }
  }
  return out;
}

export const intervalBytes = (intervals: Interval[]): number => intervals.reduce((a, [s, e]) => a + (e - s), 0);

export type DeadFunction = { name: string; bytes: number; offset: number; preview: string };

/**
 * Whole functions that were never called, largest first. A function nested inside a bigger
 * dead function is not listed again (removing the outer one removes it).
 */
export function deadFunctions(source: string, functions: CovFunction[], topN = 8, minBytes = 2048): DeadFunction[] {
  const dead = functions
    .filter((f) => f.ranges.length > 0 && f.ranges[0].count === 0)
    .map((f) => ({ name: f.functionName || '(anonymous)', start: f.ranges[0].startOffset, end: f.ranges[0].endOffset }))
    .filter((f) => f.end - f.start >= minBytes)
    .sort((a, b) => b.end - b.start - (a.end - a.start));
  const kept: typeof dead = [];
  for (const f of dead) {
    if (kept.some((k) => f.start >= k.start && f.end <= k.end)) continue;
    kept.push(f);
    if (kept.length === topN) break;
  }
  return kept.map((f) => ({
    name: f.name,
    bytes: f.end - f.start,
    offset: f.start,
    preview: source.slice(f.start, f.start + 80).replace(/\s+/g, ' '),
  }));
}
