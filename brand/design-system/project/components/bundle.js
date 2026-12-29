/* image-roll previews are plain HTML and CSS. This file holds the one drawing rule the app must
   reproduce exactly: the seeded pencil marks. A mark's path comes from a number, so a shot's
   mark is the same on every load and no two shots share one. The app passes the number printed
   under the photo, times 97, as the seed. Paths are drawn in a 312 by 212 box that is stretched
   to the photo's box plus 5px on every side (see components/PencilMark/README.md). */
window.ImageRoll = (() => {
  'use strict'
  const f = (n) => Number(n.toFixed(1))
  const random = (seed) => () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296
  // A smooth curve through a list of points, as an SVG path.
  const through = (p) => {
    let d = `M${f(p[0][0])} ${f(p[0][1])}`
    for (let i = 0; i < p.length - 1; i++) {
      const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c
      d += ` C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`
    }
    return d
  }
  // Kept: one loop that overshoots its start, a little squarer than an ellipse.
  const pencilLoop = (seed) => {
    const r = random(seed)
    const start = -2.7 + r() * 0.7, turns = Math.PI * 2 + 0.5 + r() * 0.45, phase = r() * 6
    const lean = (r() - 0.5) * 0.05, squash = 0.46 + r() * 0.08
    const points = []
    for (let i = 0; i <= 52; i++) {
      const t = i / 52, a = start + turns * t
      const grow = 0.93 + 0.085 * t + 0.016 * Math.sin(a * 2 + phase) + 0.008 * Math.sin(a * 5 + phase * 2)
      const c = Math.cos(a), s = Math.sin(a)
      const x = 151 * grow * Math.sign(c) * Math.abs(c) ** squash, y = 101 * grow * Math.sign(s) * Math.abs(s) ** squash
      points.push([156 + x - y * lean, 106 + y + x * lean])
    }
    return [through(points)]
  }
  // Rejected: two strokes, corner to corner, each a little off.
  const pencilCross = (seed) => {
    const r = random(seed)
    const j = () => (r() - 0.5) * 14
    const stroke = (x1, y1, x2, y2) => through([0, 0.33, 0.66, 1].map((t) => [x1 + (x2 - x1) * t + j() * 0.5, y1 + (y2 - y1) * t + j() * 0.5]))
    return [stroke(30 + j(), 24 + j(), 284 + j(), 190 + j()), stroke(282 + j(), 26 + j(), 34 + j(), 188 + j())]
  }
  return { pencilLoop, pencilCross }
})()
