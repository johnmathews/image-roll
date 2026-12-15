/* The contact sheet for the 261215-current-frame mockup, in the ShotTile and ShotGroup previews'
   markup. CF.sheet(el) draws a live sheet into any element from its data-sheet settings:
   { opt: 'now' | 'A' | 'B' | 'C', set: 'undecided' | 'kept' | 'roll', phone: bool }.
   A click gives a shot focus. With the sheet focused, the keys work as on the contact sheet:
   L H → ← next and previous, J K ↓ ↑ below and above, P keep and move on, U clear and move on.
   The photos are the drawn stand-ins in photos.js. No photograph is loaded. */
window.CF = (() => {
  'use strict'

  // ---- The seeded pencil loop: a copy of project/components/bundle.js ----
  const f = (n) => Number(n.toFixed(1))
  const random = (seed) => () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296
  const through = (p) => {
    let d = `M${f(p[0][0])} ${f(p[0][1])}`
    for (let i = 0; i < p.length - 1; i++) {
      const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c
      d += ` C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`
    }
    return d
  }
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
    return through(points)
  }
  const pencil = (no) => {
    const d = pencilLoop(no * 97)
    return `<svg class="pencil" data-state="keep" viewBox="0 0 312 212" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path class="halo" d="${d}"/><g filter="url(#wax)"><path class="wax" d="${d}"/></g></svg>`
  }

  const GLYPH = {
    kept: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.4 6.4l2.5 2.5 4.7-5.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    undecided: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>',
  }

  // ---- The roll: groups 7 to 10 of 2026-12-11_x100vi_01 ----
  const G7 = { name: 'Group 7', meta: 'Burst · 5 shots · 14:02', shots: [
    { no: 22, file: 'DSCF4127', photo: 'p2', score: 91, rank: '1 of 5', tag: 'pick' },
    { no: 23, file: 'DSCF4128', photo: 'p1', score: 88, rank: '2 of 5' },
    { no: 21, file: 'DSCF4126', photo: 'p3', score: 74, rank: '3 of 5', reasons: 'Subject soft' },
    { no: 24, file: 'DSCF4129', photo: 'p4', score: 41, rank: '4 of 5', reasons: 'Eyes closed' },
    { no: 25, file: 'DSCF4130', photo: 'p5', score: 38, rank: '5 of 5', reasons: 'Eyes closed · Subject soft', tag: 'skip' },
  ] }
  const G8 = { name: 'Group 8', meta: 'Similar · 3 shots · 14:10', shots: [
    { no: 28, file: 'DSCF4133', photo: 'c1', score: 86, rank: '1 of 3', tag: 'pick' },
    { no: 27, file: 'DSCF4132', photo: 'c2', score: 79, rank: '2 of 3' },
    { no: 29, file: 'DSCF4134', photo: 'c3', score: 63, rank: '3 of 3', reasons: 'Flat depth' },
  ] }
  const G9 = { name: 'Group 9', meta: 'Similar · 2 shots · 14:21', shots: [
    { no: 32, file: 'DSCF4137', photo: 's1', score: 84, rank: '1 of 2', tag: 'pick' },
    { no: 33, file: 'DSCF4138', photo: 's2', score: 77, rank: '2 of 2', formats: 'RAW' },
  ] }
  const G10 = { name: 'Group 10', meta: 'Single · 14:30', shots: [
    { no: 34, file: 'DSCF4139', photo: 'c4', score: 70, rank: '' },
  ] }
  const G11 = { name: 'Group 11', meta: 'Similar · 4 shots · 14:34', shots: [
    { no: 35, file: 'DSCF4140', photo: 's3', score: 81, rank: '1 of 4', tag: 'pick' },
    { no: 36, file: 'DSCF4141', photo: 'p3', score: 76, rank: '2 of 4' },
    { no: 37, file: 'DSCF4142', photo: 'c3', score: 69, rank: '3 of 4' },
    { no: 38, file: 'DSCF4143', photo: 'p1', score: 52, rank: '4 of 4', reasons: 'Subject soft' },
  ] }
  // Each set: the groups, the shots kept at the start, and the shot with focus.
  const SETS = {
    undecided: { groups: [G7], kept: [22], current: 23 },
    kept: { groups: [G8, G9], kept: [27, 32], current: 27 },
    phone: { groups: [{ ...G7, shots: G7.shots.slice(0, 4) }], kept: [22], current: 23 },
    roll: { groups: [G7, G8, G9, G10, G11], kept: [22, 27, 32, 36], current: 23 },
  }

  const tile = (s, kept, current) => {
    const state = kept ? 'kept' : 'undecided'
    const tag = s.tag === 'pick' ? '<span class="tag tag-pick at-top label-small">Pick</span>'
      : s.tag === 'skip' ? '<span class="tag at-top code-small">Suggested skip</span>' : ''
    return `<article class="shot${current ? ' is-current' : ''}" data-no="${s.no}" data-state="${state}"${current ? ' aria-current="true"' : ''}>
  <div class="shot-photo"><div class="photo"><svg viewBox="0 0 300 200" aria-hidden="true" focusable="false"><use href="#ph-${s.photo}"/></svg></div>${kept ? pencil(s.no) : ''}${tag}<span class="tag at-bottom code-small">${s.formats || 'RAW+JPG'}</span></div>
  <div class="cap">
    <div class="cap-row"><span class="shot-id code"><span class="shot-no">${s.no}</span><span class="shot-file">${s.file}</span></span><span class="score code"><span class="caption">Score</span>${s.score}</span></div>
    <div class="cap-row"><span class="state ${kept ? 'caption-strong' : 'caption'}" data-state="${state}">${GLYPH[state]}${kept ? 'Kept' : 'Undecided'}</span>${s.rank ? `<span class="rank caption">${s.rank}</span>` : ''}</div>
    ${s.reasons ? `<p class="reasons caption">${s.reasons}</p>` : ''}
  </div>
</article>`
  }
  const group = (g, kept, current) => `<section class="group" style="--n:${g.shots.length}">
<header class="group-head"><h3 class="title-3">${g.name}</h3><span class="group-meta caption">${g.meta}</span></header>
${g.shots.map((s) => tile(s, kept.has(s.no), s.no === current)).join('\n')}
</section>`

  // Draws a live sheet into el. The settings come from the page's own attributes.
  const sheet = (el, o) => {
    const set = SETS[o.set] || SETS.undecided
    const kept = new Set(set.kept)
    let current = set.current
    const order = set.groups.flatMap((g) => g.shots.map((s) => s.no))
    el.classList.add('cf-sheet')
    el.classList.toggle('is-phone', !!o.phone)
    el.dataset.opt = o.opt
    el.tabIndex = 0
    el.setAttribute('role', 'group')
    el.setAttribute('aria-label', 'Contact sheet. L H move along, J K move down and up, P keeps, U clears')
    const draw = () => { el.innerHTML = set.groups.map((g) => group(g, kept, current)).join('\n') }
    const step = (by) => { const i = order.indexOf(current) + by; if (i >= 0 && i < order.length) current = order[i] }
    // J and K: the shot below or above, by where the tiles sit, as the app's rowStep does.
    const row = (dir) => {
      const boxes = [...el.querySelectorAll('.shot')].map((t) => ({ no: Number(t.dataset.no), r: t.getBoundingClientRect() }))
      const from = boxes.find((b) => b.no === current)
      if (!from) return
      const cx = from.r.left + from.r.width / 2
      const next = boxes
        .filter((b) => (dir > 0 ? b.r.top > from.r.bottom - 1 : b.r.bottom < from.r.top + 1))
        .sort((a, b) => Math.abs(a.r.top - from.r.top) - Math.abs(b.r.top - from.r.top)
          || Math.abs(a.r.left + a.r.width / 2 - cx) - Math.abs(b.r.left + b.r.width / 2 - cx))
      const rowTop = next[0] && next[0].r.top
      const best = next.filter((b) => Math.abs(b.r.top - rowTop) < 4)
        .sort((a, b) => Math.abs(a.r.left + a.r.width / 2 - cx) - Math.abs(b.r.left + b.r.width / 2 - cx))[0]
      if (best) current = best.no
    }
    el.addEventListener('keydown', (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
      const act = { l: () => step(1), ArrowRight: () => step(1), h: () => step(-1), ArrowLeft: () => step(-1),
        j: () => row(1), ArrowDown: () => row(1), k: () => row(-1), ArrowUp: () => row(-1),
        p: () => { kept.add(current); step(1) }, u: () => { kept.delete(current); step(1) }, x: () => { kept.delete(current); step(1) } }[k]
      if (!act) return
      e.preventDefault()
      act()
      draw()
    })
    el.addEventListener('click', (e) => {
      const t = e.target.closest('.shot')
      if (!t) return
      current = Number(t.dataset.no)
      draw()
      el.focus({ preventScroll: true })
    })
    draw()
  }

  // The photo stand-ins and the colour-vision filters, once per page.
  if (window.IR_PHOTOS && !document.getElementById('ph-p1')) document.body.insertAdjacentHTML('afterbegin', window.IR_PHOTOS)
  // Machado, Oliveira and Fernandes (2009), severity 1.0, applied in linear RGB.
  document.body.insertAdjacentHTML('afterbegin', `<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>
<filter id="cvd-deut" color-interpolation-filters="linearRGB"><feColorMatrix type="matrix" values="0.367322 0.860646 -0.227968 0 0  0.280085 0.672501 0.047413 0 0  -0.011820 0.042940 0.968881 0 0  0 0 0 1 0"/></filter>
<filter id="cvd-prot" color-interpolation-filters="linearRGB"><feColorMatrix type="matrix" values="0.152286 1.052583 -0.204868 0 0  0.114503 0.786281 0.099216 0 0  -0.003882 -0.048116 1.051998 0 0  0 0 0 1 0"/></filter>
</defs></svg>`)

  const mountAll = (root = document) => { for (const el of root.querySelectorAll('[data-sheet]')) sheet(el, JSON.parse(el.dataset.sheet)) }
  return { sheet, mountAll, SETS }
})()
