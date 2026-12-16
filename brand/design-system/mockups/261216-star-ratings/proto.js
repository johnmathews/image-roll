/* The screens for the 261216-star-ratings mockup, in the components' previews' markup:
   the contact sheet (ShotTile, ShotGroup), the PhoneActionBar, the ShotDetail, the LargeView,
   the ShortcutBar and the ShortcutSheet. Every screen is live.
   Keys, with a screen focused: L H → ← move, J K ↓ ↑ the row below and above (the sheet),
   P keep, U or X clear the keep (and its stars), 1 to 5 set stars (and keep), 0 clear the stars
   (the keep stays), Z undo. A tap or click works as on the app.
   The photos are the drawn stand-ins in photos.js. No photograph is loaded. */
window.SR = (() => {
  'use strict'

  // The page's switch for question 4: does a star key move on, as P does?
  const settings = { moveOn: true }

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

  // ---- Stars ----
  // The star glyph: five points in a 12px box, as the system's other glyphs.
  const STAR = (() => {
    const pts = []
    for (let i = 0; i < 10; i++) {
      const r = i % 2 ? 2.45 : 5.7, a = -Math.PI / 2 + (i * Math.PI) / 5
      pts.push(`${f(6 + Math.cos(a) * r)} ${f(6.45 + Math.sin(a) * r)}`)
    }
    return `M${pts.join(' L')} Z`
  })()
  const starSvg = (filled) => `<svg class="star${filled ? '' : ' is-empty'}" viewBox="0 0 12 12" aria-hidden="true" focusable="false"><path d="${STAR}"/></svg>`
  const starWord = (n) => (n === 1 ? '1 star' : `${n} stars`)
  // How a rating is drawn (question 2): 1 filled stars, as many as the rating; 2 five places, the
  // rating filled; 3 one star and the figure. Nothing for an unrated keeper, except in 2.
  const starsShown = (n, glyph) => {
    if (glyph === '2') return `<span class="stars" role="img" aria-label="${n ? starWord(n) : 'No stars'}">${[1, 2, 3, 4, 5].map((i) => starSvg(i <= n)).join('')}</span>`
    if (!n) return ''
    if (glyph === '3') return `<span class="stars" role="img" aria-label="${starWord(n)}">${starSvg(true)}<span class="code stars-n">${n}</span></span>`
    return `<span class="stars" role="img" aria-label="${starWord(n)}">${starSvg(true).repeat(n)}</span>`
  }
  // Option C: stars drawn by hand in grease pencil, one stroke each, seeded by the shot's number.
  const pencilStars = (no, n) => {
    if (!n) return ''
    const r = random(no * 131 + 7)
    const W = 21
    let d = ''
    for (let i = 0; i < n; i++) {
      const cx = 10 + i * W, cy = 10.5, R = 9
      const rot = -Math.PI / 2 + (r() - 0.5) * 0.3
      const pts = []
      for (let k = 0; k <= 5; k++) {
        const a = rot + (k * 4 * Math.PI) / 5, j = 0.9 + r() * 0.18
        pts.push([cx + Math.cos(a) * R * j, cy + Math.sin(a) * R * j])
      }
      const [ex, ey] = pts[5], [px, py] = pts[4]
      pts[5] = [ex + (ex - px) * 0.1, ey + (ey - py) * 0.1]
      d += `M${pts.map((p) => `${f(p[0])} ${f(p[1])}`).join(' L')}`
    }
    const w = (n - 1) * W + 20
    return `<svg class="pencil-stars" viewBox="-2 -2 ${w + 4} 25" style="width:calc(var(--candidate-pencil-star) * ${f((w + 4) / 25)})" aria-hidden="true" focusable="false"><path class="halo" d="${d}"/><path class="wax" d="${d}"/></svg>`
  }
  // The rating control: five star buttons, lit up to the rating.
  const rateControl = (n, label = 'Stars') => `<span class="rate" role="radiogroup" aria-label="${label}">${[1, 2, 3, 4, 5]
    .map((i) => `<button type="button" class="rate-star${i <= n ? ' is-lit' : ''}" role="radio" aria-checked="${i === n}" aria-label="${starWord(i)}" data-act="rate" data-n="${i}">${starSvg(i <= n)}</button>`)
    .join('')}</span>`
  const rangeKeys = '<span class="rate-keys"><kbd>1</kbd><span class="then caption">to</span><kbd>5</kbd></span>'

  const GLYPH = {
    kept: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.4 6.4l2.5 2.5 4.7-5.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    undecided: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>',
  }

  // ---- The roll: groups 7 to 11 of 2026-12-11_x100vi_01 ----
  const G7 = { name: 'Group 7', kind: 'Burst', meta: 'Burst · 5 shots · 14:02', shots: [
    { no: 22, file: 'DSCF4127', photo: 'p2', score: 91, rank: '1 of 5', tag: 'pick' },
    { no: 23, file: 'DSCF4128', photo: 'p1', score: 88, rank: '2 of 5' },
    { no: 21, file: 'DSCF4126', photo: 'p3', score: 74, rank: '3 of 5', reasons: 'Subject soft' },
    { no: 24, file: 'DSCF4129', photo: 'p4', score: 41, rank: '4 of 5', reasons: 'Eyes closed' },
    { no: 25, file: 'DSCF4130', photo: 'p5', score: 38, rank: '5 of 5', reasons: 'Eyes closed · Subject soft', tag: 'skip' },
  ] }
  const G8 = { name: 'Group 8', kind: 'Similar', meta: 'Similar · 3 shots · 14:10', shots: [
    { no: 28, file: 'DSCF4133', photo: 'c1', score: 86, rank: '1 of 3', tag: 'pick' },
    { no: 27, file: 'DSCF4132', photo: 'c2', score: 79, rank: '2 of 3' },
    { no: 29, file: 'DSCF4134', photo: 'c3', score: 63, rank: '3 of 3', reasons: 'Flat depth' },
  ] }
  const G9 = { name: 'Group 9', kind: 'Similar', meta: 'Similar · 2 shots · 14:21', shots: [
    { no: 32, file: 'DSCF4137', photo: 's1', score: 84, rank: '1 of 2', tag: 'pick' },
    { no: 33, file: 'DSCF4138', photo: 's2', score: 77, rank: '2 of 2', formats: 'RAW' },
  ] }
  const G10 = { name: 'Group 10', kind: 'Single', meta: 'Single · 14:30', shots: [
    { no: 34, file: 'DSCF4139', photo: 'c4', score: 70, rank: '' },
  ] }
  const G11 = { name: 'Group 11', kind: 'Similar', meta: 'Similar · 4 shots · 14:34', shots: [
    { no: 35, file: 'DSCF4140', photo: 's3', score: 81, rank: '1 of 4', tag: 'pick' },
    { no: 36, file: 'DSCF4141', photo: 'p3', score: 76, rank: '2 of 4' },
    { no: 37, file: 'DSCF4142', photo: 'c3', score: 69, rank: '3 of 4' },
    { no: 38, file: 'DSCF4143', photo: 'p1', score: 52, rank: '4 of 4', reasons: 'Subject soft' },
  ] }
  // Each set: the groups, the keepers at the start (shot → stars, 0 for none), the shot with focus.
  const SETS = {
    states: { groups: [G7], marks: { 22: 5, 23: 3, 21: 0, 24: 1 }, current: 23 },
    phone: { groups: [{ ...G7, shots: G7.shots.filter((s) => [22, 23, 21, 25].includes(s.no)) }], marks: { 22: 5, 23: 3, 21: 0 }, current: 23 },
    detail: { groups: [G8], marks: { 28: 3 }, current: 28 },
    roll: { groups: [G7, G8, G9, G10, G11], marks: { 22: 5, 23: 3, 21: 0, 24: 1, 27: 4, 32: 0, 36: 2 }, current: 23 },
  }

  // ---- One roll's decisions, shared by every screen that draws it ----
  const review = (set) => {
    const marks = new Map(Object.entries(set.marks).map(([k, v]) => [Number(k), v]))
    const shots = set.groups.flatMap((g) => g.shots.map((s) => ({ ...s, group: g })))
    let i = Math.max(0, shots.findIndex((s) => s.no === set.current))
    const history = []
    const r = {
      shots, marks, settings,
      get current() { return shots[i] },
      get index() { return i },
      focus(no) { const j = shots.findIndex((s) => s.no === no); if (j >= 0) i = j },
      step(by) { const j = i + by; if (j >= 0 && j < shots.length) i = j },
      // Each decision returns the toast's sentence, or '' when nothing changed (no toast).
      keep() {
        const s = shots[i]
        let t = ''
        if (!marks.has(s.no)) { history.push({ no: s.no, was: undefined }); marks.set(s.no, 0); t = `Kept ${s.file}.` }
        r.step(1)
        return t
      },
      clear() {
        const s = shots[i]
        let t = ''
        if (marks.has(s.no)) {
          const n = marks.get(s.no)
          history.push({ no: s.no, was: n })
          marks.delete(s.no)
          t = n ? `Cleared the keep and ${n === 1 ? 'the star' : `the ${n} stars`} on ${s.file}.` : `Cleared the keep on ${s.file}.`
        }
        r.step(1)
        return t
      },
      // n 1 to 5 keeps with n stars; 0 clears the stars and leaves the keep. On a touch screen a
      // tap on the shot's own rating clears its stars, as 0 does.
      rate(n, toggle = false) {
        const s = shots[i], was = marks.get(s.no)
        let t = ''
        if (n === 0 || (toggle && was === n)) {
          if (was) { history.push({ no: s.no, was }); marks.set(s.no, 0); t = `Cleared the ${was === 1 ? 'star' : 'stars'} on ${s.file}.` }
        } else if (was !== n) {
          history.push({ no: s.no, was })
          marks.set(s.no, n)
          t = was === undefined ? `Kept ${s.file} with ${starWord(n)}.` : `Rated ${s.file} ${starWord(n)}.`
        }
        if (settings.moveOn) r.step(1)
        return t
      },
      undo() {
        const h = history.pop()
        if (!h) return ''
        if (h.was === undefined) marks.delete(h.no)
        else marks.set(h.no, h.was)
        r.focus(h.no)
        const file = shots[i].file
        return h.was === undefined ? `Undone. ${file} is undecided again.` : h.was ? `Undone. ${file} is kept with ${starWord(h.was)} again.` : `Undone. ${file} is kept again.`
      },
    }
    return r
  }

  const toastHtml = (text) => {
    if (!text) return ''
    const plain = text.startsWith('Undone') || text.startsWith('Edit is coming')
    return `<div class="toast${plain ? ' is-plain' : ''}" role="status"><span class="body">${text}</span>${plain ? '' : '<button class="btn btn-secondary label" type="button" data-act="undo">Undo<kbd>Z</kbd></button>'}</div>`
  }

  // A screen's keys, as the app maps them. Returns true when the key was taken.
  const keyAct = (e, r, extra = {}) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return null
    const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
    const acts = {
      l: () => r.step(1), ArrowRight: () => r.step(1), h: () => r.step(-1), ArrowLeft: () => r.step(-1),
      p: () => r.keep(), u: () => r.clear(), x: () => r.clear(), z: () => r.undo(),
      0: () => r.rate(0), 1: () => r.rate(1), 2: () => r.rate(2), 3: () => r.rate(3), 4: () => r.rate(4), 5: () => r.rate(5),
      ...extra,
    }
    const act = acts[k]
    if (!act) return null
    e.preventDefault()
    const out = act()
    return typeof out === 'string' ? out : ''
  }

  // ---- The tile ----
  const tile = (s, stars, current, o) => {
    const kept = stars !== undefined
    const state = kept ? 'kept' : 'undecided'
    const place = o.place || 'A', glyph = o.glyph || '1'
    let topEnd = '', inState = '', words = '', drawn = ''
    if (kept && place === 'A') inState = starsShown(stars, glyph)
    if (kept && place === 'B') { const t = starsShown(stars, glyph); if (t) topEnd = `<span class="tag at-top-end code-small">${t}</span>` }
    if (kept && place === 'C') { drawn = pencilStars(s.no, stars); if (stars) words = `<span class="stars-words">&nbsp;· ${starWord(stars)}</span>` }
    const tag = s.tag === 'pick' ? '<span class="tag tag-pick at-top label-small">Pick</span>'
      : s.tag === 'skip' ? '<span class="tag at-top code-small">Suggested skip</span>' : ''
    const name = `Shot ${s.no}, ${s.file}, ${state}${kept && stars ? `, ${starWord(stars)}` : ''}, score ${s.score}${s.rank ? `, ${s.rank} in its group` : ''}${s.tag === 'pick' ? ', pick' : ''}`
    return `<article class="shot${current ? ' is-current' : ''}" data-no="${s.no}" aria-label="${name}"${current ? ' aria-current="true"' : ''}>
  <div class="shot-photo"><div class="photo"><svg viewBox="0 0 300 200" aria-hidden="true" focusable="false"><use href="#ph-${s.photo}"/></svg></div>${kept ? pencil(s.no) : ''}${drawn}${tag}${topEnd}<span class="tag at-bottom code-small">${s.formats || 'RAW+JPG'}</span></div>
  <div class="cap">
    <div class="cap-row"><span class="shot-id code"><span class="shot-no">${s.no}</span><span class="shot-file">${s.file}</span></span><span class="score code"><span class="caption">Score</span>${s.score}</span></div>
    <div class="cap-row is-state"><span class="state ${kept ? 'caption-strong' : 'caption'}" data-state="${state}">${GLYPH[state]}${kept ? 'Kept' : 'Undecided'}${words}${inState}</span>${s.rank ? `<span class="rank caption">${s.rank}</span>` : ''}</div>
    ${s.reasons ? `<p class="reasons caption">${s.reasons}</p>` : ''}
  </div>
</article>`
  }
  const sheetHtml = (set, r, o) => set.groups.map((g) => `<section class="group" style="--n:${g.shots.length}">
<header class="group-head"><h3 class="title-3">${g.name}</h3><span class="group-meta caption">${g.meta}</span></header>
${g.shots.map((s) => tile(s, r.marks.get(s.no), s.no === r.current.no, o)).join('\n')}
</section>`).join('\n')

  // J and K: the shot below or above, by where the tiles sit, as the app's rowStep does.
  const rowStep = (el, r, dir) => {
    const boxes = [...el.querySelectorAll('.shot')].map((t) => ({ no: Number(t.dataset.no), b: t.getBoundingClientRect() }))
    const from = boxes.find((x) => x.no === r.current.no)
    if (!from) return
    const cx = from.b.left + from.b.width / 2
    const next = boxes.filter((x) => (dir > 0 ? x.b.top > from.b.bottom - 1 : x.b.bottom < from.b.top + 1))
      .sort((a, b) => Math.abs(a.b.top - from.b.top) - Math.abs(b.b.top - from.b.top))
    const rowTop = next[0] && next[0].b.top
    const best = next.filter((x) => Math.abs(x.b.top - rowTop) < 4)
      .sort((a, b) => Math.abs(a.b.left + a.b.width / 2 - cx) - Math.abs(b.b.left + b.b.width / 2 - cx))[0]
    if (best) r.focus(best.no)
  }

  // ---- The contact sheet, desktop or phone width, with its toast under it ----
  // o: { set, place: A|B|C, glyph: 1|2|3, phone, toast, width }
  const sheet = (mount, o) => {
    const set = SETS[o.set] || SETS.states
    const r = review(set)
    let toast = o.toast || ''
    mount.classList.add('sr-sheet-wrap')
    mount.classList.toggle('is-phone', !!o.phone)
    if (o.width) mount.style.width = o.width
    mount.innerHTML = `<div class="sr-sheet sr-screen${o.phone ? ' is-phone' : ''}" tabindex="0" role="group" aria-label="Contact sheet. L H move, J K down and up, P keeps, U clears, 1 to 5 set stars, 0 clears them, Z undoes"></div><div class="sr-toast-slot sr-screen" aria-live="polite"></div>`
    const el = mount.firstElementChild, slot = mount.lastElementChild
    const draw = () => { el.innerHTML = sheetHtml(set, r, o); slot.innerHTML = toastHtml(toast) }
    el.addEventListener('keydown', (e) => {
      const t = keyAct(e, r, { j: () => rowStep(el, r, 1), ArrowDown: () => rowStep(el, r, 1), k: () => rowStep(el, r, -1), ArrowUp: () => rowStep(el, r, -1) })
      if (t === null) return
      if (t) toast = t
      draw()
    })
    el.addEventListener('click', (e) => {
      const t = e.target.closest('.shot')
      if (!t) return
      r.focus(Number(t.dataset.no))
      draw()
      el.focus({ preventScroll: true })
    })
    slot.addEventListener('click', (e) => {
      if (!e.target.closest('[data-act="undo"]')) return
      const t = r.undo()
      if (t) toast = t
      draw()
      el.focus({ preventScroll: true })
    })
    draw()
    return { review: r, redraw: draw, el }
  }

  // ---- A phone, 390px: the sheet or the shot detail, and the PhoneActionBar ----
  // o: { set, view: 'sheet' | 'detail', bar: 'plain' | 'stars' | 'button', theme, toast }
  const phone = (mount, o) => {
    const set = SETS[o.set] || SETS.phone
    const r = review(set)
    let toast = o.toast || ''
    let open = !!o.open // the Stars button's row, option P3
    mount.classList.add('sr-device', 'is-phone', 'sr-screen')
    const keepBtn = () => (r.marks.has(r.current.no)
      ? '<button class="btn btn-secondary label" type="button" data-act="clear">Clear keep</button>'
      : '<button class="btn btn-secondary label" type="button" data-act="keep">Keep shot</button>')
    const edit = '<button class="btn btn-secondary label" type="button" aria-disabled="true" data-act="edit">Edit shot</button>'
    const n = () => r.marks.get(r.current.no) || 0
    const barHtml = () => {
      const starsRow = `<div class="touch-stars">${rateControl(n(), `Stars for ${r.current.file}`)}</div>`
      if (o.view === 'detail') return `${o.bar === 'stars' ? starsRow : ''}<div class="touch">${keepBtn()}${edit}</div>`
      if (o.bar === 'stars') return `${starsRow}<div class="touch">${keepBtn()}<button class="btn btn-secondary label" type="button" data-act="open">Open shot</button>${edit}</div>`
      if (o.bar === 'button') {
        if (open) return `<div class="touch is-rating">${rateControl(n(), `Stars for ${r.current.file}`)}<button class="btn btn-secondary label" type="button" data-act="stars-back">Back</button></div>`
        return `<div class="touch">${keepBtn()}<button class="btn btn-secondary label" type="button" data-act="stars-open" aria-expanded="false">Stars</button><button class="btn btn-secondary label" type="button" data-act="open">Open shot</button>${edit}</div>`
      }
      return `<div class="touch">${keepBtn()}<button class="btn btn-secondary label" type="button" data-act="open">Open shot</button>${edit}</div>`
    }
    const detailHtml = () => {
      const s = r.current, stars = r.marks.get(s.no), kept = stars !== undefined
      const j = r.index
      return `<div class="detail is-phone sr-fill"><header class="detail-head"><button class="btn btn-quiet label" type="button">Back to contact sheet</button></header>
<div class="detail-body"><div class="detail-main"><figure class="detail-photo"><div class="photo"><svg viewBox="0 0 300 200" aria-hidden="true" focusable="false"><use href="#ph-${s.photo}"/></svg></div><span class="tag code-small">${s.formats || 'RAW+JPG'}</span></figure>
<div class="shot-nav"><button class="btn btn-secondary label" type="button" data-act="prev"${j === 0 ? ' disabled' : ''}>Previous shot</button><span class="shot-nav-where caption">${s.rank}</span><button class="btn btn-secondary label" type="button" data-act="next"${j === r.shots.length - 1 ? ' disabled' : ''}>Next shot</button></div></div>
<aside class="detail-side" aria-label="About this shot"><div class="detail-title"><h1 class="title-1"><span class="shot-no">${s.no}</span>${s.file}</h1>
<div class="cap-row"><span class="state ${kept ? 'caption-strong' : 'caption'}" data-state="${kept ? 'kept' : 'undecided'}">${GLYPH[kept ? 'kept' : 'undecided']}${kept ? 'Kept' : 'Undecided'}${kept ? starsShown(stars, '1') : ''}</span>${s.tag === 'pick' ? '<span class="tag tag-pick label-small">Pick</span>' : ''}</div></div></aside></div></div>`
    }
    const draw = () => {
      const body = o.view === 'detail' ? detailHtml() : `<div class="sr-sheet is-phone sr-fill">${sheetHtml(set, r, { place: 'A', glyph: '1' })}</div>`
      mount.innerHTML = `${body}<div class="sr-toast-slot" aria-live="polite">${toastHtml(toast)}</div>${barHtml()}`
    }
    mount.addEventListener('click', (e) => {
      const b = e.target.closest('[data-act], .shot')
      if (!b) return
      if (b.classList.contains('shot')) { r.focus(Number(b.dataset.no)); draw(); return }
      const act = b.dataset.act
      let t = ''
      if (act === 'keep') t = r.keep()
      else if (act === 'clear') t = r.clear()
      else if (act === 'undo') t = r.undo()
      else if (act === 'edit') t = 'Edit is coming. Nothing changed.'
      else if (act === 'next') r.step(1)
      else if (act === 'prev') r.step(-1)
      else if (act === 'stars-open') open = true
      else if (act === 'stars-back') open = false
      else if (act === 'rate') { t = r.rate(Number(b.dataset.n), true); open = false }
      if (t) toast = t
      draw()
    })
    draw()
  }

  // ---- The shot detail view at 1000px: the side panel gains Stars ----
  const detail = (mount, o) => {
    const set = SETS[o.set] || SETS.detail
    const r = review(set)
    let toast = o.toast || ''
    mount.classList.add('sr-device', 'is-desktop', 'sr-screen')
    mount.tabIndex = 0
    mount.setAttribute('aria-label', 'Shot detail. L H next and previous, P keeps, U clears, 1 to 5 set stars, 0 clears them, Z undoes')
    const draw = () => {
      const s = r.current, stars = r.marks.get(s.no), kept = stars !== undefined
      mount.innerHTML = `<div class="detail"><header class="detail-head"><button class="btn btn-quiet label" type="button">Back to contact sheet<kbd>Esc</kbd></button><p class="detail-where caption">${s.group.name} · ${s.group.kind} · shot ${s.rank}</p></header>
<div class="detail-body"><div class="detail-main"><figure class="detail-photo"><div class="photo"><svg viewBox="0 0 300 200" aria-hidden="true" focusable="false"><use href="#ph-${s.photo}"/></svg></div><span class="tag code-small">${s.formats || 'RAW+JPG'}</span></figure></div>
<aside class="detail-side" aria-label="About this shot">
<div class="detail-title"><h1 class="title-1"><span class="shot-no">${s.no}</span>${s.file}</h1>
<div class="cap-row"><span class="state ${kept ? 'caption-strong' : 'caption'}" data-state="${kept ? 'kept' : 'undecided'}">${GLYPH[kept ? 'kept' : 'undecided']}${kept ? 'Kept' : 'Undecided'}${kept ? starsShown(stars, '1') : ''}</span>${s.tag === 'pick' ? '<span class="tag tag-pick label-small">Pick</span>' : ''}</div></div>
<section><h2 class="detail-h caption">Stars</h2><div class="rate-row">${rateControl(stars || 0, `Stars for ${s.file}`)}${rangeKeys}</div></section>
<dl class="facts"><div><dt class="caption">Score</dt><dd class="code">${s.score}</dd></div><div><dt class="caption">Rank in its group</dt><dd class="code">${s.rank || '1 of 1'}</dd></div></dl>
<section><h2 class="detail-h caption">Reasons</h2><p>${s.reasons ? s.reasons.split(' · ').join('<br>') : 'No problems found.'}</p></section>
<div class="detail-actions">
<button class="btn btn-secondary label" type="button" data-act="keep">Keep shot<kbd>P</kbd></button>
<button class="btn btn-secondary label" type="button" data-act="clear"${kept ? '' : ' disabled'}>Clear keep<kbd>U</kbd></button>
<button class="btn btn-secondary label" type="button" data-act="rate" data-n="0"${stars ? '' : ' disabled'}>Clear stars<kbd>0</kbd></button>
<button class="btn btn-secondary label" type="button" aria-disabled="true" data-act="edit">Edit shot<kbd>⇧E</kbd></button>
</div></aside></div></div>
<div class="sr-toast-slot" aria-live="polite">${toastHtml(toast)}</div>`
    }
    mount.addEventListener('keydown', (e) => { const t = keyAct(e, r); if (t === null) return; if (t) toast = t; draw() })
    mount.addEventListener('click', (e) => {
      const b = e.target.closest('[data-act]')
      if (!b || b.disabled) return
      const act = b.dataset.act
      const t = act === 'keep' ? r.keep() : act === 'clear' ? r.clear() : act === 'undo' ? r.undo()
        : act === 'rate' ? r.rate(Number(b.dataset.n)) : act === 'edit' ? 'Edit is coming. Nothing changed.' : ''
      if (t) toast = t
      draw()
      mount.focus({ preventScroll: true })
    })
    draw()
  }

  // ---- The large view at 1000px: the bar gains the stars and their keys ----
  const large = (mount, o) => {
    const set = SETS[o.set] || SETS.detail
    const r = review(set)
    let toast = o.toast || ''
    mount.classList.add('sr-device', 'is-desktop', 'sr-screen')
    mount.tabIndex = 0
    mount.setAttribute('aria-label', 'Full screen. L H next and previous, P keeps, U clears, 1 to 5 set stars, 0 clears them, Z undoes')
    const draw = () => {
      const s = r.current, stars = r.marks.get(s.no), kept = stars !== undefined
      mount.innerHTML = `<div class="large" role="dialog" aria-label="${s.file}, full screen"><div class="large-stage"><div class="large-photo"><div class="photo"><svg viewBox="0 0 300 200" aria-hidden="true" focusable="false"><use href="#ph-${s.photo}"/></svg></div></div></div>
<footer class="large-bar"><p class="large-id"><span class="shot-id code"><span class="shot-no">${s.no}</span><span class="shot-file">${s.file}</span></span><span class="state ${kept ? 'caption-strong' : 'caption'}" data-state="${kept ? 'kept' : 'undecided'}">${GLYPH[kept ? 'kept' : 'undecided']}${kept ? 'Kept' : 'Undecided'}${kept ? starsShown(stars, '1') : ''}</span><span class="caption large-where">${s.group.name} · ${s.rank}</span></p>
<span class="large-keys"><button class="hint caption" type="button" data-act="next"><kbd>L</kbd><kbd>H</kbd>Next and previous</button><button class="hint caption" type="button" data-act="keep"><kbd>P</kbd>Keep</button><button class="hint caption" type="button" data-act="clear"><kbd>U</kbd>Clear</button><span class="hint caption">${rangeKeys}${rateControl(stars || 0, `Stars for ${s.file}`)}</span><button class="hint caption" type="button" data-act="rate" data-n="0"><kbd>0</kbd>Clear stars</button><button class="hint caption" type="button"><kbd>E</kbd><kbd>Esc</kbd>Back</button></span></footer>
${toast ? `<div class="large-toast">${toastHtml(toast)}</div>` : ''}</div>`
    }
    mount.addEventListener('keydown', (e) => { const t = keyAct(e, r); if (t === null) return; if (t) toast = t; draw() })
    mount.addEventListener('click', (e) => {
      const b = e.target.closest('[data-act]')
      if (!b) return
      const act = b.dataset.act
      const t = act === 'keep' ? r.keep() : act === 'clear' ? r.clear() : act === 'undo' ? r.undo()
        : act === 'rate' ? r.rate(Number(b.dataset.n)) : act === 'next' ? (r.step(1), '') : ''
      if (t) toast = t
      draw()
      mount.focus({ preventScroll: true })
    })
    draw()
  }

  // ---- The ShortcutBar, with the new hints ----
  const HINT = {
    move: '<span class="key caption"><kbd>L</kbd><kbd>H</kbd>Move</span>',
    nextprev: '<span class="key caption"><kbd>L</kbd><kbd>H</kbd>Next and previous</span>',
    keep: '<span class="key caption"><kbd>P</kbd>Keep</span>',
    clear: '<span class="key caption"><kbd>U</kbd>Clear</span>',
    rate: '<span class="key caption"><kbd>1</kbd><span class="then">to</span><kbd>5</kbd>Rate</span>',
    zero: '<span class="key caption"><kbd>0</kbd>Clear stars</span>',
    full: '<span class="key caption"><kbd>E</kbd>Full screen</span>',
    open: '<span class="key caption"><kbd>⏎</kbd>Open</span>',
    back: '<span class="key caption"><kbd>Esc</kbd>Back</span>',
    edit: '<span class="key caption" aria-disabled="true"><kbd>⇧E</kbd>Edit</span>',
    tail: '<span class="key caption"><kbd>?</kbd>Shortcuts</span><span class="key caption"><kbd>/</kbd>Search</span><span class="key caption"><kbd>⌘K</kbd>Commands</span>',
  }
  const bar = (mount, o) => {
    const h = HINT
    const lists = {
      sheet: [h.move, h.keep, h.clear, h.rate, h.zero, h.full, h.open, h.edit, h.tail],
      'sheet-no-zero': [h.move, h.keep, h.clear, h.rate, h.full, h.open, h.edit, h.tail],
      today: [h.move, h.keep, h.clear, h.full, h.open, h.edit, h.tail],
      detail: [h.nextprev, h.keep, h.clear, h.rate, h.full, h.back, h.edit, h.tail],
      approved: [h.move, h.full, h.open, h.tail],
    }
    mount.classList.add('sr-device', 'is-desktop', 'sr-screen')
    mount.innerHTML = `<footer class="keys">${lists[o.kind].join('')}</footer>`
  }

  // ---- The ShortcutSheet: Deciding gains two rows; Clear keep's note changes ----
  const row = (name, note, keys, mark = '') => `<li class="ss-row${mark ? ' is-new' : ''}"><span class="ss-what"><span>${name}</span>${note ? `<span class="ss-note caption">${note}</span>` : ''}</span><span class="ss-keys">${keys}</span></li>`
  const k = (x) => `<kbd>${x}</kbd>`
  const or = '<span class="ss-then caption">or</span>', then = '<span class="ss-then caption">then</span>', to = '<span class="ss-then caption">to</span>'
  const group = (id, name, rows) => `<section class="ss-group" aria-labelledby="${id}"><h3 class="ss-h caption" id="${id}">${name}</h3><ul>${rows.join('')}</ul></section>`
  const shortcutSheet = (mount, o) => {
    const p = o.id || 'ss'
    const moves = settings.moveOn ? '. Then moves to the next shot' : ''
    mount.classList.add('sr-screen')
    mount.innerHTML = `<div class="ss" role="dialog" aria-labelledby="${p}-t"><div class="ss-head"><h2 class="label" id="${p}-t">Keyboard shortcuts</h2><button class="btn btn-quiet label" type="button">Close<kbd>Esc</kbd></button></div>
<div class="ss-search"><label class="caption" for="${p}-q">Find a shortcut</label><input id="${p}-q" class="body" type="text" placeholder="full screen" autocomplete="off"></div>
<div class="ss-body">
${group(`${p}-m`, 'Moving', [row('Next shot', '', `${k('L')}${or}${k('→')}`), row('Previous shot', '', `${k('H')}${or}${k('←')}`), row('Shot below or above', 'Contact sheet', `${k('J')}${or}${k('K')}${or}${k('↓')}${or}${k('↑')}`)])}
${group(`${p}-d`, 'Deciding', [
    row('Keep shot', 'Then moves to the next shot', k('P')),
    row('Rate shot', `1 to 5 stars. Keeps the shot too${moves}`, `${k('1')}${to}${k('5')}`, 'new'),
    row('Clear stars', `The shot stays kept${moves}`, k('0'), 'new'),
    row('Clear keep', 'Its stars go too. Then moves to the next shot', `${k('U')}${or}${k('X')}`, 'changed'),
    row('Undo last decision', '', k('Z')),
    row('Approve roll', '⏎ approves, Esc cancels', k('⇧A')),
    '<li class="ss-row" aria-disabled="true"><span class="ss-what"><span>Edit shot</span><span class="ss-note caption">Coming</span></span><span class="ss-keys"><kbd>⇧E</kbd></span></li>',
  ])}
${group(`${p}-v`, 'Viewing', [row('Open shot', 'Contact sheet', k('⏎')), row('Full screen', 'E or Esc to leave', k('E')), row('Back to contact sheet', 'Shot view and full screen. G also starts Going to', `${k('Esc')}${or}${k('G')}`)])}
${group(`${p}-g`, 'Going to', [row('Roll list', '', `${k('G')}${then}${k('R')}`), row('Contact sheet', 'The last roll open', `${k('G')}${then}${k('C')}`), row('Settings', '', `${k('G')}${then}${k('S')}`), row('Profile', '', `${k('G')}${then}${k('P')}`), row('Next roll', 'In the roll list’s order', k('⇧J')), row('Previous roll', '', k('⇧K'))])}
${group(`${p}-a`, 'App', [row('Keyboard shortcuts', 'This list', k('?')), row('Commands', 'Every command, with a key or without', k('⌘K')), row('Switch to light theme', '', k('⇧T')), row('Log out', '', `${k('⌘K')}${then}<span class="ss-then caption">Log out</span>`)])}
</div><footer class="keys ss-foot"><span class="key caption"><kbd>⌘K</kbd>Commands</span></footer></div>`
  }

  // The photo stand-ins, once per page.
  if (window.IR_PHOTOS && !document.getElementById('ph-p1')) document.body.insertAdjacentHTML('afterbegin', window.IR_PHOTOS)

  const KINDS = { sheet, phone, detail, large, bar, ss: shortcutSheet }
  const mountAll = (root = document) => {
    for (const [kind, fn] of Object.entries(KINDS)) {
      for (const el of root.querySelectorAll(`[data-${kind}]`)) fn(el, JSON.parse(el.getAttribute(`data-${kind}`) || '{}'))
    }
  }
  return { settings, sheet, phone, detail, large, bar, shortcutSheet, mountAll, SETS, starSvg }
})()
