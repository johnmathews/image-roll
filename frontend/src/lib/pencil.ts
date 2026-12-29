/**
 * The seeded grease-pencil marks: a loop round a kept shot, a cross through a rejected one.
 *
 * A port of `brand/design-system/project/components/bundle.js`, which is the source of the rule.
 * `src/__tests__/pencil.spec.ts` runs that file and compares every path, so the two cannot
 * drift. Paths are drawn in a 312 by 212 box that is stretched over the photo plus 5px on every
 * side (`components/PencilMark/README.md`).
 */

type Point = readonly [number, number]

/** The drawing box every path is written in. */
export const PENCIL_BOX = { width: 312, height: 212 } as const

/** The id of the one SVG filter that roughens every mark's wax stroke (PencilFilter.vue). */
export const WAX_FILTER = 'wax'

/** The seed for a shot's mark: the number printed under the photo, times 97. */
export const pencilSeed = (shotNumber: number): number => shotNumber * 97

const fixed = (n: number): number => Number(n.toFixed(1))

/** A linear congruential generator. The same seed always gives the same sequence. */
function random(seed: number): () => number {
  let state = seed
  return () => (state = (state * 1664525 + 1013904223) % 4294967296) / 4294967296
}

function at(points: readonly Point[], index: number): Point {
  const point = points[index]
  if (point === undefined) throw new RangeError(`no point at ${index}`)
  return point
}

/** A smooth curve through a list of points, as an SVG path. */
function through(points: readonly Point[]): string {
  const first = at(points, 0)
  let d = `M${fixed(first[0])} ${fixed(first[1])}`
  for (let i = 0; i < points.length - 1; i++) {
    const b = at(points, i)
    const c = at(points, i + 1)
    const a = points[i - 1] ?? b
    const e = points[i + 2] ?? c
    d +=
      ` C${fixed(b[0] + (c[0] - a[0]) / 6)} ${fixed(b[1] + (c[1] - a[1]) / 6)}` +
      ` ${fixed(c[0] - (e[0] - b[0]) / 6)} ${fixed(c[1] - (e[1] - b[1]) / 6)}` +
      ` ${fixed(c[0])} ${fixed(c[1])}`
  }
  return d
}

/** Kept: one loop that overshoots its start, a little squarer than an ellipse. */
export function pencilLoop(seed: number): string[] {
  const r = random(seed)
  const start = -2.7 + r() * 0.7
  const turns = Math.PI * 2 + 0.5 + r() * 0.45
  const phase = r() * 6
  const lean = (r() - 0.5) * 0.05
  const squash = 0.46 + r() * 0.08
  const points: Point[] = []
  for (let i = 0; i <= 52; i++) {
    const t = i / 52
    const a = start + turns * t
    const grow =
      0.93 + 0.085 * t + 0.016 * Math.sin(a * 2 + phase) + 0.008 * Math.sin(a * 5 + phase * 2)
    const c = Math.cos(a)
    const s = Math.sin(a)
    const x = 151 * grow * Math.sign(c) * Math.abs(c) ** squash
    const y = 101 * grow * Math.sign(s) * Math.abs(s) ** squash
    points.push([156 + x - y * lean, 106 + y + x * lean])
  }
  return [through(points)]
}

/** Rejected: two strokes, corner to corner, each a little off. */
export function pencilCross(seed: number): string[] {
  const r = random(seed)
  const j = (): number => (r() - 0.5) * 14
  const stroke = (x1: number, y1: number, x2: number, y2: number): string =>
    through(
      [0, 0.33, 0.66, 1].map((t): Point => [
        x1 + (x2 - x1) * t + j() * 0.5,
        y1 + (y2 - y1) * t + j() * 0.5,
      ]),
    )
  // The order of the calls to j() is the design system's: the four corners first, then the
  // wobble along the stroke. JavaScript evaluates arguments left to right, as bundle.js relies on.
  return [
    stroke(30 + j(), 24 + j(), 284 + j(), 190 + j()),
    stroke(282 + j(), 26 + j(), 34 + j(), 188 + j()),
  ]
}
