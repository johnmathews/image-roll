/** What axe finds on a page: the WCAG 2.1 rules, levels A and AA. */
import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'

/** One line per rule that something breaks: empty when the screen is clean. */
export async function violations(page: Page): Promise<string[]> {
  const found = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  return found.violations.map(
    (violation) =>
      `${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(', ')}`,
  )
}
