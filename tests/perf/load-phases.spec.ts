import { test } from '@playwright/test';
import { MockServer, StubInterceptor } from '../../mock';
import { median, record } from '../../utils/perf';
import { measurePhases, type PhaseOptions } from '../../utils/phases';
import { routes } from '../../utils/routes';

/**
 * LOAD-PHASE BREAKDOWN (measures, asserts nothing).
 * Where does a cold load on Slow 4G + 4x CPU spend its time: waiting on bytes, on the main bundle, on
 * API data, or on the CPU? Four variants of the planner show which lever moves which phase:
 *   as shipped | promo video lazy | third parties served by the mock server | both
 * The planner is the median of 3 cold loads per variant; the other pages are a single load each.
 */
test.setTimeout(600_000);

test.afterAll(async () => {
  await MockServer.instance().stop();
});

const mocked: PhaseOptions['prepare'] = async (page) => {
  await new StubInterceptor(MockServer.instance()).install(page);
};
const noVideo = (_url: string, type: string) => type === 'media';

const variants: { name: string; opts: Omit<PhaseOptions, 'slow4g'> }[] = [
  { name: 'as shipped', opts: {} },
  { name: 'promo video lazy', opts: { blockWhen: noVideo } },
  { name: 'third parties mocked', opts: { prepare: mocked } },
  { name: 'video lazy + third parties mocked', opts: { blockWhen: noVideo, prepare: mocked } },
];

const medianOf = (runs: Record<string, number | string>[]) => {
  const out: Record<string, number | string> = { ...runs[runs.length - 1] };
  for (const key of Object.keys(out)) {
    if (typeof out[key] === 'number') out[key] = Math.round(median(runs.map((r) => r[key] as number)) * 100) / 100;
  }
  out.runs = runs.length;
  return out;
};

for (const v of variants) {
  test(`phases: Greece trip planner, Slow 4G, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'uses the Chrome DevTools Protocol');
    const runs: Record<string, number | string>[] = [];
    for (let i = 0; i < 3; i++) runs.push(await measurePhases(browser, routes.planner, { ...v.opts, slow4g: true }));
    record(testInfo, `phases: Greece trip planner, ${v.name}`, medianOf(runs));
  });
}

const otherPages = [
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];
for (const p of otherPages) {
  for (const v of [variants[0], variants[3]]) {
    test(`phases: ${p.name}, Slow 4G, ${v.name} @perf`, async ({ browser, browserName }, testInfo) => {
      test.skip(browserName !== 'chromium', 'uses the Chrome DevTools Protocol');
      record(testInfo, `phases: ${p.name}, ${v.name}`, await measurePhases(browser, p.path, { ...v.opts, slow4g: true }));
    });
  }
}
