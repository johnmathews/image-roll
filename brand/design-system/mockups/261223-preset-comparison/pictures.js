/* The pictures of the 261223-preset-comparison mockup, and the measure of how far two of them are
   apart. No photograph is loaded: six scenes are the drawn stand-ins of ../shared/photos.js, nine
   are drawn here. Each is painted once, then changed twice: as "Lightroom" (the look, plus what a
   LUT cannot see) and as "image-roll" (a slightly different RAW rendering, then the look). Every
   score on the page is CIEDE2000 measured between those two, never typed in. */
window.PX = (() => {
  // ---- Scenes ----------------------------------------------------------------------------------
  const rnd = (s) => () => (s = (s * 16807) % 2147483647) / 2147483647
  const many = (n, seed, f) => { const r = rnd(seed); return Array.from({ length: n }, (_, i) => f(r, i)).join('') }
  const pick = (r, list) => list[Math.floor(r() * list.length)]
  const grad = (id, stops, dir = 'x1="0" y1="0" x2="0" y2="1"') => `<linearGradient id="${id}" ${dir}>${stops.map(([o, c]) => `<stop offset="${o}" stop-color="${c}"/>`).join('')}</linearGradient>`
  const blur = (id, d) => `<filter id="${id}" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="${d}"/></filter>`

  const DRAWN = {
    leaves: () => `<defs>${grad('a', [[0, '#33502a'], [1, '#121f12']])}${blur('b', 3)}</defs><rect width="300" height="200" fill="url(#a)"/>
      <g filter="url(#b)">${many(40, 7, (r) => `<ellipse cx="${r() * 300}" cy="${r() * 200}" rx="26" ry="11" fill="${pick(r, ['#2c4a22', '#1d3418', '#3f6a2c'])}" transform="rotate(${r() * 180} ${r() * 300} ${r() * 200})"/>`)}</g>
      ${many(70, 21, (r) => { const x = r() * 300; const y = r() * 200; const c = pick(r, ['#4f8a34', '#6ba343', '#3c6f2a', '#8dbb55', '#2f5a25']); return `<g transform="translate(${x} ${y}) rotate(${r() * 360}) scale(${0.7 + r() * 0.9})"><path d="M0 0C8 -11 24 -11 34 0C24 11 8 11 0 0Z" fill="${c}"/><path d="M1 0H32" stroke="#d3e59a" stroke-opacity=".5" stroke-width=".7"/></g>` })}`,
    lamp: () => `<defs>${grad('a', [[0, '#1b1210'], [1, '#33211a']])}<radialGradient id="g"><stop offset="0" stop-color="#ffd58a" stop-opacity=".95"/><stop offset=".3" stop-color="#f0a04a" stop-opacity=".55"/><stop offset="1" stop-color="#a24d18" stop-opacity="0"/></radialGradient></defs>
      <rect width="300" height="200" fill="url(#a)"/><rect y="150" width="300" height="50" fill="#2a1711"/><circle cx="196" cy="88" r="118" fill="url(#g)"/>
      <path d="M172 104L182 62H212L222 104Z" fill="#ffdf9e"/><rect x="194" y="104" width="5" height="44" fill="#4a2f1c"/><ellipse cx="197" cy="150" rx="22" ry="4" fill="#6b4122"/>
      <rect x="40" y="52" width="62" height="46" fill="#5b3420"/><rect x="45" y="57" width="52" height="36" fill="#7c5a3b"/><path d="M45 93L62 72L76 84L86 76L97 93Z" fill="#3b2c24"/>
      <rect x="84" y="128" width="46" height="8" fill="#7f2f22"/><rect x="88" y="136" width="42" height="7" fill="#355045"/><rect x="82" y="143" width="50" height="7" fill="#a8752f"/>`,
    fruit: () => `<defs>${grad('a', [[0, '#3b2a1c'], [1, '#6a4a2c']])}</defs><rect width="300" height="200" fill="url(#a)"/>
      ${[['#c8231d', '#e2483a'], ['#e8871e', '#f4a53c'], ['#e9c52b', '#f6de62'], ['#5c9a2e', '#86bf4a']].map((c, k) => `<g transform="translate(${(k % 2) * 150} ${Math.floor(k / 2) * 100})"><rect x="3" y="3" width="144" height="94" fill="#7c5732"/><rect x="8" y="8" width="134" height="84" fill="#2a1b10"/>${many(20, 31 + k, (r, i) => { const x = 21 + (i % 5) * 27 + r() * 4; const y = 20 + Math.floor(i / 5) * 19 + r() * 4; return `<circle cx="${x}" cy="${y}" r="13" fill="${c[0]}"/><circle cx="${x - 3}" cy="${y - 4}" r="6" fill="${c[1]}"/><circle cx="${x - 5}" cy="${y - 6}" r="1.8" fill="#fff" fill-opacity=".7"/>` })}</g>`).join('')}`,
    neon: () => `<defs>${grad('a', [[0, '#0a0d1c'], [1, '#141a30']])}${blur('b', 5)}</defs><rect width="300" height="200" fill="url(#a)"/>
      <rect x="0" y="20" width="92" height="130" fill="#10152a"/><rect x="104" y="0" width="86" height="150" fill="#0d1122"/><rect x="204" y="34" width="96" height="116" fill="#12182e"/>
      ${many(26, 9, (r) => `<rect x="${Math.floor(r() * 28) * 10 + 6}" y="${Math.floor(r() * 9) * 14 + 24}" width="6" height="8" fill="${pick(r, ['#c9a45a', '#33405f', '#7b6a48', '#26304c'])}"/>`)}
      ${[[22, 44, 14, 70, '#ff2f7d'], [120, 30, 54, 16, '#20d3ee'], [222, 62, 60, 20, '#ff5a2a'], [128, 66, 12, 56, '#8a4bff'], [240, 98, 34, 14, '#34e08a']].map(([x, y, w, h, c]) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}" filter="url(#b)" opacity=".8"/><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}"/><rect x="${x + 3}" y="${y + 3}" width="${w - 6}" height="${h - 6}" fill="#fff" fill-opacity=".35"/><rect x="${x}" y="156" width="${w}" height="38" fill="${c}" filter="url(#b)" opacity=".5"/>`).join('')}
      <rect y="150" width="300" height="2" fill="#232b47"/>`,
    snow: () => `<defs>${grad('a', [[0, '#b9cbdc'], [1, '#e9eef2']])}${grad('s', [[0, '#f7f8f8'], [1, '#d5dee8']])}</defs><rect width="300" height="200" fill="url(#a)"/><path d="M0 112Q80 84 160 108T300 96V200H0Z" fill="#dbe4ec"/><path d="M0 136Q110 108 210 132T300 126V200H0Z" fill="url(#s)"/>
      ${[[34, 122, 1], [58, 126, 0.8], [246, 124, 1.15], [274, 128, 0.85], [222, 128, 0.7]].map(([x, y, s]) => `<g transform="translate(${x} ${y}) scale(${s})"><path d="M0 -52L14 -22H7L18 0H-18L-7 -22H-14Z" fill="#2d4038"/><rect x="-2" y="0" width="4" height="7" fill="#3a2b22"/></g>`).join('')}
      <circle cx="146" cy="126" r="5" fill="#23202a"/><path d="M139 132H153L155 154H137Z" fill="#b3382c"/><path d="M139 154L138 170M152 154L154 170" stroke="#23202a" stroke-width="4"/>`,
    flowers: () => `<defs>${grad('a', [[0, '#5c93c9'], [1, '#c4dcea']])}${grad('f', [[0, '#7ca14a'], [1, '#365a24']])}</defs><rect width="300" height="200" fill="url(#a)"/><path d="M0 92Q150 74 300 90V200H0Z" fill="url(#f)"/>
      ${many(64, 5, (r) => { const y = 96 + r() * 100; const s = (y - 80) / 60; const c = pick(r, ['#d8321f', '#e4472c', '#c62a1c', '#f0c33a']); const x = r() * 300; return `<path d="M${x} ${y}V${y + 16 * s}" stroke="#4a7030" stroke-width="${0.8 * s}"/><circle cx="${x}" cy="${y}" r="${4.4 * s}" fill="${c}"/><circle cx="${x}" cy="${y}" r="${1.4 * s}" fill="#241612"/>` })}`,
    door: () => `<defs>${grad('a', [[0, '#2f6fa8'], [1, '#24598c']])}</defs><rect width="300" height="200" fill="url(#a)"/><path d="M0 0H300V34L0 92Z" fill="#fff" fill-opacity=".12"/><rect y="172" width="300" height="28" fill="#b9a68c"/>
      <rect x="112" y="40" width="76" height="132" fill="#e9e2d2"/><rect x="118" y="46" width="64" height="126" fill="#c9622b"/>${[[124, 54], [152, 54], [124, 112], [152, 112]].map(([x, y]) => `<rect x="${x}" y="${y}" width="24" height="50" fill="#a94d1f"/>`).join('')}<circle cx="176" cy="112" r="2.6" fill="#f0d27a"/>
      <path d="M222 172L228 142H256L262 172Z" fill="#b5532f"/>${many(16, 13, (r) => `<path d="M242 144Q${222 + r() * 40} ${100 + r() * 20} ${212 + r() * 62} ${92 + r() * 34}" stroke="${pick(r, ['#4c8a3c', '#74a850', '#2f6230'])}" stroke-width="4" fill="none" stroke-linecap="round"/>`)}<rect x="40" y="62" width="38" height="50" fill="#e9e2d2"/><rect x="44" y="66" width="30" height="42" fill="#1f3346"/>`,
    wood: () => `<defs>${grad('a', [[0, '#d5dfa2'], [0.55, '#8ea761'], [1, '#4d5a2c']])}${blur('b', 2.4)}</defs><rect width="300" height="200" fill="url(#a)"/><g filter="url(#b)" opacity=".6">${many(14, 3, (r) => `<rect x="${r() * 300}" y="0" width="${4 + r() * 6}" height="140" fill="#6d7a4b"/>`)}</g>
      <path d="M126 200Q150 160 144 134H158Q170 160 214 200Z" fill="#b39a6d"/>${[[18, 20], [66, 14], [206, 13], [246, 22], [284, 15]].map(([x, w]) => `<path d="M${x} 0H${x + w}L${x + w + 4} 188H${x - 4}Z" fill="#33291d"/><path d="M${x + w - 4} 0H${x + w}L${x + w + 4} 188H${x + w - 2}Z" fill="#6a5636"/>`).join('')}
      ${many(60, 17, (r) => `<ellipse cx="${r() * 300}" cy="${r() * 56}" rx="${6 + r() * 12}" ry="5" fill="${pick(r, ['#7c9a42', '#a7bf5e', '#59772f', '#c9d680'])}" fill-opacity=".85"/>`)}${many(40, 19, (r) => `<path d="M${r() * 300} 200q-3 -14 2 -${12 + r() * 16}" stroke="${pick(r, ['#5a7a30', '#7d9a45'])}" stroke-width="2" fill="none"/>`)}`,
    grey: () => `<defs>${grad('a', [[0, '#9ea2a4'], [1, '#c3c4c2']])}</defs><rect width="300" height="200" fill="url(#a)"/><path d="M0 200V70L90 40V200Z" fill="#7c7f80"/><path d="M90 40L210 66V200H90Z" fill="#a7a8a5"/><path d="M210 66L300 48V200H210Z" fill="#8b8d8c"/>
      ${many(24, 23, (r, i) => `<rect x="${102 + (i % 6) * 17}" y="${70 + Math.floor(i / 6) * 28}" width="10" height="18" fill="${pick(r, ['#4c5458', '#5d666a', '#3c4246'])}"/>`)}<rect y="184" width="300" height="16" fill="#5a5b59"/><circle cx="60" cy="158" r="4" fill="#2a2a2c"/><path d="M55 163H65L67 184H53Z" fill="#7a2f2a"/>`,
  }

  let holder = null
  function markup(id, w, h) {
    if (DRAWN[id]) return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 300 200">${DRAWN[id]()}</svg>`
    if (!holder) { holder = document.createElement('div'); holder.innerHTML = window.IR_PHOTOS }
    const x = new XMLSerializer()
    const kids = (n) => [...n.childNodes].map((c) => x.serializeToString(c)).join('')
    const sym = holder.querySelector(`#ph-${id}`)
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="${sym.getAttribute('viewBox')}" preserveAspectRatio="xMidYMid slice"><defs>${kids(holder.querySelector('defs'))}</defs>${kids(sym)}</svg>`
  }

  const rasters = new Map()
  function raster(id, w) {
    const key = `${id}@${w}`
    if (!rasters.has(key)) {
      rasters.set(key, new Promise((done, failed) => {
        const h = Math.round((w * 2) / 3)
        const img = new Image()
        img.onload = () => {
          const c = document.createElement('canvas')
          c.width = w; c.height = h
          const g = c.getContext('2d', { willReadFrequently: true })
          g.drawImage(img, 0, 0, w, h)
          done(g.getImageData(0, 0, w, h))
        }
        img.onerror = () => failed(new Error(`the scene ${id} did not draw`))
        img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(markup(id, w, h))}`
      }))
    }
    return rasters.get(key)
  }

  // ---- Looks -----------------------------------------------------------------------------------
  const clamp = (v) => (v < 0 ? 0 : v > 1 ? 1 : v)
  const luma = (c) => 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
  const sat = (c, k) => { const l = luma(c); return [l + (c[0] - l) * k, l + (c[1] - l) * k, l + (c[2] - l) * k] }
  const curve = (v, k) => { v = clamp(v); return v + k * (v * v * (3 - 2 * v) - v) }

  const LOOKS = {
    none: (c) => c,
    warm: (c) => { const s = sat(c, 0.94); return [curve(s[0] * 1.05 + 0.015, 0.35), curve(s[1] * 1.0 + 0.01, 0.35), curve(s[2] * 0.86 + 0.015, 0.35)] },
    mono: (c) => { const v = curve(0.42 * c[0] + 0.46 * c[1] + 0.12 * c[2], 0.5) * 0.95 + 0.03; return [v + 0.012, v, v - 0.016] },
    green: (c) => { const s = sat(c, 0.72); const d = 1 - luma(c); return [s[0] * 0.88 + 0.07, s[1] * 0.88 + 0.075 + 0.045 * d, s[2] * 0.84 + 0.07 + 0.01 * d] },
    lamp: (c) => { const s = sat(c, 1.05); const l = luma(c); return [curve(s[0] * 1.06 + 0.02 * l, 0.25) + 0.02, curve(s[1] * 1.02, 0.25) + 0.03, curve(s[2] * 0.94, 0.25) + 0.05 * (1 - l) + 0.02] },
    sky: (c) => { const s = sat(c, 1.12); const b = Math.max(0, c[2] - c[0]); return [curve(s[0] - 0.1 * b, 0.3), curve(s[1] - 0.03 * b, 0.3), curve(s[2] + 0.04 * b, 0.3)] },
  }
  /* image-roll's own RAW rendering beside Lightroom's: strong colours come out a little stronger. */
  const engine = (c, e) => {
    const s = Math.max(...c) - Math.min(...c)
    const l = luma(c)
    const k = 1 + e * 0.16 * s
    const lift = -0.008 * e * (1 - l)
    return [l + (c[0] - l) * k + lift, l + (c[1] - l) * k + lift, (l + (c[2] - l) * k) * (1 - 0.012 * e) + lift]
  }
  /* What Lightroom does that the chart cannot show: Shadows, which look at the photo around a
     point, and a camera profile, which moves skin and other oranges. */
  const unseen = (c, x) => {
    const l = luma(c)
    const lift = x.shadows * Math.max(0, 0.42 - l) / 0.42
    const w = Math.max(0, c[0] - c[2])
    return [c[0] + lift - x.profile * w, c[1] + lift + 0.35 * x.profile * w, c[2] + lift + 0.5 * x.profile * w]
  }

  function paint(src, job) {
    const n = src.data.length
    const A = new ImageData(src.width, src.height)
    const B = new ImageData(src.width, src.height)
    const look = LOOKS[job.look]
    const x = { shadows: job.shadows || 0, profile: job.profile || 0 }
    for (let i = 0; i < n; i += 4) {
      const c = [src.data[i] / 255, src.data[i + 1] / 255, src.data[i + 2] / 255]
      const a = look(unseen(c, x))
      const b = look(engine(c, job.engine))
      for (let k = 0; k < 3; k++) { A.data[i + k] = clamp(a[k]) * 255; B.data[i + k] = clamp(b[k]) * 255 }
      A.data[i + 3] = B.data[i + 3] = 255
    }
    return [A, B]
  }

  // ---- CIEDE2000 (Sharma, Wu and Dalal, 2005) ---------------------------------------------------
  const LIN = Array.from({ length: 256 }, (_, i) => { const v = i / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 })
  const f = (t) => (t > 216 / 24389 ? Math.cbrt(t) : (t * (24389 / 27) + 16) / 116)
  function lab(r, g, b) {
    const R = LIN[r]; const G = LIN[g]; const B = LIN[b]
    const x = f((0.4124564 * R + 0.3575761 * G + 0.1804375 * B) / 0.95047)
    const y = f(0.2126729 * R + 0.7151522 * G + 0.072175 * B)
    const z = f((0.0193339 * R + 0.119192 * G + 0.9503041 * B) / 1.08883)
    return [116 * y - 16, 500 * (x - y), 200 * (y - z)]
  }
  const D = Math.PI / 180
  function de00([L1, a1, b1], [L2, a2, b2]) {
    const Cm7 = ((Math.hypot(a1, b1) + Math.hypot(a2, b2)) / 2) ** 7
    const G = 0.5 * (1 - Math.sqrt(Cm7 / (Cm7 + 6103515625)))
    const A1 = a1 * (1 + G); const A2 = a2 * (1 + G)
    const C1 = Math.hypot(A1, b1); const C2 = Math.hypot(A2, b2)
    const h = (b, a) => (a === 0 && b === 0 ? 0 : (Math.atan2(b, a) / D + 360) % 360)
    const h1 = h(b1, A1); const h2 = h(b2, A2)
    let dh = C1 * C2 === 0 ? 0 : h2 - h1
    if (dh > 180) dh -= 360; else if (dh < -180) dh += 360
    const dH = 2 * Math.sqrt(C1 * C2) * Math.sin((dh / 2) * D)
    const Lm = (L1 + L2) / 2; const Cm = (C1 + C2) / 2
    let hm = h1 + h2
    if (C1 * C2 !== 0) hm = Math.abs(h1 - h2) <= 180 ? hm / 2 : hm < 360 ? (hm + 360) / 2 : (hm - 360) / 2
    const T = 1 - 0.17 * Math.cos((hm - 30) * D) + 0.24 * Math.cos(2 * hm * D) + 0.32 * Math.cos((3 * hm + 6) * D) - 0.2 * Math.cos((4 * hm - 63) * D)
    const SL = 1 + (0.015 * (Lm - 50) ** 2) / Math.sqrt(20 + (Lm - 50) ** 2)
    const SC = 1 + 0.045 * Cm; const SH = 1 + 0.015 * Cm * T
    const RT = -Math.sin(60 * Math.exp(-(((hm - 275) / 25) ** 2)) * D) * 2 * Math.sqrt(Cm ** 7 / (Cm ** 7 + 6103515625))
    const l = (L2 - L1) / SL; const c = (C2 - C1) / SC; const H = dH / SH
    return Math.sqrt(l * l + c * c + H * H + RT * c * H)
  }

  // ---- What a pair says ------------------------------------------------------------------------
  const FAMILIES = [
    ['dark', 'Dark parts'], ['light', 'Light parts'], ['grey', 'Greys'], ['red', 'Reds, oranges and skin'],
    ['yellow', 'Yellows'], ['green', 'Greens'], ['blue', 'Blues'], ['pink', 'Violets and pinks'],
  ]
  function family([L, a, b]) {
    if (L < 24) return 'dark'
    if (L > 88) return 'light'
    if (Math.hypot(a, b) < 9) return 'grey'
    const h = (Math.atan2(b, a) / D + 360) % 360
    if (h < 68 || h >= 350) return 'red'
    if (h < 105) return 'yellow'
    if (h < 190) return 'green'
    if (h < 292) return 'blue'
    return 'pink'
  }
  const quantile = (sorted, q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))]

  function measure(A, B, step = 2) {
    const { width, height } = A
    const all = []
    const fams = new Map()
    const block = 24 // a spot, in measured points
    const bw = Math.ceil(width / step / block); const bh = Math.ceil(height / step / block)
    const sums = new Float64Array(bw * bh); const counts = new Float64Array(bw * bh)
    for (let y = 0; y < height; y += step) {
      for (let x = 0; x < width; x += step) {
        const i = (y * width + x) * 4
        const p = lab(A.data[i], A.data[i + 1], A.data[i + 2])
        const q = lab(B.data[i], B.data[i + 1], B.data[i + 2])
        const d = de00(p, q)
        all.push(d)
        const k = family(p)
        if (!fams.has(k)) fams.set(k, { ds: [], dL: 0, da: 0, db: 0 })
        const e = fams.get(k)
        e.ds.push(d); e.dL += q[0] - p[0]; e.da += q[1] - p[1]; e.db += q[2] - p[2]
        const at = Math.floor(y / step / block) * bw + Math.floor(x / step / block)
        sums[at] += d; counts[at] += 1
      }
    }
    const n = all.length
    all.sort((a, b) => a - b)
    let worst = 0
    sums.forEach((s, i) => { if (counts[i] > block * block * 0.6 && s / counts[i] > sums[worst] / counts[worst]) worst = i })
    const families = FAMILIES.filter(([k]) => fams.has(k) && fams.get(k).ds.length > n * 0.04).map(([k, name]) => {
      const e = fams.get(k)
      const m = e.ds.length
      e.ds.sort((a, b) => a - b)
      const ways = [
        [Math.abs(e.dL / m), e.dL > 0 ? 'lighter' : 'darker'], [Math.abs(e.da / m), e.da > 0 ? 'redder' : 'greener'],
        [Math.abs(e.db / m), e.db > 0 ? 'yellower' : 'bluer'],
      ].sort((a, b) => b[0] - a[0])
      return { k, name, share: m / n, median: quantile(e.ds, 0.5), way: ways[0][0] >= 0.8 ? ways[0][1] : null }
    }).sort((a, b) => b.median - a.median)
    const share = (lo, hi) => all.filter((d) => d > lo && d <= hi).length / n
    return {
      median: quantile(all, 0.5), p95: quantile(all, 0.95), families,
      shares: { same: share(-1, 2), seen: share(2, 5), off: share(5, 1e9) },
      spot: { x: ((worst % bw) + 0.5) * block * step / width, y: (Math.floor(worst / bw) + 0.5) * block * step / height },
    }
  }

  const url = (image, type = 'image/jpeg') => {
    const c = document.createElement('canvas')
    c.width = image.width; c.height = image.height
    c.getContext('2d').putImageData(image, 0, 0)
    return c.toDataURL(type, 0.93)
  }
  /* Where the two differ, as two stencils the page fills with its own colours: 2 to 5, and over 5. */
  function stencils(A, B) {
    const { width: w, height: h } = A
    const d = new Float32Array(w * h)
    for (let i = 0; i < d.length; i++) {
      const k = i * 4
      d[i] = de00(lab(A.data[k], A.data[k + 1], A.data[k + 2]), lab(B.data[k], B.data[k + 1], B.data[k + 2]))
    }
    const seen = new ImageData(w, h); const off = new ImageData(w, h)
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        // The mean of the 5 by 5 points round this one, so the map shows areas and not grain.
        let sum = 0; let n = 0
        for (let v = Math.max(0, y - 2); v <= Math.min(h - 1, y + 2); v++) for (let u = Math.max(0, x - 2); u <= Math.min(w - 1, x + 2); u++) { sum += d[v * w + u]; n++ }
        const m = sum / n
        if (m > 5) off.data[(y * w + x) * 4 + 3] = 255
        else if (m > 2) seen.data[(y * w + x) * 4 + 3] = 255
      }
    }
    return { seen: url(seen, 'image/png'), off: url(off, 'image/png') }
  }

  const rounded = (v) => Math.round(v * 10) / 10
  async function small(job) {
    const src = await raster(job.scene, 480)
    const [A, B] = paint(src, job)
    const m = measure(A, B)
    // The page shows one decimal, so the limits are held against that decimal.
    m.median = rounded(m.median); m.p95 = rounded(m.p95)
    return { lightroom: url(A), ours: url(B), m }
  }
  const larges = new Map()
  function large(job) {
    const key = JSON.stringify(job)
    if (!larges.has(key)) {
      larges.set(key, (async () => {
        const [A, B] = paint(await raster(job.scene, 960), job)
        const [a, b] = paint(await raster(job.scene, 480), job)
        return { lightroom: url(A), ours: url(B), ...stencils(a, b) }
      })())
    }
    return larges.get(key)
  }
  return { small, large, de00, lab }
})()
