/* The control of the 261225-tone-curve mockup: a curve over a histogram, its points, their numbers
   and the black and white points. The Define view (proto.js) and the Edit view (edit.js) draw the
   same one. CV.html gives the markup, CV.wire the behaviour, CV.update what a move changes, with
   nothing drawn again, so a point keeps its focus while it moves. */
window.CV = (() => {
  const MOST = 5 // points between the two ends
  const GAP = 0.04 // the least distance between two points, from left to right
  const PLACES = [0.24, 0.5, 0.76] // option C: where the three regions have their handle
  const EDGES = [0, 0.37, 0.63, 1] // and where the regions meet
  const REGIONS = ['Shadows', 'Midtones', 'Highlights']
  const { N, at, reach } = TN
  const n255 = (v) => Math.round(v * 255)
  const share = (cut, all) => { const v = (100 * cut) / all; return cut === 0 ? '0%' : v < 0.05 ? '&lt;0.1%' : `${v < 10 ? v.toFixed(1) : Math.round(v)}%` }
  const btn = (label, act, o = {}) => `<button class="btn btn-${o.kind || 'secondary'} label" type="button" data-act="${act}"${o.pressed === undefined ? '' : ` aria-pressed="${o.pressed}"`}>${label}${o.key ? `<kbd class="kbd-desk">${o.key}</kbd>` : ''}</button>`

  // ---- Markup ----------------------------------------------------------------------------------
  function curve(o) {
    const resetCurve = btn('Reset curve', 'cv-reset', { kind: 'quiet' })
    const lines = o.dash
      ? `<p class="caption cv-legend"><span><i class="cv-key is-dash"></i>${o.dash}</span><span><i class="cv-key is-line"></i>This photo</span></p>` : ''
    return `<section class="cv" data-part="curve" data-regions="${!!o.regions}" aria-labelledby="${o.uid}-cv"><div class="cv-h"><h3 class="${o.small ? 'fact-h caption' : 'title-3'}" id="${o.uid}-cv">Curve</h3>${o.phone ? '' : resetCurve}</div>
      <div class="cv-graph" role="group" aria-label="Curve, dark tones at the left, light tones at the right">
        <svg viewBox="0 0 256 256" preserveAspectRatio="none" aria-hidden="true" focusable="false">${o.regions ? '<rect class="cv-region" data-cv="region" y="0" height="256"/>' : ''}<path class="cv-before" data-cv="before"/><path class="cv-grid" d="${o.regions ? EDGES.slice(1, 3).map((x) => `M${x * 256} 0V256`).join('') : 'M64 0V256M128 0V256M192 0V256M0 64H256M0 128H256M0 192H256'}"/><path class="cv-plain" d="M0 256L256 0"/><path class="cv-after" data-cv="after"/><path class="cv-dash" data-cv="dash"/><path class="cv-line" data-cv="line"/></svg>
        <i class="cv-clip is-black" data-cv="clip0"></i><i class="cv-clip is-white" data-cv="clip1"></i><div data-cv="points"></div></div>
      ${o.regions ? `<p class="caption cv-regions" aria-hidden="true">${REGIONS.map((r) => `<span>${r}</span>`).join('')}</p>` : ''}${lines}<p class="caption cv-legend is-hist"><span><i class="cv-key is-before"></i>Before</span><span><i class="cv-key is-after"></i>After</span><span class="cv-of">${o.of}</span></p>
      <p class="caption cv-cut">Clipped <span class="code" data-cv="cut0"></span> to black, <span class="code" data-cv="cut1"></span> to white</p>
      <div class="cv-point"><span class="cv-name" data-cv="name"></span><label>In <input class="cv-num code" type="number" inputmode="numeric" min="0" max="255" data-cv="in"></label><label>Out <input class="cv-num code" type="number" inputmode="numeric" min="0" max="255" data-cv="out"></label></div>
      ${o.dash ? `<p class="caption dim cv-gives" data-cv="gives"></p>` : ''}
      ${o.regions && !o.phone ? '' : `<div class="cv-acts">${o.regions ? '' : btn('Add point', 'cv-add') + btn('Remove point', 'cv-remove')}${o.phone ? resetCurve : ''}</div>`}</section>`
  }
  const POINTS = [['black', 'Black point'], ['white', 'White point']]
  const percent = (v) => (v ? `${v.toFixed(1)}%` : 'Off')
  /* What a black or white point does, with the end of the curve in it: a clipped tone is black only
     while the darkest tone is. */
  function clipSays(k, v, end, whose) {
    const which = k === 'black' ? 'darkest' : 'lightest'
    if (!v) return `Off. ${whose === 'this' ? 'This' : 'Each'} photo keeps its own ${which} tones.`
    const level = n255(end)
    const plain = k === 'black' ? level <= 5 : level >= 250
    return `${whose === 'this' ? 'This' : 'Each'} photo’s ${which} ${percent(v)} becomes ${plain ? k : `tone ${level}`}.`
  }
  function clipping(o) {
    return `<section class="cv-clipping" data-part="clipping" aria-labelledby="${o.uid}-clip"><h3 class="${o.small ? 'fact-h caption' : 'title-3'}" id="${o.uid}-clip">Clipping</h3>
      ${POINTS.map(([k, name]) => `<div class="adj" data-row="${k}"><div class="adj-top"><label for="${o.uid}-${k}">${name}</label><span class="code" data-cv="v-${k}"></span></div>
        <span class="wslider"><input type="range" id="${o.uid}-${k}" min="0" max="5" step="0.1" data-clip="${k}" aria-describedby="${o.uid}-${k}-hint"></span><p class="caption dim adj-hint" id="${o.uid}-${k}-hint" data-cv="hint-${k}"></p></div>`).join('')}
      ${o.toggle === false ? '' : btn('Show clipping', 'clip', { pressed: false, key: 'C' })}</section>`
  }

  // ---- What a move changes ---------------------------------------------------------------------
  const path = (t, step = 8) => { let d = ''; for (let i = 0; i <= N; i += step) d += `${i ? 'L' : 'M'}${((i / N) * 256).toFixed(1)} ${((1 - t[i]) * 256).toFixed(1)}`; return d }
  function hist(bins, top, closed) {
    const w = 256 / bins.length
    const y = (v) => (256 - Math.min(1, Math.sqrt(v / top)) * 236).toFixed(1)
    let d = closed ? 'M0 256' : ''
    bins.forEach((v, i) => { const x = i === 0 ? 0 : i === bins.length - 1 ? 256 : (i + 0.5) * w; d += `${d ? 'L' : 'M'}${x.toFixed(1)} ${y(v)}` })
    return d + (closed ? 'L256 256Z' : '')
  }
  /* The points as they lie on the picture: the dark end, those between, the light end. */
  const spots = (v) => [[0, v.total[0]], ...v.set.pts.map(([a, b]) => [reach(v.under, a), b]), [1, v.total[N]]]
  const nameOf = (v, i) => { const n = v.set.pts.length; return i === 0 ? 'Darkest tone' : i === n + 1 ? 'Lightest tone' : v.regions ? REGIONS[i - 1] : `Point ${i} of ${n}` }

  /* v: { set, under, total, dash, before, after, was, whose, regions, chosen, clip } */
  function update(root, v) {
    const $ = (k) => root.querySelector(`[data-cv="${k}"]`)
    if ($('line')) {
      const list = spots(v)
      $('line').setAttribute('d', path(v.total))
      $('dash').setAttribute('d', v.dash ? path(v.dash.table) : '')
      if (v.before && v.after) {
        const top = [...v.before.bins].sort((a, b) => b - a)[2] || 1 // two bins may stand out of the picture
        $('before').setAttribute('d', hist([...v.before.bins], top, true))
        $('after').setAttribute('d', hist([...v.after.bins], top * (v.after.all / v.before.all)))
        for (const [k, cut] of [['0', v.after.cut0], ['1', v.after.cut1]]) {
          $(`cut${k}`).innerHTML = share(cut, v.after.all)
          $(`clip${k}`).style.height = cut / v.after.all < 0.0005 ? '0' : `${Math.min(100, 12 + 88 * Math.sqrt(cut / v.after.all / 0.1))}%`
        }
      }
      const holder = $('points')
      if (holder.children.length !== list.length) holder.innerHTML = list.map((_, i) => `<div class="cv-pt" role="slider" tabindex="0" data-pt="${i}" aria-valuemin="0" aria-valuemax="255" aria-orientation="vertical"></div>`).join('')
      list.forEach(([x, y], i) => {
        const el = holder.children[i]
        el.style.left = `${x * 100}%`; el.style.top = `${(1 - y) * 100}%`
        el.classList.toggle('is-chosen', i === v.chosen)
        el.setAttribute('aria-label', nameOf(v, i))
        el.setAttribute('aria-valuenow', n255(y))
        el.setAttribute('aria-valuetext', i === 0 || i === list.length - 1 || v.regions ? `${n255(y)}` : `in ${n255(x)}, out ${n255(y)}`)
      })
      const i = v.chosen; const [x, y] = list[i]
      const end = i === 0 || i === list.length - 1
      if ($('region')) { $('region').setAttribute('x', end ? 0 : EDGES[i - 1] * 256); $('region').setAttribute('width', end ? 0 : (EDGES[i] - EDGES[i - 1]) * 256) }
      $('name').textContent = nameOf(v, i)
      for (const [k, val, off] of [['in', x, end || v.regions], ['out', y, false]]) { const f = $(k); f.disabled = off; f.setAttribute('aria-label', `${nameOf(v, i)}, ${k}`); if (document.activeElement !== f || f.dataset.typed !== 'yes') f.value = n255(val) }
      if ($('gives')) $('gives').textContent = `${v.dash.name} alone gives ${n255(at(v.dash.table, x))} here.`
      const add = root.querySelector('[data-act="cv-add"]')
      if (add) { add.disabled = v.set.pts.length >= MOST; root.querySelector('[data-act="cv-remove"]').disabled = end }
      root.querySelector('[data-act="cv-reset"]').disabled = v.plain
    }
    for (const [k] of POINTS) {
      const input = root.querySelector(`[data-clip="${k}"]`)
      if (!input) continue
      const val = v.set[k]; const says = clipSays(k, val, v.total[k === 'black' ? 0 : N], v.whose)
      input.value = val
      input.style.cssText = `--lo:0;--hi:${val / 5}`
      input.setAttribute('aria-valuetext', percent(val))
      $(`v-${k}`).innerHTML = `${percent(val)}${val === v.was[k] ? '' : ` <span class="dim">· ${v.wasName || 'was'} ${percent(v.was[k]).toLowerCase()}</span>`}`
      $(`hint-${k}`).textContent = says
    }
    const show = root.querySelector('[data-act="clip"]')
    if (show) show.setAttribute('aria-pressed', String(v.clip))
  }

  // ---- Moving, adding, removing ----------------------------------------------------------------
  /* A point moves between its neighbours: tones never change places. */
  function moved(v, i, x, y) {
    const list = spots(v); const last = list.length - 1
    const lo = i > 0 ? list[i - 1][1] : 0; const hi = i < last ? list[i + 1][1] : 1
    y = Math.min(hi, Math.max(lo, y))
    if (i === 0) return { ...v.set, lo: y }
    if (i === last) return { ...v.set, hi: y }
    x = v.regions ? list[i][0] : Math.min(list[i + 1][0] - GAP, Math.max(list[i - 1][0] + GAP, x))
    return { ...v.set, pts: v.set.pts.map((p, k) => (k === i - 1 ? [v.regions ? p[0] : at(v.under, x), y] : p)) }
  }
  /* A new point lies on the curve, so nothing changes until it is moved. */
  function added(v, x) {
    const list = spots(v)
    if (v.set.pts.length >= MOST) return null
    if (x === undefined) { let best = 0; for (let i = 0; i < list.length - 1; i++) if (list[i + 1][0] - list[i][0] > list[best + 1][0] - list[best][0] + 1e-6) best = i; x = (list[best][0] + list[best + 1][0]) / 2 }
    if (list.some(([a]) => Math.abs(a - x) < GAP)) return null
    const i = list.filter(([a]) => a < x).length
    const pts = [...v.set.pts]; pts.splice(i - 1, 0, [at(v.under, x), at(v.total, x)])
    return [{ ...v.set, pts }, i]
  }

  /* api: view() as update() takes it; change(set, kind) keeps a move ('drag', 'key' or 'type');
     choose(i); act(name) for the buttons that need a message. */
  function wire(dev, api) {
    const graph = () => dev.querySelector('.cv-graph')
    const focus = (i) => dev.querySelector(`[data-pt="${i}"]`)?.focus({ preventScroll: true })
    let drag = null
    dev.addEventListener('pointerdown', (e) => {
      const g = e.target.closest('.cv-graph')
      if (!g || e.button) return
      e.preventDefault()
      const box = g.getBoundingClientRect()
      const to = (ev) => [(ev.clientX - box.left) / box.width, 1 - (ev.clientY - box.top) / box.height]
      const [x, y] = to(e)
      const v = api.view(); const list = spots(v)
      // The nearest point within a finger's or a pointer's reach, so points that lie close never
      // hide each other. The device may be drawn smaller than it is, so the reach is scaled too.
      const scale = box.width / g.offsetWidth
      const far = list.map(([a, b]) => Math.hypot((a - x) * box.width, (b - y) * box.height) / scale)
      let i = far.indexOf(Math.min(...far))
      if (far[i] > (api.phone() ? 22 : 14)) {
        const near = v.regions ? 1 + EDGES.slice(1, 3).filter((a) => x > a).length : null
        const made = v.regions ? null : added(v, x)
        if (made) { api.change(made[0], 'add'); i = made[1] } else if (near) i = near
      }
      api.choose(i); focus(i)
      const from = spots(api.view())[i]
      drag = { i, dx: from[0] - x, dy: from[1] - y, to, moved: false }
      g.setPointerCapture(e.pointerId)
    })
    dev.addEventListener('pointermove', (e) => { if (!drag) return; const [x, y] = drag.to(e); api.change(moved(api.view(), drag.i, x + drag.dx, y + drag.dy), drag.moved ? 'drag' : 'start'); drag.moved = true })
    for (const n of ['pointerup', 'pointercancel']) dev.addEventListener(n, () => { drag = null })
    dev.addEventListener('focusin', (e) => { if (e.target.matches('[data-pt]') && !drag) api.choose(Number(e.target.dataset.pt)) })
    const remove = () => { const v = api.view(); const i = v.chosen; if (i === 0 || i > v.set.pts.length || v.regions) return; api.act('remove', { ...v.set, pts: v.set.pts.filter((_, k) => k !== i - 1) }, nameOf(v, i)); const n = Math.min(i, v.set.pts.length - 1); api.choose(n); focus(n) }
    dev.addEventListener('keydown', (e) => {
      if (!e.target.matches('[data-pt]') || e.metaKey || e.ctrlKey || e.altKey) return
      const step = (e.shiftKey ? 10 : 1) / 255
      const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key]
      if (way) {
        const v = api.view(); const i = v.chosen; const [x, y] = spots(v)[i]
        const side = way[0] && !v.regions && i > 0 && i <= v.set.pts.length
        if (way[1] || side) api.change(moved(v, i, n255(x) / 255 + way[0] * step, n255(y) / 255 + way[1] * step), 'key')
      } else if (e.key === 'Delete' || e.key === 'Backspace') remove()
      else return
      e.preventDefault(); e.stopImmediatePropagation()
    })
    dev.addEventListener('input', (e) => {
      const k = e.target.dataset.cv
      if (e.target.matches('[data-clip]')) { api.change({ ...api.view().set, [e.target.dataset.clip]: Number(e.target.value) }, 'slide'); return }
      if (!['in', 'out'].includes(k) || e.target.value === '') return
      e.target.dataset.typed = 'yes'
      const v = api.view(); const [x, y] = spots(v)[v.chosen]; const n = Math.min(255, Math.max(0, Number(e.target.value))) / 255
      api.change(moved(v, v.chosen, k === 'in' ? n : x, k === 'out' ? n : y), 'type')
    })
    // A number that a neighbour does not allow becomes the nearest one it does.
    dev.addEventListener('change', (e) => { if (['in', 'out'].includes(e.target.dataset.cv)) { e.target.dataset.typed = ''; api.refresh() } })
    dev.addEventListener('click', (e) => {
      const b = e.target.closest('[data-act^="cv-"]')
      if (!b || b.disabled) return
      if (b.dataset.act === 'cv-add') { const made = added(api.view()); if (made) { api.change(made[0], 'add'); api.choose(made[1]); focus(made[1]) } }
      if (b.dataset.act === 'cv-remove') remove()
      if (b.dataset.act === 'cv-reset') { api.act('reset-curve', { ...api.view().set, ...api.plain() }); api.choose(0); focus(0) }
    })
    return { graph }
  }
  /* Option C: the settings with three points at fixed places, made from whatever curve they give. */
  function regional(set) {
    const t = TN.curveOf(set)
    return { ...set, s: 0, c: 0, h: 0, pts: PLACES.map((x) => [x, at(t, x)]), lo: set.lo, hi: set.hi }
  }
  return { curve, clipping, update, wire, regional, percent, n255, btn, spots }
})()
