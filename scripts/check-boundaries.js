// Enforces which agent may touch which layer. Run in CI before any tests.
const fs = require('fs');
const path = require('path');

const rules = [
  { dir: 'tests/ui', owner: 'ui-test-agent', forbid: [[/\{[^}]*\brequest\b[^}]*\}\s*\)?\s*=>/, 'UI tests must not use the `request` fixture (that is the API layer)'], [/utils\/(perf|api)/, 'UI tests must not import perf or api helpers']] },
  { dir: 'tests/api', owner: 'api-test-agent', forbid: [[/\{[^}]*\b(page|browser|context)\b[^}]*\}\s*\)?\s*=>/, 'API tests must not use browser fixtures'], [/(pages|fixtures)\//, 'API tests must not import page objects or UI fixtures'], [/utils\/perf/, 'API tests must not import perf helpers']] },
  { dir: 'mock', owner: 'api-test-agent (shared mock layer)', forbid: [[/(tests|pages|fixtures)\//, 'The mock layer must not depend on tests, page objects or fixtures; they depend on it'], [/utils\/perf/, 'The mock layer must not import perf helpers']] },
  { dir: 'tests/perf', owner: 'perf-test-agent', forbid: [[/utils\/api/, 'Perf tests must not import API helpers'], [/click\(/, 'Perf tests measure, they do not drive journeys (single-action timing lives in a helper)']] },
];

const walk = (d) => (fs.existsSync(d) ? fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)])) : []);
let bad = 0;
for (const r of rules) {
  for (const f of walk(r.dir).filter((x) => x.endsWith('.ts'))) {
    const src = fs.readFileSync(f, 'utf8');
    for (const [re, msg] of r.forbid) {
      if (re.test(src)) { console.error(`BOUNDARY: ${f} (${r.owner}): ${msg}`); bad++; }
    }
  }
}
if (bad) process.exit(1);
console.log('Agent boundaries OK');
