/* A live contact sheet for the mockup: rows, picks, crosses, the filter and the photo size.
   The group sizes are the real order of a real roll's first groups. The photos are drawn. */
(() => {
  const SIZES = 's16 b2 s1 b2 b2 s2 b2 s4 s1 s1 s1 b3 b2 s1 b3 b6 s3 s1 s1 s2 s1 s1 s1 s1 s1 s2 s1 s3'.split(' ')
  const STEPS = [150, 180, 220, 270, 330, 420]
  const POOLS = [['p2', 'p1', 'p3', 'p4', 'p5'], ['c1', 'c2', 'c3', 'c4'], ['s1', 's2', 's3']]
  const PICKED = [1, 3, 9, 16, 20, 23, 25]
  const VIEWED = 27

  // The seeded pencil marks: project/components/bundle.js, and the cross the first build had.
  const rnd = (seed) => { let s = seed; return () => (s = (s * 1664525 + 1013904223) % 4294967296) / 4294967296 }
  const f = (n) => Number(n.toFixed(1))
  const through = (p) => {
    let d = `M${f(p[0][0])} ${f(p[0][1])}`
    for (let i = 0; i < p.length - 1; i++) {
      const b = p[i], c = p[i + 1], a = p[i - 1] || b, e = p[i + 2] || c
      d += ` C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`
    }
    return d
  }
  const loop = (seed) => {
    const r = rnd(seed), start = -2.7 + r() * 0.7, turns = Math.PI * 2 + 0.5 + r() * 0.45, ph = r() * 6, lean = (r() - 0.5) * 0.05, sq = 0.46 + r() * 0.08, pts = []
    for (let i = 0; i <= 52; i++) {
      const t = i / 52, a = start + turns * t, g = 0.93 + 0.085 * t + 0.016 * Math.sin(a * 2 + ph) + 0.008 * Math.sin(a * 5 + ph * 2), c = Math.cos(a), s = Math.sin(a)
      const x = 151 * g * Math.sign(c) * Math.abs(c) ** sq, y = 101 * g * Math.sign(s) * Math.abs(s) ** sq
      pts.push([156 + x - y * lean, 106 + y + x * lean])
    }
    return [through(pts)]
  }
  const cross = (seed) => {
    const r = rnd(seed), j = () => (r() - 0.5) * 14
    const st = (x1, y1, x2, y2) => through([0, 0.33, 0.66, 1].map((t) => [x1 + (x2 - x1) * t + j() * 0.5, y1 + (y2 - y1) * t + j() * 0.5]))
    return [st(30 + j(), 24 + j(), 284 + j(), 190 + j()), st(282 + j(), 26 + j(), 34 + j(), 188 + j())]
  }
  const G = {
    picked: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.4 6.4l2.5 2.5 4.7-5.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    rejected: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    unseen: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>',
  }
  const WORD = { picked: 'Kept', rejected: 'Rejected', unseen: 'Not viewed' }
  const stateOf = (s) => (s.picked ? 'picked' : s.seen ? 'rejected' : 'unseen')

  const mark = (state, no) => {
    if (state === 'unseen') return ''
    const d = (state === 'picked' ? loop : cross)(no * 97)
    return `<svg class="pencil" data-state="${state}" viewBox="0 0 312 212" preserveAspectRatio="none" aria-hidden="true">${d.map((x) => `<path class="halo" d="${x}"/>`).join('')}<g filter="url(#wax)">${d.map((x) => `<path class="lead" d="${x}"/>`).join('')}</g></svg>`
  }
  const tile = (s, focused) => {
    const state = stateOf(s)
    return `<article class="shot${focused ? ' is-focused' : ''}${s.rank === 1 && s.of > 1 ? ' is-suggested' : ''}" data-state="${state}" data-i="${s.i}"><div class="shot-photo"><div class="photo"><svg viewBox="0 0 300 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><use href="#ph-${s.art}"/></svg></div>${mark(state, s.no)}${s.rank === 1 && s.of > 1 ? '<span class="tag tag-pick label-small">Suggested</span>' : ''}<span class="tag at-bottom code-small">RAW+JPG</span></div><div class="cap"><div class="cap-row"><span class="shot-id code"><span class="shot-no">${s.no}</span><span class="shot-file">DSCF${String(819 + s.no).padStart(4, '0')}</span></span><span class="score code"><span class="caption">Score</span>${s.score}</span></div><div class="cap-row"><span class="state ${state === 'unseen' ? 'caption' : 'caption-strong'}" data-state="${state}">${G[state]}${WORD[state]}</span>${s.of > 1 ? `<span class="rank caption">${s.rank} of ${s.of}</span>` : ''}</div></div></article>`
  }

  const build = () => {
    const shots = [], groups = []
    let no = 1, minute = 0
    SIZES.forEach((code, g) => {
      const n = Number(code.slice(1)), pool = POOLS[g % 3], own = []
      for (let k = 0; k < n; k++) {
        const s = { i: shots.length, no: no + (n > 1 ? (k * 5 + 1) % n : 0), art: pool[k % pool.length], rank: k + 1, of: n, score: 82 - ((g * 7) % 30) - k * 2, picked: false, seen: false }
        shots.push(s); own.push(s)
      }
      // A stride of 5 repeats when n is a multiple of 5; then the plain order is used.
      if (new Set(own.map((s) => s.no)).size < n) own.forEach((s, k) => { s.no = no + k })
      no += n; minute += 3 + (g % 4)
      groups.push({ no: g + 1, kind: n === 1 ? 'Single' : code[0] === 'b' ? 'Burst' : 'Similar', time: `14:${String(minute % 60).padStart(2, '0')}`, shots: own })
    })
    shots.forEach((s) => { if (s.i < VIEWED) { s.seen = true; s.picked = PICKED.includes(s.i) } })
    return { shots, groups }
  }

  window.IRP = {
    tile, STEPS,
    sample: (over) => ({ i: 0, no: 11, art: 'p2', rank: 2, of: 5, score: 74, picked: false, seen: false, ...over }),
    mount(el, options) {
      const o = { rows: 'a', cross: 'a', size: 2, ...options }
      const { shots, groups } = build()
      let at = VIEWED, only = false, past = [], said = null
      el.classList.add('app')
      el.tabIndex = 0
      const shown = () => (only ? shots.filter((s) => s.picked) : shots)
      const band = (title, meta, list) => `<section class="group" style="--n:${list.length}"><header class="group-head"><h3 class="title-3">${title}</h3><span class="group-meta caption">${meta}</span></header>${list.map((s) => tile(s, s.i === at)).join('')}</section>`
      const body = () => {
        if (only) {
          const list = shown()
          return list.length ? `<p class="showing caption">Showing the ${list.length} photos you kept.</p>${list.map((s) => tile(s, s.i === at)).join('')}` : '<p class="empty">You haven’t kept a photo yet.</p>'
        }
        const out = []
        for (let g = 0; g < groups.length; g++) {
          const one = groups[g]
          out.push(band(`Group ${one.no}`, `${one.kind}${one.shots.length > 1 ? ` · ${one.shots.length} shots` : ''} · ${one.time}`, one.shots))
        }
        return out.join('')
      }
      const count = (state) => shots.filter((s) => stateOf(s) === state).length
      const draw = (place) => {
        const old = el.querySelector('.scroll')?.scrollTop ?? 0
        el.dataset.cross = o.cross
        el.dataset.rows = o.rows
        el.style.setProperty('--photo', `${STEPS[o.size]}px`)
        el.innerHTML = `<div class="shell"><aside class="side"><p class="side-name title-2">image-roll</p><div><p class="rolls-h caption">Rolls</p><ul class="rolls"><li class="roll is-here"><span class="code">2026-12-11_x100vi_01</span><span class="roll-meta caption">${shots.length} shots · in review</span></li><li class="roll"><span class="code">2026-12-09_iphone_01</span><span class="roll-meta caption">112 shots · in review</span></li></ul></div></aside><main class="main"><header class="head"><div class="head-title"><span class="crumb caption">Contact sheet</span><h1 class="title-1">2026-12-11_x100vi_01</h1></div><ul class="counts caption"><li><b class="title-3">${shots.length}</b>shots</li><li class="is-kept">${G.picked}<b class="title-3">${count('picked')}</b>kept</li><li class="is-rejected">${G.rejected}<b class="title-3">${count('rejected')}</b>rejected</li><li><b class="title-3">${count('unseen')}</b>not viewed</li></ul><span class="size"><span class="caption">Photo size</span><button class="btn label" type="button" data-do="-" aria-label="Smaller photos"${o.size === 0 ? ' disabled' : ''}>−</button><button class="btn label" type="button" data-do="=" aria-label="Larger photos"${o.size === STEPS.length - 1 ? ' disabled' : ''}>+</button></span><button class="btn label" type="button" data-do="f" aria-pressed="${only}">Kept only<kbd>F</kbd></button><button class="btn label" type="button" data-do="v" aria-pressed="${o.rows === 'a'}"${only ? ' disabled' : ''}>One group per row<kbd>V</kbd></button><span class="tip-place"><button class="btn label" type="button" aria-describedby="tip">Suggestions</button><span class="tip caption" role="tooltip">These sliders set which photo the app suggests in each group. They hide no photo and change nothing you kept.</span></span><button class="btn btn-primary label" type="button">Approve roll</button></header><div class="scroll" tabindex="-1"><div class="sheet${only ? ' is-picked' : ''}">${body()}</div></div>${said ? `<div class="toast-place"><div class="toast"><span>${said}</span>${past.length ? '<button class="btn label" type="button" data-do="z">Undo<kbd>⌘Z</kbd></button>' : ''}</div></div>` : ''}<div class="keys caption">${[['P', 'Keep'], ['X', 'Reject'], ['H L', 'Previous and next'], ['J K', 'Row below and above'], ['− +', 'Photo size'], ['F', 'Kept only'], ['V', 'One group per row'], ['⌘Z', 'Undo']].map(([k, w]) => `<span class="key">${k.split(' ').map((x) => `<kbd>${x}</kbd>`).join('')}${w}</span>`).join('')}</div></main></div>`
        const scroll = el.querySelector('.scroll')
        scroll.scrollTop = old
        const now = el.querySelector('.is-focused')
        if (now && place !== 'stay') {
          // By hand, not scrollIntoView, which would move the mockup's own page too. The frame may be scaled.
          const outer = scroll.getBoundingClientRect(), scale = outer.height / scroll.offsetHeight || 1
          const y = (now.getBoundingClientRect().top - outer.top) / scale + scroll.scrollTop
          if (place === 'middle') scroll.scrollTop = y - scroll.clientHeight / 2 + now.offsetHeight / 2
          else if (y < scroll.scrollTop + 48) scroll.scrollTop = y - 48
          else if (y + now.offsetHeight > scroll.scrollTop + scroll.clientHeight - 72) scroll.scrollTop = y + now.offsetHeight - scroll.clientHeight + 72
        }
      }
      // Moving off a photo that isn't picked is the decision: it gets its cross.
      const go = (i, marks = true) => { if (i === undefined || i === at) return; if (marks && !shots[at].picked) shots[at].seen = true; at = i }
      const beside = (by) => { const list = shown(), k = list.findIndex((s) => s.i === at); return list[Math.max(0, Math.min(list.length - 1, k + by))]?.i }
      const row = (by) => {
        const box = (n) => n.getBoundingClientRect(), here = el.querySelector('.is-focused')
        if (!here) return undefined
        const a = box(here), mid = (a.left + a.right) / 2
        const next = [...el.querySelectorAll('.shot')].map((n) => [n, box(n)]).filter(([, b]) => (by > 0 ? b.top > a.top + 4 : b.top < a.top - 4))
        if (!next.length) return undefined
        const edge = by > 0 ? Math.min(...next.map(([, b]) => b.top)) : Math.max(...next.map(([, b]) => b.top))
        return Number(next.filter(([, b]) => Math.abs(b.top - edge) < 4).sort((p, q) => Math.abs((p[1].left + p[1].right) / 2 - mid) - Math.abs((q[1].left + q[1].right) / 2 - mid))[0][0].dataset.i)
      }
      const act = (key) => {
        const s = shots[at], name = `DSCF${String(819 + s.no).padStart(4, '0')}`
        if (key === 'p' || key === 'x' || key === 'u') {
          if (only && !s.picked) return
          const next = beside(1), prev = beside(-1)
          past.push({ i: at, picked: s.picked, seen: s.seen })
          s.picked = key === 'p'; s.seen = true
          said = `${key === 'p' ? 'Kept' : 'Rejected'} ${name}.`
          go(only && key !== 'p' && next === at ? prev : next, false)
        } else if (key === 'z') {
          const one = past.pop()
          if (!one) said = 'Nothing to undo.'
          else { Object.assign(shots[one.i], { picked: one.picked, seen: one.seen }); at = one.i; const t = shots[at]; said = `Undone. DSCF${String(819 + t.no).padStart(4, '0')} ${stateOf(t) === 'unseen' ? 'has no mark' : `is ${WORD[stateOf(t)].toLowerCase()}`} again.` }
        } else if (key === 'f') {
          only = !only; said = null
          if (only && !s.picked) at = (shots.filter((x) => x.picked && x.i <= at).at(-1) ?? shots.find((x) => x.picked) ?? s).i
          return draw('middle')
        } else if (key === '-' || key === '=') { o.size = Math.max(0, Math.min(STEPS.length - 1, o.size + (key === '=' ? 1 : -1))); return draw('middle') }
        else if (key === 'v') { if (!only) o.rows = o.rows === 'a' ? 'c' : 'a'; return draw('middle') }
        else if (key === 'l') go(beside(1))
        else if (key === 'h') go(beside(-1))
        else if (key === 'j') go(row(1))
        else if (key === 'k') go(row(-1))
        draw()
      }
      const ARROWS = { arrowright: 'l', arrowleft: 'h', arrowdown: 'j', arrowup: 'k', '+': '=', _: '-' }
      el.addEventListener('keydown', (event) => {
        const raw = event.key.toLowerCase(), key = ARROWS[raw] ?? raw
        if ((event.metaKey || event.ctrlKey) && key !== 'z') return
        if (event.altKey || !'pxuzfv-=lhjk'.includes(key) || key.length > 1) return
        event.preventDefault(); act(key); el.focus({ preventScroll: true })
      })
      el.addEventListener('click', (event) => {
        const button = event.target.closest('[data-do]'), shot = event.target.closest('.shot')
        if (button) act(button.dataset.do)
        else if (shot) { go(Number(shot.dataset.i)); draw() }
        el.focus({ preventScroll: true })
      })
      draw('middle')
      return { set(more) { Object.assign(o, more); draw('middle') } }
    },
  }
})()
