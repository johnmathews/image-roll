/** The arrows in a group of choices: each chooses the next one at once, and goes round at the end. */
const STEPS: Readonly<Record<string, 1 | -1>> = {
  ArrowRight: 1,
  ArrowDown: 1,
  ArrowLeft: -1,
  ArrowUp: -1,
}

/** The place of the choice that a key goes to, or null for a key that is not the group's. */
export function radioStep(event: KeyboardEvent, at: number, of: number): number | null {
  if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return null
  const by = STEPS[event.key]
  if (by === undefined) return null
  // With none chosen the first key goes to the end that it comes from.
  if (at === -1) return by === 1 ? 0 : of - 1
  return (at + by + of) % of
}
