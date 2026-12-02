import fs from 'fs';

/**
 * Rolling baselines from past CI runs. A fixed budget goes stale; the recent history of the same
 * measurement says what "normal" is and how much it normally moves. Owned by the perf agent.
 * The history is data/perf-history.jsonl (one JSON row per scenario per CI run), filled by
 * scripts/perf-history.js. When there are too few samples the caller falls back to its fixed budget.
 */
export type HistoryRow = { runId?: number; ts?: string; build?: string; scenario: string; [k: string]: unknown };

export function readHistory(file = 'data/perf-history.jsonl'): HistoryRow[] {
  try {
    return fs
      .readFileSync(file, 'utf8')
      .split('\n')
      .filter(Boolean)
      .map((l) => JSON.parse(l) as HistoryRow);
  } catch {
    return [];
  }
}

/** The most recent `window` numeric values of one field for one scenario, oldest first. */
export function samples(rows: HistoryRow[], scenario: string, field: string, window = 10): number[] {
  return rows
    .filter((r) => r.scenario === scenario && typeof r[field] === 'number')
    .sort((a, b) => String(a.ts ?? '').localeCompare(String(b.ts ?? '')))
    .slice(-window)
    .map((r) => r[field] as number);
}

const med = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

export type Baseline = { n: number; median: number; mad: number; threshold: number | null };

/**
 * threshold = median + the larger of (pct of the median) and (madK x the scaled median absolute
 * deviation), so a quiet metric gets a tight limit and a noisy one a wider limit. null when there
 * are fewer than minSamples values.
 */
export function baseline(values: number[], opts: { minSamples?: number; pct?: number; madK?: number } = {}): Baseline {
  const { minSamples = 5, pct = 0.15, madK = 3 } = opts;
  if (values.length === 0) return { n: 0, median: 0, mad: 0, threshold: null };
  const m = med(values);
  const mad = 1.4826 * med(values.map((v) => Math.abs(v - m)));
  const threshold = values.length >= minSamples ? m + Math.max(m * pct, madK * mad) : null;
  return { n: values.length, median: m, mad, threshold };
}
