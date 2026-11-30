import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../../fixtures';
import { routes } from '../../utils/routes';

/**
 * Accessibility is both a legal exposure and a reach multiplier for a trip
 * planner (older travellers, screen-reader users). One axe scan per key page
 * is the cheapest way to catch the regressions that matter.
 *
 * Policy: CRITICAL violations fail the test. SERIOUS ones are reported as
 * annotations so they stay visible without making a third-party site's
 * backlog block every build. Tighten this as the backlog shrinks.
 */
const pages = [
  { name: 'Greece trip planner', path: routes.planner },
  { name: 'Greece guides list', path: routes.guides },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary },
];

for (const p of pages) {
  test(`${p.name} has no critical accessibility violations @a11y`, async ({ page, guidesPage }, testInfo) => {
    await page.goto(p.path);
    if (p.path === routes.guides) await guidesPage.dismissLanguagePrompt();
    await page.waitForLoadState('load');

    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    const critical = violations.filter((v) => v.impact === 'critical');
    const serious = violations.filter((v) => v.impact === 'serious');

    for (const v of serious) {
      testInfo.annotations.push({ type: 'a11y-serious', description: `${v.id} (${v.nodes.length} nodes): ${v.help}` });
    }
    expect(
      critical.map((v) => `${v.id} (${v.nodes.length} nodes): ${v.help}`),
      'critical accessibility violations',
    ).toEqual([]);
  });
}
