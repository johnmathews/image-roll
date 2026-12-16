/* The live Edit view for the 261216-edit-view mockup. Every element with data-ev='{…}' becomes a
   screen of the app at a real window size (w by h), scaled to the width it is given, and stays
   live: a click gives it the keyboard, and the keys and the pointer work as proposed. The photo
   is a drawn stand-in (photos.js); exposure and contrast are CSS filters standing in for the
   WebGL preview, and a crop is the same drawing moved inside a box of the crop's shape.
   Options: layout side|bottom (question 1), crop mode|always (2), compare toggle|split (3),
   leave undo|twice (4), view edit|detail|large (where the screen starts). */
(() => {
  'use strict'

  const IMG = { w: 7728, h: 5152, r: 1.5 }       // an X100VI JPG
  const SHOT = { no: 28, file: 'DSCF4133', group: 'Group 8 · Similar', place: '1 of 4' }
  const RATIOS = [
    { id: 'free', label: 'Free', r: null },
    { id: 'original', label: 'Original', r: IMG.r },
    { id: '3:2', label: '3:2', r: 3 / 2, mono: true },
    { id: '4:3', label: '4:3', r: 4 / 3, mono: true },
    { id: '1:1', label: '1:1', r: 1, mono: true },
    { id: '16:9', label: '16:9', r: 16 / 9, mono: true },
  ]
  const RANGE = { ev: { min: -3, max: 3, step: 0.1, name: 'Exposure' }, ct: { min: -100, max: 100, step: 5, name: 'Contrast' } }
  const FULL = { x: 0, y: 0, w: 1, h: 1 }

  const clone = (o) => JSON.parse(JSON.stringify(o))
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v))
  const K = (k, name) => `<kbd${name ? ` aria-label="${name}"` : ''}>${k}</kbd>`
  const fmt = (tool, v) => tool === 'ev'
    ? (Math.abs(v) < 0.05 ? '0.0' : (v > 0 ? '+' : '−') + Math.abs(v).toFixed(1)) + ' EV'
    : (v === 0 ? '0' : (v > 0 ? '+' : '−') + Math.abs(v))
  const filterOf = (e) => `brightness(${Math.pow(2, e.ev * 0.6).toFixed(3)}) contrast(${(1 + e.ct / 100).toFixed(3)})`
  const isFull = (c) => c.x < 1e-4 && c.y < 1e-4 && c.w > 0.9999 && c.h > 0.9999
  const sameCrop = (a, b) => ['x', 'y', 'w', 'h'].every((k) => Math.abs(a[k] - b[k]) < 1e-4)
  const hasEdits = (e) => Math.abs(e.ev) > 1e-6 || e.ct !== 0 || !isFull(e.crop)
  const cropPx = (c) => `${Math.round(c.w * IMG.w)} × ${Math.round(c.h * IMG.h)}`
  const ratioOf = (id) => RATIOS.find((x) => x.id === id)
  const ZERO = { ev: 0, ct: 0, crop: clone(FULL), ratio: 'original', portrait: false }
  const svg = '<svg viewBox="0 0 300 200" preserveAspectRatio="none" aria-hidden="true" focusable="false"><use href="#ph-c1"/></svg>'
  const tick = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 6.4 5 8.8 9.6 3.4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
  const ring = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>'

  // The shape a ratio asks for, in the photo's own units (1 by 1 is the whole photo).
  const wanted = (e) => {
    const r = ratioOf(e.ratio).r
    if (!r) return null
    const px = e.portrait && r !== 1 ? 1 / r : r
    return px / IMG.r
  }
  // The crop of a ratio, about as large as the crop it replaces and centred on it.
  const refit = (c, nr) => {
    if (!nr) return c
    let w = Math.sqrt(c.w * c.h * nr), h = w / nr
    const k = Math.max(w, h, 1)
    w /= k; h /= k
    if (w > 1) { w = 1; h = w / nr }
    if (h > 1) { h = 1; w = h * nr }
    const cx = c.x + c.w / 2, cy = c.y + c.h / 2
    return { x: clamp(cx - w / 2, 0, 1 - w), y: clamp(cy - h / 2, 0, 1 - h), w, h }
  }
  // A move of one handle (or the whole crop) by dx, dy in the photo's units, holding the ratio.
  const dragCrop = (c0, hd, dx, dy, nr) => {
    const MIN = 0.08
    if (hd === 'move') return { x: clamp(c0.x + dx, 0, 1 - c0.w), y: clamp(c0.y + dy, 0, 1 - c0.h), w: c0.w, h: c0.h }
    let L = c0.x, T = c0.y, R = c0.x + c0.w, B = c0.y + c0.h
    if (hd.includes('w')) L = clamp(L + dx, 0, R - MIN)
    if (hd.includes('e')) R = clamp(R + dx, L + MIN, 1)
    if (hd.includes('n')) T = clamp(T + dy, 0, B - MIN)
    if (hd.includes('s')) B = clamp(B + dy, T + MIN, 1)
    if (nr) {
      if (hd.length === 2) {
        let nw = R - L, nh = nw / nr
        if (hd.includes('n')) { if (B - nh < 0) { nh = B; nw = nh * nr } T = B - nh } else { if (T + nh > 1) { nh = 1 - T; nw = nh * nr } B = T + nh }
        if (hd.includes('w')) L = R - nw; else R = L + nw
      } else if (hd === 'e' || hd === 'w') {
        let nw = R - L, nh = nw / nr
        const cy = (T + B) / 2
        nh = Math.min(nh, 2 * Math.min(cy, 1 - cy)); nw = nh * nr
        T = cy - nh / 2; B = cy + nh / 2
        if (hd === 'w') L = R - nw; else R = L + nw
      } else {
        let nh = B - T, nw = nh * nr
        const cx = (L + R) / 2
        nw = Math.min(nw, 2 * Math.min(cx, 1 - cx)); nh = nw / nr
        L = cx - nw / 2; R = cx + nw / 2
        if (hd === 'n') T = B - nh; else B = T + nh
      }
    }
    return { x: L, y: T, w: R - L, h: B - T }
  }

  // The seeded pencil loop, a copy of ../../project/components/bundle.js.
  const pencilLoop = (seed) => {
    const f = (n) => Number(n.toFixed(1))
    const random = (sd) => () => (sd = (sd * 1664525 + 1013904223) % 4294967296) / 4294967296
    const through = (p) => {
      let d = `M${f(p[0][0])} ${f(p[0][1])}`
      for (let i = 0; i < p.length - 1; i++) {
        const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c
        d += ` C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`
      }
      return d
    }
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

  // ---- Pieces ----

  // The photo as the edit shows it: cropped and toned. 'crop' draws the whole photo with the crop on it.
  const photoHtml = (e, mode, cls = 'ev-photo') => {
    const c = e.crop
    if (mode === 'crop') {
      const P = (v) => `${(v * 100).toFixed(3)}%`
      const L = c.x, T = c.y, R = c.x + c.w, B = c.y + c.h, mx = (L + R) / 2, my = (T + B) / 2
      const hs = [['nw', L, T, 'Top left corner'], ['n', mx, T, 'Top edge'], ['ne', R, T, 'Top right corner'], ['e', R, my, 'Right edge'],
        ['se', R, B, 'Bottom right corner'], ['s', mx, B, 'Bottom edge'], ['sw', L, B, 'Bottom left corner'], ['w', L, my, 'Left edge']]
      return `<div class="${cls} is-cropping" style="--r:${IMG.r}" data-photo>
        <div class="ev-img" style="inset:0;filter:${filterOf(e)}">${svg}</div>
        <div class="ev-shade" style="left:0;right:0;top:0;height:${P(T)}"></div>
        <div class="ev-shade" style="left:0;right:0;top:${P(B)};bottom:0"></div>
        <div class="ev-shade" style="left:0;width:${P(L)};top:${P(T)};height:${P(c.h)}"></div>
        <div class="ev-shade" style="left:${P(R)};right:0;top:${P(T)};height:${P(c.h)}"></div>
        <div class="ev-cropbox" data-h="move" role="group" aria-label="Crop, ${cropPx(c)}" style="left:${P(L)};top:${P(T)};width:${P(c.w)};height:${P(c.h)}"><div class="ev-thirds"><i></i><i></i><i></i><i></i></div></div>
        ${hs.map(([h, x, y, name]) => `<button class="ev-handle" type="button" data-h="${h}" data-focus="h-${h}" aria-label="${name} of the crop" style="left:${P(x)};top:${P(y)}"></button>`).join('')}
      </div>`
    }
    if (mode === 'original') return `<div class="${cls}" style="--r:${IMG.r}" data-photo><div class="ev-img" style="inset:0">${svg}</div></div>`
    const r = (c.w * IMG.w) / (c.h * IMG.h)
    return `<div class="${cls}" style="--r:${r.toFixed(4)}" data-photo>${cropImg(e)}</div>`
  }

  // The drawing moved inside a box of the crop's shape, toned.
  const cropImg = (e) => {
    const c = e.crop
    return `<div class="ev-img" style="width:${100 / c.w}%;height:${100 / c.h}%;left:${(-c.x / c.w) * 100}%;top:${(-c.y / c.h) * 100}%;filter:${filterOf(e)}">${svg}</div>`
  }

  const slider = (e, tool, chosen) => {
    const g = RANGE[tool], v = e[tool]
    const pct = ((v - g.min) / (g.max - g.min)) * 100, z = ((0 - g.min) / (g.max - g.min)) * 100
    return `<div class="ev-slider${chosen ? ' is-chosen' : ''}" data-tool="${tool}">
      <div class="ev-slider-top"><span class="body">${g.name}</span><span class="code ev-slider-val">${fmt(tool, v)}</span></div>
      <div class="ev-rail" data-rail="${tool}">
        <span class="ev-fill" style="left:${Math.min(z, pct)}%;width:${Math.abs(pct - z)}%"></span>
        <span class="ev-zero" style="left:${z}%"></span>
        <span class="ev-thumb" role="slider" tabindex="-1" data-focus="t-${tool}" aria-label="${g.name}" aria-valuemin="${g.min}" aria-valuemax="${g.max}" aria-valuenow="${v}" aria-valuetext="${fmt(tool, v)}" style="left:${pct}%"></span>
      </div>
    </div>`
  }

  const ratios = (e) => `<div class="ev-ratios" role="radiogroup" aria-label="Ratio">${RATIOS.map((x) =>
    `<button class="ev-ratio ${x.mono ? 'code' : 'label'}" type="button" role="radio" aria-checked="${e.ratio === x.id}" data-act="ratio" data-ratio="${x.id}" data-focus="r-${x.id}">${x.label}</button>`).join('')}</div>`

  const swapBtn = (e, phone) => ratioOf(e.ratio).r === 1 ? '' :
    `<button class="btn btn-secondary label" type="button" data-act="swap" data-focus="swap">${e.portrait ? 'Swap to landscape' : 'Swap to portrait'}${phone ? '' : K('O')}</button>`

  const cropWords = (e) => {
    if (isFull(e.crop)) return 'Not cropped'
    const x = ratioOf(e.ratio)
    const label = x.mono && e.portrait ? x.label.split(':').reverse().join(':') : x.label
    return `${label} · ${cropPx(e.crop)}`
  }

  const hint = (keys, verb, extra = '') => `<span class="key caption${extra}">${keys.map((k) => K(...[].concat(k))).join('')}${verb}</span>`

  const toastHtml = (t, phone) => !t ? '' : `<div class="ev-toast"><div class="toast body${t.undo ? '' : ' is-plain'}" role="status"><span>${t.text}</span>${t.undo ? `<button class="btn btn-secondary label" type="button" data-act="toast-undo">Undo${phone ? '' : K('Z')}</button>` : ''}</div></div>`

  const stateWord = (kept) => kept
    ? `<span class="state caption-strong" data-state="kept">${tick}Kept</span>`
    : `<span class="state caption" data-state="undecided">${ring}Undecided</span>`

  // ---- One screen ----

  function mount(host, o) {
    const opts = Object.assign({ w: 1280, h: 800, layout: 'side', crop: 'mode', compare: 'toggle', leave: 'undo', view: 'edit', fill: false, start: {} }, o)
    const root = document.createElement('div')
    root.className = 'ev ev-screen'
    root.tabIndex = 0
    root.setAttribute('aria-label', 'A live screen of the mockup. Click it, then use the keys.')
    host.classList.add(opts.fill ? 'ev-fill-host' : 'ev-fit')
    host.append(root)

    const begin = opts.view === 'edit'
      ? { ev: 0.7, ct: 12, crop: { x: 0.05, y: 0.07, w: 0.86, h: 0.86 }, ratio: '3:2', portrait: false }
      : clone(ZERO)
    const s = Object.assign({
      saved: opts.view === 'edit' ? clone(ZERO) : clone(begin),
      cur: clone(begin),
      tool: 'ev', ptab: 'ev', cropping: false, original: false, hist: [], view: opts.view, from: 'detail',
      toast: null, confirm: false, dragging: false, kept: true, focus: null,
    }, clone(opts.start))
    if (opts.view === 'edit' && !opts.start.hist) s.hist = [clone(ZERO), Object.assign(clone(ZERO), { ev: 0.7 }), Object.assign(clone(ZERO), { ev: 0.7, ct: 12 })]
    if (opts.start.saved) s.cur = clone(s.saved)
    if (s.cropping) s.cropStart = clone(s.cur)

    const phone = () => (opts.fill ? host.clientWidth : opts.w) < 640
    const changes = () => (Math.abs(s.cur.ev - s.saved.ev) > 1e-6) + (s.cur.ct !== s.saved.ct) + !sameCrop(s.cur.crop, s.saved.crop)
    const push = () => { s.hist.push(clone(s.cur)); if (s.hist.length > 200) s.hist.shift() }
    const cropOn = () => opts.crop === 'always' || s.cropping

    // -- Actions --
    const A = {
      adjust(tool, steps) { push(); const g = RANGE[tool]; s.cur[tool] = Number(clamp(s.cur[tool] + steps * g.step, g.min, g.max).toFixed(tool === 'ev' ? 1 : 0)) },
      resetTool() { if (s.cur[s.tool] !== 0) { push(); s.cur[s.tool] = 0 } },
      resetAll() { if (!hasEdits(s.cur)) return; push(); s.cur = clone(ZERO); s.original = false },
      undo() { if (s.hist.length) s.cur = s.hist.pop() },
      crop() { if (opts.crop === 'always') return; s.cropping = true; s.cropStart = clone(s.cur); s.original = false; s.focus = 'h-se' },
      applyCrop() { s.cropping = false; if (phone()) s.ptab = s.tool },
      backCrop() { s.cur.crop = s.cropStart.crop; s.cur.ratio = s.cropStart.ratio; s.cur.portrait = s.cropStart.portrait; s.cropping = false; if (phone()) s.ptab = s.tool },
      ratio(id) {
        if (s.cur.ratio === id) return
        push(); s.cur.ratio = id
        if (id !== 'free') s.cur.crop = refit(s.cur.crop, wanted(s.cur))
      },
      nextRatio() { const i = RATIOS.findIndex((x) => x.id === s.cur.ratio); A.ratio(RATIOS[(i + 1) % RATIOS.length].id) },
      swap() {
        if (ratioOf(s.cur.ratio).r === 1) return
        push(); s.cur.portrait = !s.cur.portrait
        if (s.cur.ratio === 'free') {
          const c = s.cur.crop
          s.cur.crop = refit(c, (c.h * IMG.h) / (c.w * IMG.w) / IMG.r)
        } else s.cur.crop = refit(s.cur.crop, wanted(s.cur))
      },
      resetCrop() { if (isFull(s.cur.crop) && s.cur.ratio === 'original') return; push(); s.cur.crop = clone(FULL); s.cur.ratio = 'original'; s.cur.portrait = false },
      original() { s.original = !s.original; if (s.original && s.cropping) A.applyCrop() },
      save() {
        if (s.cropping) A.applyCrop()
        const n = changes()
        s.prevSaved = clone(s.saved); s.saved = clone(s.cur)
        s.view = s.from; s.original = false; s.confirm = false
        s.toast = n ? { text: `Saved the edits on ${SHOT.file}.`, undo: 'unsave' } : null
      },
      cancel() {
        if (s.confirm) { s.confirm = false; s.focus = 'cancel'; return }
        if (s.cropping) return A.backCrop()
        const n = changes()
        if (!n) { s.view = s.from; s.original = false; s.toast = null; return }
        if (opts.leave === 'twice') { s.confirm = true; s.focus = 'keep-editing'; return }
        s.stash = { cur: clone(s.cur), hist: clone(s.hist) }
        s.cur = clone(s.saved); s.view = s.from; s.original = false
        s.toast = { text: `Discarded ${n} ${n === 1 ? 'change' : 'changes'} on ${SHOT.file}.`, undo: 'reopen' }
      },
      discard() {
        const n = changes()
        s.cur = clone(s.saved); s.confirm = false; s.view = s.from; s.original = false
        s.toast = { text: `Discarded ${n} ${n === 1 ? 'change' : 'changes'} on ${SHOT.file}.` }
      },
      keepEditing() { s.confirm = false; s.focus = 'cancel' },
      toastUndo() {
        const t = s.toast
        if (!t || !t.undo) return
        if (t.undo === 'unsave') {
          s.saved = s.prevSaved; s.cur = clone(s.saved)
          s.toast = { text: hasEdits(s.saved) ? `Undone. ${SHOT.file} has its earlier edits again.` : `Undone. ${SHOT.file} has no edits again.` }
        } else if (t.undo === 'reopen') {
          s.cur = s.stash.cur; s.hist = s.stash.hist; s.view = 'edit'; s.toast = null
        }
      },
      openEdit(from) { s.from = from; s.view = 'edit'; s.cur = clone(s.saved); s.hist = []; s.tool = 'ev'; s.ptab = 'ev'; s.toast = null; s.cropping = false; s.original = false },
      large() { s.view = 'large'; s.toast = null },
      back() { if (s.view === 'large') s.view = 'detail' },
      tab(t) {
        if (t === 'crop') { s.ptab = 'crop'; if (!s.cropping) A.crop() } else { if (s.cropping) A.applyCrop(); s.ptab = t; s.tool = t }
      },
      choose(d) { s.tool = s.tool === 'ev' ? (d > 0 ? 'ct' : 'ev') : (d > 0 ? 'ct' : 'ev') },
    }

    // -- Drawing --
    const headEdit = () => {
      const n = changes()
      const name = `<span class="ev-head-name"><span class="code">${SHOT.no}</span><span class="code shot-file">${SHOT.file}</span></span>`
      if (s.confirm) {
        return `<header class="ev-head">
          <button class="btn btn-secondary label" type="button" data-act="discard" data-focus="discard">Discard ${n} ${n === 1 ? 'change' : 'changes'}</button>
          <button class="btn btn-quiet label" type="button" data-act="keep-editing" data-focus="keep-editing">Keep editing${K('Esc')}</button>
          <p class="caption ev-status">Discarded changes can’t be brought back.</p>
          <div class="ev-head-end"><button class="btn btn-primary label" type="button" data-act="save">Save edits${K('⏎', 'Enter')}</button></div>
        </header>`
      }
      const status = n ? `<p class="ev-status caption" role="status">${n} ${n === 1 ? 'change' : 'changes'} not saved</p>` : '<p class="ev-status caption is-none" role="status">No changes</p>'
      if (phone()) {
        return `<header class="ev-head"><button class="btn btn-quiet label" type="button" data-act="cancel" data-focus="cancel">Cancel</button><div class="ev-head-end"><button class="btn btn-primary label" type="button" data-act="save">Save edits</button></div></header>
        <div class="ev-substatus caption"><span class="code"><span class="shot-no">${SHOT.no}</span><span class="shot-file">${SHOT.file}</span></span>${status.replace('<p class="ev-status caption', '<span class="ev-status caption').replace('</p>', '</span>')}</div>`
      }
      return `<header class="ev-head">
        <button class="btn btn-quiet label" type="button" data-act="cancel" data-focus="cancel">Cancel${K('Esc')}</button>
        ${opts.layout === 'bottom' ? name : ''}
        <div class="ev-head-end">${status}<button class="btn btn-primary label" type="button" data-act="save">Save edits${K('⏎', 'Enter')}</button></div>
      </header>`
    }

    const stageHtml = () => {
      const e = s.cur
      if (s.original && opts.compare === 'split') {
        return `<div class="ev-split">
          <div class="ev-stage" style="--note:26px"><div class="ev-stage-in"><p class="ev-note caption">Original</p>${photoHtml(e, 'original')}</div></div>
          <div class="ev-stage" style="--note:26px"><div class="ev-stage-in"><p class="ev-note caption">Edit</p>${photoHtml(e, 'edit')}</div></div>
        </div>`
      }
      if (s.original) return `<div class="ev-stage" style="--note:26px"><div class="ev-stage-in"><p class="ev-note caption">Showing the original${phone() ? '' : ` <span class="then">Press ${K('\\', 'Backslash')} to show the edit</span>`}</p>${photoHtml(e, 'original')}</div></div>`
      return `<div class="ev-stage"><div class="ev-stage-in">${photoHtml(e, cropOn() ? 'crop' : 'edit')}</div></div>`
    }

    const compareBtn = (phoneBtn) => {
      const label = opts.compare === 'split' ? 'Show side by side' : 'Show original'
      return `<button class="btn btn-secondary label" type="button" data-act="original" data-focus="original" aria-pressed="${s.original}">${label}${phoneBtn ? '' : K('\\', 'Backslash')}</button>`
    }

    const cropTools = (e) => `${ratios(e)}
      <div class="ev-crop-size"><span class="caption">Size</span><span class="code">${cropPx(e.crop)}</span></div>
      ${swapBtn(e)}
      <button class="btn btn-secondary label" type="button" data-act="reset-crop" data-focus="reset-crop">Reset crop${K('⌫', 'Backspace')}</button>
      ${opts.crop === 'mode' ? `<button class="btn btn-secondary label" type="button" data-act="apply-crop" data-focus="apply-crop">Apply crop${K('⏎', 'Enter')}</button>` : ''}`

    const side = () => {
      const e = s.cur
      return `<aside class="ev-side" aria-label="Edits">
        <div class="detail-title"><h1 class="title-1"><span class="shot-no">${SHOT.no}</span>${SHOT.file}</h1><div class="cap-row">${stateWord(s.kept)}</div></div>
        <dl class="facts"><div><dt class="caption">File</dt><dd class="code">${SHOT.file}.JPG</dd></div></dl>
        <section class="ev-sec" aria-label="Light"><h2 class="detail-h caption">Light</h2>
          ${slider(e, 'ev', !s.cropping && s.tool === 'ev')}${slider(e, 'ct', !s.cropping && s.tool === 'ct')}
          ${s.cropping ? '' : '<p class="caption ev-hint-line">Hold ⇧ for steps 5 times as large. ⌫ puts the chosen one back to 0.</p>'}
        </section>
        <section class="ev-sec" aria-label="Crop"><h2 class="detail-h caption">Crop</h2>
          ${cropOn() ? cropTools(e) : `<p class="code">${cropWords(e)}</p><button class="btn btn-secondary label" type="button" data-act="crop" data-focus="crop">Crop photo${K('R')}</button>`}
        </section>
        ${s.cropping ? '' : `<section class="ev-sec" aria-label="Compare"><h2 class="detail-h caption">Compare</h2>${compareBtn()}</section>
        <section class="ev-sec"><button class="btn btn-secondary label" type="button" data-act="reset-all" data-focus="reset-all">Reset edits${K('⇧R', 'Shift R')}</button></section>`}
      </aside>`
    }

    const bottomTools = () => {
      const e = s.cur
      if (s.cropping) {
        return `<div class="ev-tools" aria-label="Crop">${ratios(e)}
          <div class="ev-group">${swapBtn(e)}<button class="btn btn-secondary label" type="button" data-act="reset-crop">Reset crop${K('⌫', 'Backspace')}</button><button class="btn btn-secondary label" type="button" data-act="apply-crop">Apply crop${K('⏎', 'Enter')}</button></div>
          <div class="ev-crop-size"><span class="caption">Size</span><span class="code">${cropPx(e.crop)}</span></div></div>`
      }
      return `<div class="ev-tools" aria-label="Edits">${slider(e, 'ev', s.tool === 'ev')}${slider(e, 'ct', s.tool === 'ct')}
        ${opts.crop === 'always' ? `${ratios(e)}<div class="ev-group">${swapBtn(e)}</div>` : `<div class="ev-group"><div class="ev-crop-size"><span class="caption">Crop</span><span class="code">${cropWords(e)}</span></div><button class="btn btn-secondary label" type="button" data-act="crop">Crop photo${K('R')}</button></div>`}
        <div class="ev-group">${compareBtn()}<button class="btn btn-secondary label" type="button" data-act="reset-all">Reset edits${K('⇧R', 'Shift R')}</button></div></div>`
    }

    const editKeys = () => {
      if (s.confirm) return `<div class="keys" aria-label="Keys">${hint(['⏎'], 'Press the focused button')}${hint(['Esc'], 'Keep editing')}</div>`
      if (s.cropping) {
        return `<div class="keys" aria-label="Keys">${hint(['←', '→', '↑', '↓'], 'Move')}${hint([['⇧', 'Shift']], 'Move further')}${hint(['A'], 'Ratio')}${hint(['O'], 'Swap')}${hint([['⌫', 'Backspace']], 'Reset crop')}${hint([['⏎', 'Enter']], 'Apply')}${hint(['Esc'], 'Back')}</div>`
      }
      return `<div class="keys" aria-label="Keys">${hint(['↑', '↓'], 'Choose')}${hint(['←', '→'], 'Adjust')}${opts.crop === 'mode' ? hint(['R'], 'Crop') : hint(['A'], 'Ratio')}${hint([['\\', 'Backslash']], opts.compare === 'split' ? 'Side by side' : 'Original')}${hint(['Z'], 'Undo')}${hint([['⏎', 'Enter']], 'Save')}${hint(['Esc'], 'Cancel')}${hint(['?'], 'Shortcuts')}</div>`
    }

    const phoneTools = () => {
      const e = s.cur
      const tabs = [['ev', 'Exposure'], ['ct', 'Contrast'], ['crop', 'Crop']]
      const panel = s.ptab === 'crop'
        ? `${ratios(e)}<div class="ev-prow">${swapBtn(e, true)}<button class="btn btn-secondary label" type="button" data-act="reset-crop">Reset crop</button></div>`
        : slider(e, s.ptab, false)
      return `<div class="ev-ptools"><div class="ev-tabs" role="tablist" aria-label="Tools">${tabs.map(([id, name]) =>
        `<button class="ev-tab label" type="button" role="tab" aria-selected="${s.ptab === id}" data-act="tab" data-tab="${id}">${name}</button>`).join('')}</div>${panel}</div>
        <div class="touch">${compareBtn(true)}<button class="btn btn-secondary label" type="button" data-act="reset-all">Reset edits</button></div>`
    }

    const editView = () => {
      if (phone()) return `${headEdit()}${stageHtml()}${phoneTools()}${toastHtml(s.toast, true)}`
      if (opts.layout === 'bottom') return `${headEdit()}<div class="ev-body is-bottom">${stageHtml()}${bottomTools()}</div>${editKeys()}${toastHtml(s.toast)}`
      return `${headEdit()}<div class="ev-body">${stageHtml()}${side()}</div>${editKeys()}${toastHtml(s.toast)}`
    }

    const tagsHtml = (e) => `<span class="tags-bottom"><span class="tag code-small">RAW+JPG</span>${hasEdits(e) ? '<span class="tag code-small">Edited</span>' : ''}</span>`

    const editsFacts = (e) => !hasEdits(e) ? '' : `<section><h2 class="detail-h caption">Edits</h2><dl class="facts">
      ${Math.abs(e.ev) > 1e-6 ? `<div><dt>Exposure</dt><dd class="code">${fmt('ev', e.ev)}</dd></div>` : ''}
      ${e.ct ? `<div><dt>Contrast</dt><dd class="code">${fmt('ct', e.ct)}</dd></div>` : ''}
      ${!isFull(e.crop) ? `<div><dt>Crop</dt><dd class="code">${cropWords(e)}</dd></div>` : ''}</dl></section>`

    const detailView = () => {
      const e = s.saved
      const P = phone()
      const photo = `<figure class="ev-detail-photo" style="--r:${((e.crop.w * IMG.w) / (e.crop.h * IMG.h)).toFixed(4)}" data-act="${P ? '' : 'large'}">${photoHtml(e, 'edit', 'photo')}${tagsHtml(e)}</figure>`
      const sideHtml = `<aside class="detail-side" aria-label="About this shot">
        <div class="detail-title"><h1 class="title-1"><span class="shot-no">${SHOT.no}</span>${SHOT.file}</h1><div class="cap-row">${stateWord(s.kept)}</div></div>
        <dl class="facts"><div><dt class="caption">Score</dt><dd class="code">86</dd></div><div><dt class="caption">Rank in its group</dt><dd class="code">1 of 4</dd></div></dl>
        ${editsFacts(e)}
        <section><h2 class="detail-h caption">Files</h2><ul class="files"><li><span class="code">${SHOT.file}.RAF</span><span class="caption">RAW · 37.2 MB</span></li><li><span class="code">${SHOT.file}.JPG</span><span class="caption">JPG · 11.8 MB</span></li></ul></section>
        ${P ? '' : `<div class="detail-actions"><button class="btn btn-secondary label" type="button">Keep shot${K('P')}</button><button class="btn btn-secondary label" type="button">Clear keep${K('U')}</button><button class="btn btn-secondary label" type="button" data-act="edit" data-focus="edit">Edit shot${K('⇧E', 'Shift E')}</button></div>`}
      </aside>`
      if (P) {
        return `<header class="detail-head"><button class="btn btn-quiet label" type="button">Back to contact sheet</button></header>
          <div class="detail-body"><div class="detail-main">${photo}<div class="shot-nav"><button class="btn btn-secondary label" type="button">Previous shot</button><span class="shot-nav-where caption">1 of 4</span><button class="btn btn-secondary label" type="button">Next shot</button></div></div>${sideHtml}</div>
          <div class="touch"><button class="btn btn-secondary label" type="button">Clear keep</button><button class="btn btn-secondary label" type="button" data-act="edit" data-focus="edit">Edit shot</button></div>${toastHtml(s.toast, true)}`
      }
      return `<header class="detail-head"><button class="btn btn-quiet label" type="button">Back to contact sheet${K('Esc')}</button><p class="detail-where caption">${SHOT.group} · shot ${SHOT.place}</p></header>
        <div class="detail-body"><div class="detail-main">${photo}</div>${sideHtml}</div>
        <div class="keys" aria-label="Keys">${hint(['L', 'H'], 'Next and previous')}${hint(['P'], 'Keep')}${hint(['U'], 'Clear')}${hint(['E'], 'Full screen')}${hint(['Esc'], 'Back')}${hint([['⇧E', 'Shift E']], 'Edit', ' is-new')}${hint(['?'], 'Shortcuts')}${hint(['/'], 'Search')}${hint(['⌘K'], 'Commands')}</div>${toastHtml(s.toast)}`
    }

    const largeView = () => {
      const e = s.saved
      return `<div class="ev-large-stage"><div class="ev-large-photo" style="--r:${((e.crop.w * IMG.w) / (e.crop.h * IMG.h)).toFixed(4)}">${photoHtml(e, 'edit', 'photo')}</div></div>
        <div class="large-bar"><p class="large-id"><span class="code">${SHOT.no}</span><span class="code large-where">${SHOT.file}</span>${stateWord(s.kept)}<span class="caption large-where">Group 8 · 1 of 4</span></p>
        <div class="large-keys"><button class="hint caption" type="button">${K('L')}${K('H')}Next and previous</button><button class="hint caption" type="button">${K('P')}Keep</button><button class="hint caption" type="button">${K('U')}Clear</button><button class="hint caption" type="button" data-act="edit" style="color:var(--ink)">${K('⇧E', 'Shift E')}Edit</button><button class="hint caption" type="button" data-act="back">${K('E')}${K('Esc')}Back</button></div></div>${toastHtml(s.toast)}`
    }

    const render = () => {
      const had = root.contains(document.activeElement) ? (document.activeElement.dataset.focus || 'root') : null
      root.classList.toggle('is-phone', phone())
      root.classList.toggle('is-dragging', s.dragging)
      root.innerHTML = s.view === 'edit' ? editView() : s.view === 'large' ? largeView() : detailView()
      const want = s.focus || had
      s.focus = null
      if (want) {
        const el = want !== 'root' && root.querySelector(`[data-focus="${want}"]`)
        ;(el || root).focus({ preventScroll: true })
      }
      if (opts.readout) {
        const p = root.querySelector('.ev-photo:not(.is-cropping)') || root.querySelector('.ev-photo')
        if (p && s.view === 'edit') opts.readout.textContent = `${opts.w} × ${opts.h} window: the photo is drawn at ${Math.round(p.offsetWidth)} × ${Math.round(p.offsetHeight)} px.`
      }
    }

    // -- Size: a real window, scaled to the width it is given --
    const fit = () => {
      if (opts.fill) { root.style.width = '100%'; root.style.height = '100%'; return render() }
      root.style.width = `${opts.w}px`; root.style.height = `${opts.h}px`
      const k = Math.min(1, host.clientWidth / opts.w)
      root.style.transform = k < 1 ? `scale(${k})` : ''
      host.style.height = `${Math.ceil(opts.h * k)}px`
    }
    new ResizeObserver(() => { fit(); if (opts.fill) render() }).observe(host)

    // -- Keys --
    root.addEventListener('keydown', (ev) => {
      if (ev.metaKey || ev.ctrlKey || ev.altKey) return
      const t = ev.target
      if (t !== root && t.matches('button:not(.ev-handle)') && (ev.key === 'Enter' || ev.key === ' ')) return
      const k = ev.key, sh = ev.shiftKey
      let done = true
      if (s.view !== 'edit') {
        if (k === 'E') A.openEdit(s.view)
        else if (k === 'e' && s.view === 'detail') A.large()
        else if ((k === 'e' || k === 'Escape') && s.view === 'large') A.back()
        else if (k === 'z' && s.toast && s.toast.undo) A.toastUndo()
        else done = false
      } else if (s.confirm) {
        if (k === 'Escape') A.keepEditing(); else done = false
      } else if (s.cropping || (opts.crop === 'always' && t.classList.contains('ev-handle'))) {
        const step = (sh ? 0.05 : 0.01)
        const hd = t.classList.contains('ev-handle') ? t.dataset.h : 'move'
        const mv = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step], h: [-step, 0], l: [step, 0], k: [0, -step], j: [0, step], H: [-step, 0], L: [step, 0], K: [0, -step], J: [0, step] }[k]
        if (mv) { push(); s.cur.crop = dragCrop(s.cur.crop, hd, mv[0], mv[1], s.cur.ratio === 'free' ? null : wanted(s.cur)); s.focus = t.dataset.focus || null }
        else if (k === 'a' || k === 'A') A.nextRatio()
        else if (k === 'o' || k === 'O') A.swap()
        else if (k === 'Backspace' || k === 'Delete') A.resetCrop()
        else if (k === 'Enter' && s.cropping) A.applyCrop()
        else if (k === 'Escape' && s.cropping) A.backCrop()
        else if (k === 'Escape') A.cancel()
        else if (k === 'z') A.undo()
        else done = false
      } else {
        const adj = { ArrowLeft: -1, ArrowRight: 1, h: -1, l: 1, H: -1, L: 1 }[k]
        const pick = { ArrowUp: -1, ArrowDown: 1, k: -1, j: 1, K: -1, J: 1 }[k]
        if (adj) A.adjust(s.tool, adj * (sh ? 5 : 1))
        else if (pick) A.choose(pick)
        else if (k === 'Backspace' || k === 'Delete') A.resetTool()
        else if (k === 'r' && opts.crop === 'mode') A.crop()
        else if ((k === 'a' || k === 'A') && opts.crop === 'always') A.nextRatio()
        else if ((k === 'o' || k === 'O') && opts.crop === 'always') A.swap()
        else if (k === 'R') A.resetAll()
        else if (k === '\\') A.original()
        else if (k === 'z') A.undo()
        else if (k === 'Enter') A.save()
        else if (k === 'Escape') A.cancel()
        else done = false
      }
      if (done) { ev.preventDefault(); render() }
    })

    // -- Presses --
    root.addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-act]')
      if (!b || !b.dataset.act) return
      const act = b.dataset.act
      const map = {
        cancel: A.cancel, save: A.save, crop: A.crop, 'apply-crop': A.applyCrop, swap: A.swap, 'reset-crop': A.resetCrop,
        original: A.original, 'reset-all': A.resetAll, discard: A.discard, 'keep-editing': A.keepEditing, 'toast-undo': A.toastUndo,
        edit: () => A.openEdit(s.view), large: A.large, back: A.back,
        ratio: () => A.ratio(b.dataset.ratio), tab: () => A.tab(b.dataset.tab),
      }
      if (map[act]) { s.focus = s.focus || b.dataset.focus || null; map[act](); render() }
    })

    // -- Drags: a slider's rail, a crop handle, the crop itself --
    root.addEventListener('pointerdown', (ev) => {
      if (s.view !== 'edit') return
      const rail = ev.target.closest('[data-rail]')
      const h = ev.target.closest('[data-h]')
      if (!rail && !h) {
        const sl = ev.target.closest('.ev-slider')
        if (sl && !phone()) { s.tool = sl.dataset.tool; render() }
        return
      }
      ev.preventDefault()
      root.focus({ preventScroll: true })
      push()
      let move
      if (rail) {
        const tool = rail.dataset.rail, g = RANGE[tool]
        s.tool = tool
        move = (pe) => {
          const r = root.querySelector(`[data-rail="${tool}"]`).getBoundingClientRect()
          const v = g.min + clamp((pe.clientX - r.left) / r.width, 0, 1) * (g.max - g.min)
          s.cur[tool] = tool === 'ev' ? Math.round(v * 10) / 10 : Math.round(v)
          render()
        }
      } else {
        const hd = h.dataset.h, c0 = clone(s.cur.crop), x0 = ev.clientX, y0 = ev.clientY
        const box = root.querySelector('[data-photo]').getBoundingClientRect()
        s.dragging = true
        move = (pe) => {
          s.cur.crop = dragCrop(c0, hd, (pe.clientX - x0) / box.width, (pe.clientY - y0) / box.height, s.cur.ratio === 'free' ? null : wanted(s.cur))
          render()
        }
      }
      move(ev)
      const up = () => { s.dragging = false; window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); render() }
      window.addEventListener('pointermove', move)
      window.addEventListener('pointerup', up)
    })

    fit()
    render()
    return { root, state: s, render }
  }

  // ---- Static pieces for the page: the edited shot on the sheet, the keys ----
  const statics = {
    tiles() {
      const e = { ev: 0.7, ct: 12, crop: { x: 0.05, y: 0.07, w: 0.86, h: 0.86 }, ratio: '3:2', portrait: false }
      const tile = (no, file, sym, kept, edited, current, pick) => `<article class="shot${current ? ' is-current' : ''}" aria-label="Shot ${no}, ${file}, ${kept ? 'kept' : 'undecided'}${edited ? ', edited' : ''}">
        <div class="shot-photo"><div class="photo">${edited
          ? cropImg(e)
          : `<svg viewBox="0 0 300 200" aria-hidden="true" focusable="false"><use href="#${sym}"/></svg>`}</div>
        ${kept ? `<svg class="pencil" viewBox="0 0 312 212" preserveAspectRatio="none" aria-hidden="true"><path class="halo" d="${pencilLoop(no * 97)}"/><path class="wax" d="${pencilLoop(no * 97)}" filter="url(#wax)"/></svg>` : ''}
        ${pick ? '<span class="tag tag-pick label-small at-top">Pick</span>' : ''}
        <span class="tags-bottom"><span class="tag code-small">RAW+JPG</span>${edited ? '<span class="tag code-small">Edited</span>' : ''}</span></div>
        <div class="cap"><div class="cap-row"><span class="shot-id code"><span class="shot-no">${no}</span><span class="shot-file">${file}</span></span><span class="score code"><span class="caption">Score</span>${kept ? 86 : 71}</span></div>
        <div class="cap-row">${stateWord(kept)}<span class="rank caption">${kept ? '1 of 4' : '2 of 4'}</span></div></div></article>`
      return `<div class="ev-screen"><div class="ev-sheet" style="--cols:5"><section class="group" style="--n:4" aria-label="Group 8">
        <header class="group-head"><h3 class="title-3">Group 8</h3><span class="group-meta caption">Similar · 4 shots · 14:06</span></header>
        ${tile(28, 'DSCF4133', 'ph-c1', true, true, true, true)}${tile(29, 'DSCF4134', 'ph-c2', false, false)}${tile(30, 'DSCF4135', 'ph-c3', false, false)}${tile(31, 'DSCF4136', 'ph-c4', false, false)}
      </section></div>
      <div class="keys" aria-label="Keys">${hint(['L', 'H'], 'Move')}${hint(['P'], 'Keep')}${hint(['U'], 'Clear')}${hint(['E'], 'Full screen')}${hint([['⏎', 'Enter']], 'Open')}${hint([['⇧E', 'Shift E']], 'Edit', ' is-new')}${hint(['?'], 'Shortcuts')}${hint(['/'], 'Search')}${hint(['⌘K'], 'Commands')}</div></div>`
    },
    sheet() {
      const row = (name, note, keys, isNew = true) => `<li class="ss-row${isNew ? ' is-new' : ''}"><span class="ss-what"><span class="body">${name}</span>${note ? `<span class="caption ss-note">${note}</span>` : ''}</span><span class="ss-keys">${keys}</span></li>`
      const or = '<span class="caption then">or</span>'
      return `<div class="ev-screen"><div class="ss" role="dialog" aria-label="Keyboard shortcuts, the Editing group"><div class="ss-body">
        <section class="ss-group"><h3 class="ss-h caption">Deciding</h3><ul>
          ${row('Edit shot', 'Opens the Edit view of the shot', K('⇧E', 'Shift E'))}
        </ul></section>
        <section class="ss-group"><h3 class="ss-h caption">Editing</h3><ul>
          ${row('Choose exposure or contrast', '', `${K('↑')}${or}${K('↓')}${or}${K('K')}${or}${K('J')}`)}
          ${row('Adjust', 'One step: 0.1 EV, or 5 of contrast', `${K('←')}${or}${K('→')}${or}${K('H')}${or}${K('L')}`)}
          ${row('Adjust further', 'Five steps', `${K('⇧')}<span class="caption then">with</span>${K('←')}${K('→')}`)}
          ${row('Back to 0', 'The chosen one', K('⌫', 'Backspace'))}
          ${row('Crop photo', '', K('R'))}
          ${row('Show original', 'Again to show the edit', K('\\', 'Backslash'))}
          ${row('Reset edits', 'Every edit back to none. Z puts them back', K('⇧R', 'Shift R'))}
          ${row('Undo', 'The last change', K('Z'))}
          ${row('Save edits', '', K('⏎', 'Enter'))}
          ${row('Cancel', 'Leaves without saving. Undo brings the changes back', K('Esc'))}
        </ul></section>
        <section class="ss-group"><h3 class="ss-h caption">Cropping</h3><ul>
          ${row('Move the crop', 'Or the focused handle', `${K('←')}${K('→')}${K('↑')}${K('↓')}`)}
          ${row('Next ratio', 'Free, Original, 3:2, 4:3, 1:1, 16:9', K('A'))}
          ${row('Swap portrait and landscape', '', K('O'))}
          ${row('Reset crop', '', K('⌫', 'Backspace'))}
          ${row('Apply crop', '', K('⏎', 'Enter'))}
          ${row('Back', 'The crop as it was', K('Esc'))}
        </ul></section>
      </div></div></div>`
    },
  }

  const boot = () => {
    if (window.IR_PHOTOS && !document.getElementById('ph-c1')) document.body.insertAdjacentHTML('afterbegin', window.IR_PHOTOS)
    for (const el of document.querySelectorAll('[data-static]')) el.innerHTML = statics[el.dataset.static]()
    for (const el of document.querySelectorAll('[data-ev]')) {
      const o = JSON.parse(el.dataset.ev)
      const ro = el.parentElement.querySelector('[data-readout]')
      if (ro) o.readout = ro
      el.edit = mount(el, o)
    }
  }
  window.EditView = { mount, boot }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot()
})()
