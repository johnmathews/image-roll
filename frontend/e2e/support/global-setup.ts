/**
 * Runs once before a Playwright run: builds the demo dataset every test's demo is a copy of
 * (demo.ts) and names it in the environment the workers inherit. The function it returns runs
 * once after the run and deletes that dataset.
 */
import { buildTemplate, removeDataset, TEMPLATE_ENV } from './demo.ts'

export default async function globalSetup(): Promise<() => Promise<void>> {
  const template = await buildTemplate()
  process.env[TEMPLATE_ENV] = template
  return () => removeDataset(template)
}
