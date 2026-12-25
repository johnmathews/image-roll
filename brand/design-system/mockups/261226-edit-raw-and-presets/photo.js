/* What an edit does to a drawn stand-in, for the 261226-edit-raw-and-presets mockup: the looks of a
   photo's files and of the presets, the tones, the black and white points of ADR-0042, and the
   shape (crop, straighten, perspective). No photograph is loaded, and every look is made up.
   Order: exposure and contrast, the look, the points, the preset's sliders and curve, then this
   photo's own sliders and curve. */
window.PH = (() => {
  const { N, at, table, slide, lay, curveOf } = TN
  const clamp = (v, a = 0, b = 1) => (v < a ? a : v > b ? b : v)

  // `taken` is how a photo leans: the scene is drawn as a camera held that way would see it.
  const PHOTOS = {
    DSCF4112: { no: 24, scene: 'c1', alt: 'A lighthouse at dusk', shown: 'JPG', raw: 'RAF', presets: true, w: 7728, h: 5152 },
    DSCF4116: { no: 25, scene: 's1', alt: 'A street in hard sun', shown: 'JPG', raw: 'RAF', presets: true, w: 7728, h: 5152, taken: { st: 2.6, v: 46, hz: 0 } },
    IMG_0127: { no: 31, scene: 'p1', alt: 'A portrait by a window', shown: 'HEIC', raw: null, presets: false, w: 4032, h: 3024 },
    DSC_0412: { no: 12, scene: 'snow', alt: 'Snow', shown: 'JPG', raw: 'NEF', presets: false, camera: 'NIKON D3500', w: 6000, h: 4000 },
  }

  // ---- Looks -----------------------------------------------------------------------------------
  const PLAIN = { sat: 1, r: 1, g: 1, b: 1, lift: 0, k: 0 }
  const FILES = {
    jpg: { sat: 0.8, r: 1.04, g: 1, b: 0.9, lift: -0.005, k: 0.85, sb: 0.035 }, // the camera's film look
    std: { sat: 1.06, r: 1, g: 1, b: 1, lift: 0, k: 0.12 }, // the render with the fit to Lightroom's default look
    plain: { sat: 0.84, r: 0.7, g: 0.7, b: 0.71, lift: 0.025, k: -0.25 }, // the render as it comes
    cam: { sat: 0.83, r: 1.03, g: 1, b: 0.91, lift: 0, k: 0.76, sb: 0.03 }, // 6C: a fit to the camera's JPG
  }
  const none = { s: 0, c: 0, h: 0, pts: [], lo: null, hi: null, black: 0, white: 0 }
  const preset = (id, name, look, set) => ({ id, name, look: { ...PLAIN, ...look }, set: { ...none, ...set } })
  const PRESETS = [
    preset('warm', 'Warm evening', { sat: 0.95, r: 1.08, g: 1.01, b: 0.84, lift: 0.015, k: 0.35 }, { s: 15, c: 20, h: -20, lo: 30 / 255, hi: 236 / 255, black: 20 }),
    preset('mono', 'Soft mono', { mono: [0.42, 0.46, 0.12], lift: 0.02, k: 0.45 }, { s: 15, h: -20 }),
    preset('green', 'Faded green', { sat: 0.7, r: 0.86, g: 0.93, b: 0.84, lift: 0.075, sg: 0.045 }, {}),
    preset('lamp', 'Low lamp', { sat: 1.05, r: 1.08, g: 1.0, b: 0.86, lift: 0.02, k: 0.25, sb: 0.05 }, { s: -20 }),
    preset('sky', 'Clean sky', { sat: 1.22, r: 0.96, g: 1.01, b: 1.08, k: 0.3 }, { white: 30 }),
    preset('p6', 'Hard mono', { mono: [0.6, 0.35, 0.05], lift: -0.02, k: 1.3 }, {}),
    preset('p7', 'Pale morning', { sat: 0.75, r: 1.0, g: 1.0, b: 1.04, lift: 0.09, k: -0.25 }, {}),
    preset('p8', 'Old print', { sat: 0.6, r: 1.05, g: 0.97, b: 0.78, lift: 0.06, k: 0.1 }, {}),
    preset('p9', 'Deep sea', { sat: 0.95, r: 0.84, g: 0.98, b: 1.08, lift: -0.01, k: 0.5 }, {}),
    preset('p10', 'Rose dusk', { sat: 1.0, r: 1.08, g: 0.92, b: 1.0, lift: 0.03, k: 0.2 }, {}),
    preset('p11', 'Dry grass', { sat: 0.82, r: 1.04, g: 1.03, b: 0.74, lift: 0.03, k: 0.3 }, {}),
    preset('p12', 'Night bus', { sat: 0.9, r: 0.88, g: 1.0, b: 0.98, lift: -0.02, k: 0.8, sb: 0.04 }, {}),
    preset('p13', 'Silver', { mono: [0.25, 0.55, 0.2], lift: 0.07, k: -0.1 }, {}),
    preset('p14', 'Bold colour', { sat: 1.5, k: 0.45 }, {}),
    preset('p15', 'Quiet room', { sat: 0.65, r: 0.97, g: 0.97, b: 0.95, lift: 0.03, k: 0.2 }, {}),
  ]
  const presetOf = (id) => PRESETS.find((p) => p.id === id) || null

  // ---- Shape: a point of the photo to its place, both with the centre at 0 and the height 1 -----
  const mul = (a, b) => { const o = []; for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) o[i * 3 + j] = a[i * 3] * b[j] + a[i * 3 + 1] * b[3 + j] + a[i * 3 + 2] * b[6 + j]; return o }
  const inv = ([a, b, c, d, e, f, g, h, i]) => { const A = e * i - f * h; const B = f * g - d * i; const C = d * h - e * g; const D = a * A + b * B + c * C; return [A, c * h - b * i, b * f - c * e, B, a * i - c * g, c * d - a * f, C, b * g - a * h, a * e - b * d].map((v) => v / D) }
  const ap = (m, [x, y]) => { const w = m[6] * x + m[7] * y + m[8]; return [(m[0] * x + m[1] * y + m[2]) / w, (m[3] * x + m[4] * y + m[5]) / w, w] }
  /* Straighten turns the photo clockwise, then the perspective widens its top or its right side. */
  const shapeOf = ({ st = 0, v = 0, hz = 0 }) => { const a = (st * Math.PI) / 180; return mul([1, 0, 0, 0, 1, 0, (-0.35 * hz) / 100, (0.55 * v) / 100, 1], [Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a), 0, 0, 0, 1]) }
  const isPlain = (g) => !g.st && !g.v && !g.hz
  const frac = (R, [x, y]) => [x / R + 0.5, y + 0.5]
  const unit = (R, [x, y]) => [(x - 0.5) * R, y - 0.5]
  const quad = (g, R) => { const m = shapeOf(g); return [[-R / 2, -0.5], [R / 2, -0.5], [R / 2, 0.5], [-R / 2, 0.5]].map((p) => frac(R, ap(m, p))) }
  function holds(g, R) {
    const m = inv(shapeOf(g))
    const has = (p) => { const [x, y, w] = ap(m, unit(R, p)); return w > 0 && Math.abs(x) <= R / 2 + 1e-6 && Math.abs(y) <= 0.5 + 1e-6 }
    return (c) => has([c.x, c.y]) && has([c.x + c.w, c.y]) && has([c.x, c.y + c.h]) && has([c.x + c.w, c.y + c.h])
  }
  /* The largest crop of the asked shape, near the asked place, with no empty corner in it. */
  function inside(c, g, R) {
    const ok = holds(g, R)
    if (ok(c)) return c
    const cx = c.x + c.w / 2; const cy = c.y + c.h / 2
    let best = null
    for (let t = 0; t <= 1; t += 0.05) {
      const x = cx + (0.5 - cx) * t; const y = cy + (0.5 - cy) * t
      const make = (k) => ({ x: x - (c.w * k) / 2, y: y - (c.h * k) / 2, w: c.w * k, h: c.h * k })
      let lo = 0; let hi = 1
      for (let i = 0; i < 22; i++) { const k = (lo + hi) / 2; if (ok(make(k))) lo = k; else hi = k }
      if (!best || lo > best.k * 1.02) best = { k: lo, c: make(lo) }
    }
    return best.c
  }
  /* The matrix that puts a canvas of R*S by S pixels in its place, as CSS takes it. */
  function css(g, R, S) {
    const A = [S, 0, (R * S) / 2, 0, S, S / 2, 0, 0, 1]
    const m = mul(mul(A, shapeOf(g)), inv(A)); const k = m[8]
    const [a, b, c, d, e, f, p, q] = m.map((v) => v / k)
    return `matrix3d(${[a, d, 0, p, b, e, 0, q, 0, 0, 1, 0, c, f, 0, 1].map((v) => Number(v.toPrecision(9))).join(',')})`
  }
  /* 3B: the shape that makes drawn lines level or upright. A line has two ends in the photo as taken. */
  function solve(lines, R) {
    if (!lines.length) return { st: 0, v: 0, hz: 0 }
    const list = lines.map(([a, b]) => ({ a: unit(R, a), b: unit(R, b) }))
    for (const l of list) l.up = Math.abs(l.b[1] - l.a[1]) > Math.abs(l.b[0] - l.a[0])
    const ups = list.filter((l) => l.up).length; const flats = list.length - ups
    const off = (g) => { const m = shapeOf(g); let s = 0; for (const l of list) { const p = ap(m, l.a); const q = ap(m, l.b); const dx = q[0] - p[0]; const dy = q[1] - p[1]; s += Math.atan(l.up ? dx / dy : dy / dx) ** 2 } return s + 1e-9 * (g.v ** 2 + g.hz ** 2) }
    let best = { st: 0, v: 0, hz: 0 }; let span = { st: 15, v: ups > 1 ? 100 : 0, hz: flats > 1 ? 100 : 0 }
    for (let round = 0; round < 9; round++) {
      const from = best; let low = off(best)
      for (let i = -5; i <= 5; i++) for (let j = -5; j <= 5; j++) for (let k = -5; k <= 5; k++) {
        if ((!span.v && j) || (!span.hz && k)) continue
        const g = { st: clamp(from.st + (i / 5) * span.st, -15, 15), v: clamp(from.v + (j / 5) * span.v, -100, 100), hz: clamp(from.hz + (k / 5) * span.hz, -100, 100) }
        const o = off(g); if (o < low) { low = o; best = g }
      }
      span = { st: span.st / 2.6, v: span.v / 2.6, hz: span.hz / 2.6 }
    }
    return { st: Math.round(best.st * 10) / 10, v: Math.round(best.v), hz: Math.round(best.hz) }
  }

  // ---- Pictures --------------------------------------------------------------------------------
  const bases = new Map()
  function base(file, size) {
    const key = `${file}@${size}`
    if (!bases.has(key)) bases.set(key, (async () => {
      const p = PHOTOS[file]; const R = p.w / p.h
      if (size === 'thumb') { const s = await base(file, 'small'); const w = Math.floor(s.w / 4); const h = Math.floor(s.h / 4); const rgb = new Float32Array(w * h * 3); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) for (let k = 0; k < 3; k++) { let v = 0; for (let j = 0; j < 4; j++) for (let i = 0; i < 4; i++) v += s.rgb[((y * 4 + j) * s.w + x * 4 + i) * 3 + k]; rgb[(y * w + x) * 3 + k] = v / 16 } return { w, h, rgb } }
      const src = await TN.base({ scene: p.scene, engine: 0, shadows: 0, profile: 0 }, size)
      const w = Math.round(src.h * R); if (w === src.w && !p.taken) return src
      const h = src.h; const rgb = new Float32Array(w * h * 3)
      const m = shapeOf(p.taken || {}); let zoom = 1
      for (const [x, y] of quad(p.taken || {}, R)) zoom = Math.min(zoom, 0.5 / Math.abs(x - 0.5), 0.5 / Math.abs(y - 0.5))
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const [u, v] = ap(m, unit(R, [(x + 0.5) / w, (y + 0.5) / h]))
        const X = clamp(u * zoom * h + src.w / 2 - 0.5, 0, src.w - 1.001); const Y = clamp((v * zoom + 0.5) * h - 0.5, 0, h - 1.001)
        const i = X | 0; const j = Y | 0; const a = X - i; const b = Y - j; const o = (j * src.w + i) * 3; const q = o + src.w * 3
        for (let k = 0; k < 3; k++) rgb[(y * w + x) * 3 + k] = (src.rgb[o + k] * (1 - a) + src.rgb[o + 3 + k] * a) * (1 - b) + (src.rgb[q + k] * (1 - a) + src.rgb[q + 3 + k] * a) * b
      }
      return { w, h, rgb }
    })())
    return bases.get(key)
  }

  const S = table((v) => v * v * (3 - 2 * v) - v)
  const bend = (v, k) => { v = clamp(v); return clamp(v + k * S[(v * N) | 0]) }
  const kept = new WeakMap()
  /* The picture with its look, before the points: kept, so that a curve follows a finger. */
  function looked(pic, look, ev, ct) {
    const key = JSON.stringify([look, ev, ct])
    const old = kept.get(pic) || []
    const hit = old.find((o) => o.key === key)
    if (hit) return hit
    const { rgb } = pic; const out = new Float32Array(rgb.length)
    const L = { ...PLAIN, ...look }; const m = 2 ** (0.6 * (ev / 10)); const c = 1 + ct / 100
    const f = (v) => clamp((v * m - 0.5) * c + 0.5)
    const count = new Uint32Array(256)
    for (let i = 0; i < rgb.length; i += 3) {
      let r = f(rgb[i]); let g = f(rgb[i + 1]); let b = f(rgb[i + 2])
      const l = 0.3 * r + 0.59 * g + 0.11 * b; const d = 1 - l
      if (L.mono) r = g = b = L.mono[0] * r + L.mono[1] * g + L.mono[2] * b
      else { r = l + (r - l) * L.sat; g = l + (g - l) * L.sat; b = l + (b - l) * L.sat }
      out[i] = r = bend(r * L.r + L.lift, L.k); out[i + 1] = g = bend(g * L.g + L.lift + (L.sg || 0) * d, L.k); out[i + 2] = b = bend(b * L.b + L.lift + (L.sb || 0) * d, L.k)
      count[Math.round((0.2126 * r + 0.7152 * g + 0.0722 * b) * 255)]++
    }
    const least = rgb.length / 3 / 1000
    let a = 0; let z = 255
    for (let sum = count[0]; sum < least; sum += count[a]) a++
    for (let sum = count[255]; sum < least; sum += count[z]) z--
    const made = { key, rgb: out, a: a / 255, z: z / 255 }
    kept.set(pic, [made, ...old].slice(0, 3))
    return made
  }

  /* how: { look, ev, ct, from: the preset's own look, own: this photo's sliders and curve, black, white }
     Draws into a canvas, and says what the picture holds, as curve.js takes it. */
  function render(pic, how, { canvas = null, clip = false, step = 1 } = {}) {
    const from = { ...none, ...how.from }; const own = { ...none, ...how.own }
    const { rgb, a, z } = looked(pic, how.look, how.ev || 0, how.ct || 0)
    const lo = (a * (how.black || 0)) / 100; const hi = 1 - ((1 - z) * (how.white || 0)) / 100
    const bent = slide(own); const all = lay(curveOf(from).map((y) => at(bent, y)), own)
    const t = table((x) => at(all, hi > lo ? clamp((x - lo) / (hi - lo)) : x))
    const low = t[0] + 0.002; const high = t[N] - 0.002
    const { w, h } = pic
    const g = canvas && canvas.getContext('2d')
    if (canvas && (canvas.width !== w || canvas.height !== h)) { canvas.width = w; canvas.height = h }
    const image = canvas && g.createImageData(w, h)
    const bins = new Uint32Array(64); let cut0 = 0; let cut1 = 0; let n = 0
    for (let y = 0; y < h; y += step) for (let x = 0; x < w; x += step) {
      const i = (y * w + x) * 3
      const R = t[(rgb[i] * N) | 0]; const G = t[(rgb[i + 1] * N) | 0]; const B = t[(rgb[i + 2] * N) | 0]
      const l = 0.2126 * R + 0.7152 * G + 0.0722 * B
      const black = R <= low && G <= low && B <= low; const white = !black && (R >= high || G >= high || B >= high)
      bins[Math.min(63, (l * 64) | 0)]++; n++
      if (black) cut0++; else if (white) cut1++
      if (!image) continue
      const o = (y * w + x) * 4
      if (clip) image.data[o] = image.data[o + 1] = image.data[o + 2] = black ? 0 : white ? 255 : 100 + 40 * l
      else { image.data[o] = R * 255; image.data[o + 1] = G * 255; image.data[o + 2] = B * 255 }
      image.data[o + 3] = 255
    }
    if (image) g.putImageData(image, 0, 0)
    return { bins, cut0, cut1, all: n }
  }
  return { PHOTOS, FILES, PRESETS, presetOf, NONE: none, base, render, quad, holds, inside, css, solve, isPlain, unit, frac, inv, ap, shapeOf, clamp }
})()
