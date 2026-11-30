import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../../fixtures';
import { routes } from '../../utils/routes';

/**
 * Accessibility is both a legal exposure and a reach multiplier for a trip
 * planner (older travellers, screen-reader users). One axe scan per key page
 * is the cheapest way to catch the regressions that matter.
 *
 * Policy (a ratchet): a CRITICAL rule not in the page's known baseline fails
 * the test, so regressions are caught the day they ship. Baseline rules and
 * SERIOUS violations are reported as annotations, so the backlog stays visible
 * without turning every build red. When the site fixes a baseline rule, delete
 * it here and the page is protected against it coming back.
 */
const pages = [
  { name: 'Greece trip planner', path: routes.planner, knownCritical: ['button-name'] },
  { name: 'Greece guides list', path: routes.guides, knownCritical: ['button-name', 'image-alt'] },
  { name: '7-day Greece itinerary', path: routes.sevenDayItinerary, knownCritical: ['aria-allowed-attr', 'button-name', 'label'] },
];

for (const p of pages) {
  test(`${p.name} has no critical accessibility violations @a11y`, async ({ page, guidesPage }, testInfo) => {
    await page.goto(p.path);
    if (p.path === routes.guides) await guidesPage.dismissLanguagePrompt();
    await page.waitForLoadState('load');

    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    const critical = violations.filter((v) => v.impact === 'critical');
    const serious = violations.filter((v) => v.impact === 'serious');

    for (const v of critical.filter((c) => p.knownCritical.includes(c.id))) {
      testInfo.annotations.push({ type: 'a11y-known-critical', description: `${v.id} (${v.nodes.length} nodes): ${v.help}` });
    }
    for (const v of serious) {
      testInfo.annotations.push({ type: 'a11y-serious', description: `${v.id} (${v.nodes.length} nodes): ${v.help}` });
    }
    expect(
      critical.filter((v) => !p.knownCritical.includes(v.id)).map((v) => `${v.id} (${v.nodes.length} nodes): ${v.help}`),
      'NEW critical accessibility violations (not in the known baseline)',
    ).toEqual([]);
  });
}
