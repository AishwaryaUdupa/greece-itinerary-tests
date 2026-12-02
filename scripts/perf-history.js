// Appends the metrics of a finished CI run to data/perf-history.jsonl.
//   node scripts/perf-history.js ingest <runId>      (needs the gh CLI; reads the run's log)
//   node scripts/perf-history.js show                (summary of what is stored)
const fs = require('fs');
const { execFileSync } = require('child_process');
const FILE = 'data/perf-history.jsonl';
const repo = process.env.GITHUB_REPOSITORY || 'AishwaryaUdupa/greece-itinerary-tests';
const read = () => (fs.existsSync(FILE) ? fs.readFileSync(FILE, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)) : []);
const [cmd, arg] = process.argv.slice(2);

if (cmd === 'show') {
  const rows = read();
  const by = {};
  for (const r of rows) (by[r.scenario] ||= new Set()).add(r.runId);
  console.log(`${rows.length} rows, ${new Set(rows.map((r) => r.runId)).size} runs`);
  for (const [s, ids] of Object.entries(by)) console.log(`  ${s}: ${ids.size} runs`);
} else if (cmd === 'ingest' && arg) {
  const meta = JSON.parse(execFileSync('gh', ['api', `repos/${repo}/actions/runs/${arg}`], { encoding: 'utf8' }));
  const log = execFileSync('gh', ['run', 'view', arg, '--log', '--repo', repo], { encoding: 'utf8', maxBuffer: 1 << 28 });
  const have = new Set(read().map((r) => `${r.runId}|${r.scenario}`));
  let added = 0;
  const out = [];
  for (const line of log.split('\n')) {
    const i = line.indexOf('PERF {');
    if (i < 0) continue;
    let row;
    try { row = JSON.parse(line.slice(i + 5)); } catch { continue; }
    if (have.has(`${meta.id}|${row.scenario}`)) continue;
    // keep numbers and short labels; drop long free text (request lists) to keep the file small
    for (const k of Object.keys(row)) if (typeof row[k] === 'string' && row[k].length > 120) delete row[k];
    out.push(JSON.stringify({ runId: meta.id, ts: meta.created_at, sha: String(meta.head_sha).slice(0, 7), ...row }));
    have.add(`${meta.id}|${row.scenario}`);
    added++;
  }
  if (out.length) fs.appendFileSync(FILE, out.join('\n') + '\n');
  console.log(`run ${meta.id}: ${added} rows added`);
} else {
  console.log('usage: perf-history.js ingest <runId> | show');
  process.exit(1);
}
