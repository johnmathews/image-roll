/* The tones of the 261225-tone-curve mockup: what the sliders, the curve and the black and white
   points do to a picture. One settings object serves a preset and one photo:
     s, c, h       the three sliders, -100 to 100 (ADR-0039's formula)
     pts           the curve's points between its two ends, [tone in, tone out], 0 to 1
     lo, hi        the level of the darkest and the lightest tone, null while they are as they come
     black, white  the share of the photo's pixels that is clipped, in percent, 0 is off
     ev, ct        one photo's exposure and contrast (the Edit view)
   In order: ev and ct, the black and white points, the preset's look, then the table made here.
   No browser is needed above "Pictures", so the maths can be run by node. */
const TN = (() => {
  const N = 1024
  const clamp = (v, a = 0, b = 1) => (v < a ? a : v > b ? b : v)
  const ZERO = Object.freeze({ s: 0, c: 0, h: 0, pts: Object.freeze([]), lo: null, hi: null, black: 0, white: 0, ev: 0, ct: 0 })
  const same = (a, b) => JSON.stringify({ ...ZERO, ...a }) === JSON.stringify({ ...ZERO, ...b })

  // ---- Tables: a tone from 0 to 1 in, a tone out, in 1025 steps ---------------------------------
  const table = (f) => Float32Array.from({ length: N + 1 }, (_, i) => f(i / N))
  const at = (t, x) => { const p = clamp(x) * N; const i = Math.min(N - 1, Math.floor(p)); return t[i] + (t[i + 1] - t[i]) * (p - i) }
  const PLAIN = table((x) => x)

  /* The three sliders, as ADR-0039 has them: 65 steps with straight lines between, never falling. */
  function slide({ s = 0, c = 0, h = 0 }) {
    const bump = (x, m) => Math.exp(-(((x - m) / 0.12) ** 2) / 2)
    let top = 0
    const steps = Array.from({ length: 65 }, (_, i) => {
      const x = i / 64
      let y = x + (0.09 * s * bump(x, 0.24)) / 100 + (0.09 * h * bump(x, 0.78)) / 100
      if (x > 0.2 && x < 0.76) y -= (0.035 * c * Math.sin((2 * Math.PI * (x - 0.2)) / 0.56)) / 100
      return (top = Math.max(top, clamp(y)))
    })
    return table((x) => { const i = Math.min(63, Math.floor(x * 64)); return steps[i] + (steps[i + 1] - steps[i]) * (x * 64 - i) })
  }

  /* A monotone cubic through points sorted by x (Fritsch and Butland): it never overshoots, so
     tones never change places. */
  function through(p) {
    const n = p.length
    const d = []; const w = []
    for (let i = 0; i < n - 1; i++) { w[i] = p[i + 1][0] - p[i][0]; d[i] = (p[i + 1][1] - p[i][1]) / w[i] }
    const m = p.map((_, i) => {
      if (i === 0 || i === n - 1) return 0
      if (d[i - 1] * d[i] <= 0) return 0
      const a = 2 * w[i] + w[i - 1]; const b = w[i] + 2 * w[i - 1]
      return (a + b) / (a / d[i - 1] + b / d[i])
    })
    const end = (h0, h1, d0, d1) => { let v = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1); if (v * d0 <= 0) v = 0; else if (d0 * d1 <= 0 && Math.abs(v) > 3 * Math.abs(d0)) v = 3 * d0; return v }
    if (n === 2) m[0] = m[1] = d[0]
    else { m[0] = end(w[0], w[1], d[0], d[1]); m[n - 1] = end(w[n - 2], w[n - 3], d[n - 2], d[n - 3]) }
    return (x) => {
      if (x <= p[0][0]) return p[0][1]
      if (x >= p[n - 1][0]) return p[n - 1][1]
      let i = 0
      while (x > p[i + 1][0]) i++
      const t = (x - p[i][0]) / w[i]
      return (1 + 2 * t) * (1 - t) ** 2 * p[i][1] + t * (1 - t) ** 2 * w[i] * m[i] + t * t * (3 - 2 * t) * p[i + 1][1] + t * t * (t - 1) * w[i] * m[i + 1]
    }
  }
  /* A curve lies on top of what comes before it: `under` is the table before it. Its two ends are
     the darkest and the lightest tone that `under` gives. */
  function lay(under, { pts = [], lo = null, hi = null }) {
    if (!pts.length && lo === null && hi === null) return under
    const a = under[0]; const b = under[N]
    const f = through([[a, lo ?? a], ...pts.filter(([x]) => x > a + 0.004 && x < b - 0.004), [b, hi ?? b]])
    return under.map((y) => clamp(f(y)))
  }
  /* Where a table reaches a tone: the place of a point on the picture of the curve. */
  function reach(t, y) {
    let i = 0; let j = N
    while (j - i > 1) { const k = (i + j) >> 1; if (t[k] < y) i = k; else j = k }
    return t[j] === t[i] ? j / N : clamp((i + (y - t[i]) / (t[j] - t[i])) / N)
  }
  /* The sliders first, then the points. */
  const curveOf = (set) => lay(slide(set), set)

  if (typeof document === 'undefined') return { ZERO, same, slide, lay, through, reach, curveOf, table, at, N, PLAIN }

  // ---- Pictures --------------------------------------------------------------------------------
  /* The looks of ../261223-preset-comparison/pictures.js, which keeps them to itself. The black and
     white points act before the look, so this file needs the picture without one. */
  const luma = (r, g, b) => 0.3 * r + 0.59 * g + 0.11 * b
  const S = table((v) => v * v * (3 - 2 * v) - v)
  const bend = (v, k) => { v = clamp(v); return v + k * S[(v * N) | 0] }
  const out = [0, 0, 0]
  const put = (r, g, b) => { out[0] = r; out[1] = g; out[2] = b }
  const sat = (r, g, b, k) => { const l = luma(r, g, b); put(l + (r - l) * k, l + (g - l) * k, l + (b - l) * k) }
  const LOOKS = {
    none: put,
    warm: (r, g, b) => { sat(r, g, b, 0.94); put(bend(out[0] * 1.05 + 0.015, 0.35), bend(out[1] + 0.01, 0.35), bend(out[2] * 0.86 + 0.015, 0.35)) },
    mono: (r, g, b) => { const v = bend(0.42 * r + 0.46 * g + 0.12 * b, 0.5) * 0.95 + 0.03; put(v + 0.012, v, v - 0.016) },
    green: (r, g, b) => { const d = 1 - luma(r, g, b); sat(r, g, b, 0.72); put(out[0] * 0.88 + 0.07, out[1] * 0.88 + 0.075 + 0.045 * d, out[2] * 0.84 + 0.07 + 0.01 * d) },
    lamp: (r, g, b) => { const l = luma(r, g, b); sat(r, g, b, 1.05); put(bend(out[0] * 1.06 + 0.02 * l, 0.25) + 0.02, bend(out[1] * 1.02, 0.25) + 0.03, bend(out[2] * 0.94, 0.25) + 0.05 * (1 - l) + 0.02) },
    sky: (r, g, b) => { const m = Math.max(0, b - r); sat(r, g, b, 1.12); put(bend(out[0] - 0.1 * m, 0.3), bend(out[1] - 0.03 * m, 0.3), bend(out[2] + 0.04 * m, 0.3)) },
  }

  /* A photo as image-roll has it before the look. The drawn scenes have large areas of one single
     colour, which no photo has, so each gets a little noise: a share of the pixels then means what
     it says. */
  const bases = new Map()
  function base(job, size) {
    const key = JSON.stringify([job.scene, job.engine, size])
    if (!bases.has(key)) {
      bases.set(key, PX[size]({ ...job, look: 'none' }).then(async (r) => {
        const img = new Image()
        img.src = r.ours
        await img.decode()
        const c = document.createElement('canvas')
        c.width = img.naturalWidth; c.height = img.naturalHeight
        const g = c.getContext('2d', { willReadFrequently: true })
        g.drawImage(img, 0, 0)
        const { data } = g.getImageData(0, 0, c.width, c.height)
        const rgb = new Float32Array(c.width * c.height * 3)
        let n = 7
        const rnd = () => (n = (n * 16807) % 2147483647) / 2147483647
        for (let i = 0, k = 0; k < rgb.length; i += 4) {
          const e = ((rnd() + rnd() + rnd() - 1.5) * 5) / 255
          rgb[k++] = clamp(data[i] / 255 + e); rgb[k++] = clamp(data[i + 1] / 255 + e); rgb[k++] = clamp(data[i + 2] / 255 + e)
        }
        return { w: c.width, h: c.height, rgb }
      }))
    }
    return bases.get(key)
  }

  const light = (set) => { const m = 2 ** (0.6 * (set.ev || 0)); const k = 1 + (set.ct || 0) / 100; return (v) => clamp((v * m - 0.5) * k + 0.5) }
  /* The two levels a share of the photo's pixels gives: the darkest `black` percent lie at or under
     the first. */
  const levels = new WeakMap()
  function clipLevels(pic, set) {
    if (!set.black && !set.white) return [0, 1]
    const key = `${set.ev}/${set.ct}`
    let kept = levels.get(pic)
    if (kept?.key !== key) {
      const f = light(set); const count = new Uint32Array(N + 1); const { rgb } = pic
      for (let i = 0; i < rgb.length; i += 3) count[(luma(f(rgb[i]), f(rgb[i + 1]), f(rgb[i + 2])) * N) | 0]++
      kept = { key, count, all: rgb.length / 3 }
      levels.set(pic, kept)
    }
    const { count, all } = kept
    let lo = 0; let hi = N
    if (set.black) for (let sum = count[0]; sum < (all * set.black) / 100; sum += count[lo]) lo++
    if (set.white) for (let sum = count[N]; sum < (all * set.white) / 100; sum += count[hi]) hi--
    return hi - lo < 0.1 * N ? [0, 1] : [lo / N, hi / N]
  }

  const BINS = 64
  /* Draws one picture into a canvas and says what it holds: how many pixels each of 64 tones has,
     and how many are clipped. `show` is 'photo', 'grey' (the clipped tones alone, as pure black and
     pure white on a grey picture) or 'over' (stripes over the photo). Without a canvas it counts. */
  function render(pic, look, set, t, { canvas = null, show = 'photo', step = 1 } = {}) {
    const { w, h, rgb } = pic
    const f = light(set)
    const [L0, L1] = clipLevels(pic, set)
    const k = 1 / (L1 - L0)
    const paint = LOOKS[look]
    // A curve that is flat at an end clips too: every tone up to `flat0` has become the darkest.
    let flat0 = 0; let flat1 = N
    while (flat0 < N && t[flat0 + 1] <= t[0] + 0.0005) flat0++
    while (flat1 > 0 && t[flat1 - 1] >= t[N] - 0.0005) flat1--
    flat0 = flat0 > 6 ? flat0 / N : -1; flat1 = flat1 < N - 6 ? flat1 / N : 2
    const bins = new Uint32Array(BINS)
    let cut0 = 0; let cut1 = 0; let all = 0
    const g = canvas && canvas.getContext('2d')
    if (canvas && (canvas.width !== w || canvas.height !== h)) { canvas.width = w; canvas.height = h }
    const image = canvas && g.createImageData(w, h)
    const wide = Math.max(3, Math.round(w / 160))
    for (let y = 0; y < h; y += step) {
      for (let x = 0; x < w; x += step) {
        const i = (y * w + x) * 3
        const r = f(rgb[i]); const gr = f(rgb[i + 1]); const b = f(rgb[i + 2])
        const l = luma(r, gr, b)
        paint(clamp((r - L0) * k), clamp((gr - L0) * k), clamp((b - L0) * k))
        const p = clamp(out[0]); const q = clamp(out[1]); const u = clamp(out[2])
        const m = luma(p, q, u)
        const isCut0 = l <= 0.002 || (set.black > 0 && l * N < L0 * N + 1) || m <= flat0
        const isCut1 = !isCut0 && (l >= 0.998 || (set.white > 0 && l * N >= L1 * N) || m >= flat1)
        const R = t[(p * N) | 0]; const G = t[(q * N) | 0]; const B = t[(u * N) | 0]
        const done = luma(R, G, B)
        bins[Math.min(BINS - 1, (done * BINS) | 0)]++
        all++
        if (isCut0) cut0++; else if (isCut1) cut1++
        if (!image) continue
        const o = (y * w + x) * 4
        const cut = isCut0 || isCut1
        if (show === 'grey') image.data[o] = image.data[o + 1] = image.data[o + 2] = isCut0 ? 0 : isCut1 ? 255 : GREY[0] + (GREY[1] - GREY[0]) * done
        else if (show === 'over' && cut) image.data[o] = image.data[o + 1] = image.data[o + 2] = ((isCut0 ? x + y : x - y + h) / wide) % 2 < 1 ? 0 : 255
        else { image.data[o] = R * 255; image.data[o + 1] = G * 255; image.data[o + 2] = B * 255 }
        image.data[o + 3] = 255
      }
    }
    if (image) g.putImageData(image, 0, 0)
    return { bins, cut0, cut1, all, levels: [L0, L1] }
  }
  /* The grey picture's two ends. Pure black and pure white hold 3:1 against both. */
  const GREY = [100, 140]
  const sum = (list) => list.reduce((a, b) => ({ bins: a.bins.map((v, i) => v + b.bins[i]), cut0: a.cut0 + b.cut0, cut1: a.cut1 + b.cut1, all: a.all + b.all }))
  return { ZERO, same, slide, lay, through, reach, curveOf, table, at, N, PLAIN, base, render, sum, BINS, GREY }
})()
if (typeof module !== 'undefined') module.exports = TN
