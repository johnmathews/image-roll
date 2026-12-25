/* The Define view of the 261225-tone-curve mockup, drawn live: how a preset looks, with the three
   sliders, a curve and the black and white points. The view is the built one
   (../261225-preset-sliders, option B, whose proto.js this file comes from). `how` is what an
   option changes:
     A  one panel: the curve shows what the sliders and the points do together
     B  tabs: Sliders and Curve, one at a time
     C  the curve alone, with three regions to drag in place of the sliders
   PV.mount(host, cfg) draws one device. The Presets page is drawn without its facts. */
window.PV = (() => {
  // ---- The data: names, pictures and results are made up ---------------------------------------
  const PHOTOS = [
    ['DSCF4103', 'p1', 'A portrait by a window'], ['DSCF4108', 'leaves', 'Leaves'], ['DSCF4112', 'c1', 'A lighthouse at dusk'],
    ['DSCF4116', 's1', 'A street in hard sun'], ['DSCF4121', 'lamp', 'A lamp in a dark room'], ['DSCF4127', 'fruit', 'Market fruit'],
    ['DSCF4131', 'v1', 'A beach'], ['DSCF4134', 'neon', 'Lit signs at night'], ['DSCF4139', 'snow', 'Snow'],
    ['DSCF4142', 'flowers', 'Poppies'], ['DSCF4146', 's3', 'Three people in a street'], ['DSCF4150', 'v2', 'A sailing boat at dusk'],
    ['DSCF4155', 'door', 'An orange door'], ['DSCF4158', 'grey', 'Grey buildings'], ['DSCF4163', 'wood', 'A path in a wood'],
  ].map(([file, scene, alt], i) => ({ file, scene, alt, i }))
  const DEFS = [
    { id: 'mono', name: 'Soft mono', off: { lamp: 4 }, saved: { s: 15, c: 30, h: -20 } },
    { id: 'warm', name: 'Warm evening', off: { flowers: 4, door: 4 } },
  ]
  const jobOf = (d, p) => ({ scene: p.scene, look: d.id, engine: d.off[p.scene] || 0.8 + (p.i % 5) * 0.2, shadows: d.off[p.scene] ? 0.12 : 0.02, profile: d.off[p.scene] ? 0.2 : 0.02 })
  const resultOf = (m) => (m.median > 6 || m.p95 > 16 ? 'badly' : m.median > 3 || m.p95 > 8 ? 'fails' : 'passes')
  const PRESETS = DEFS.map((d) => {
    const photos = PHOTOS.map((p) => ({ ...p, job: jobOf(d, p), state: resultOf(window.PV_SCORES[`${d.id}/${p.file}`]) }))
    const n = (s) => photos.filter((x) => x.state === s).length
    const fails = n('badly') > 0 || n('fails') + n('badly') > 3
    return { ...d, photos, verdict: [fails ? 'Fails' : 'Passes', fails ? `${n('badly')} badly` : `${n('passes')} of 15`] }
  })
  const WORD = { badly: 'Fails badly', fails: 'Fails', passes: 'Passes' }
  const presetOf = (id) => PRESETS.find((p) => p.id === id)

  // ---- Parts -----------------------------------------------------------------------------------
  const { ZERO, same } = TN
  const btn = (label, act, o = {}) => `<button class="btn btn-${o.kind || 'secondary'} label" type="button" data-act="${act}"${o.pressed === undefined ? '' : ` aria-pressed="${o.pressed}"`}${o.off ? ' disabled' : ''}>${label}${o.key ? `<kbd class="kbd-desk">${o.key}</kbd>` : ''}</button>`
  const tag = (word) => word === 'Passes' ? '<span class="tag tag-pass label-small">Passes</span>' : `<span class="tag tag-fail label-small">${word}</span>`
  function shell(st, main) {
    const side = st.w >= 1000 ? `<div class="side"><p class="side-name title-2">image-roll</p>
      <nav aria-label="Rolls"><p class="rolls-h caption">Rolls</p><ul class="rolls"><li><span class="roll"><span class="roll-name code">2026-12-11_demo_01</span><span class="roll-meta caption">43 shots · in review</span></span></li></ul></nav>
      <div class="side-acct"><ul><li><span class="acct-row" aria-current="page">Presets</span></li><li><span class="acct-row">Profile</span></li><li><span class="acct-row">Settings</span></li><li><span class="acct-row">Log out</span></li></ul></div></div>`
      : '<div class="side-narrow"><p class="title-2">image-roll</p><span class="label">Rolls</span><span class="label">Search</span><span class="label">Commands</span></div>'
    return `${side}<div class="main">${main}</div>`
  }

  // ---- The panel -------------------------------------------------------------------------------
  const SLIDERS = [['s', 'Shadows', 'Right makes the dark parts lighter.'], ['c', 'Midtone contrast', 'Right spreads the middle greys further apart.'], ['h', 'Highlights', 'Left makes the bright parts darker.']]
  const signed = (v) => (v > 0 ? `+${v}` : v < 0 ? `−${-v}` : '0')
  const value = (v, was) => `${signed(v)}${v === was ? '' : ` <span class="dim">· was ${signed(was)}</span>`}`
  const place100 = (v) => (v + 100) / 200
  const fill = (v) => `--lo:${Math.min(0.5, place100(v))};--hi:${Math.max(0.5, place100(v))}`
  const adjusted = (st, p) => !same(st.saved[p.id], st.zero)
  const sliders = (st) => `<section class="part-sliders" data-part="sliders" aria-labelledby="${st.uid}-sl"><h3 class="title-3${st.how === 'A' ? ' sr-only' : ''}" id="${st.uid}-sl">Sliders</h3>${SLIDERS.map(([k, name, hint]) => `<div class="adj" data-row="${k}"><div class="adj-top"><label for="${st.uid}-${k}">${name}</label><span class="code" data-val="${k}"></span></div>
      <span class="wslider"><input type="range" id="${st.uid}-${k}" min="-100" max="100" data-adj="${k}" aria-describedby="${st.uid}-${k}-hint"><i class="adj-zero" aria-hidden="true"></i></span>
      <p class="caption dim adj-hint${st.how === 'A' ? ' sr-only' : ''}" id="${st.uid}-${k}-hint">${hint}</p></div>`).join('')}</section>`
  function said(st, p) {
    if (st.justSaved) return `Saved for every photo with ${p.name}.`
    return same(st.draft[p.id], st.saved[p.id]) ? (adjusted(st, p) ? 'Saved.' : 'No change yet.') : 'Not saved yet.'
  }
  /* Which parts have a tab. A panel beside the photos shows all of A and C at once. */
  const tabsOf = (st) => {
    const all = st.how === 'C' ? [['curve', 'Curve'], ['clipping', 'Clipping']] : [['sliders', 'Sliders'], ['curve', 'Curve'], ['clipping', 'Clipping']]
    return st.w < 640 ? all : st.how === 'B' ? all.slice(0, 2) : []
  }
  function panel(st, p) {
    const o = { uid: st.uid, phone: st.w < 640, regions: st.how === 'C', of: st.big ? st.file : 'all 15 photos', dash: null }
    const tabs = tabsOf(st)
    return `<section class="adjust how-${st.how}" aria-label="Look">
      ${tabs.length ? `<div class="cv-tabs" role="tablist" aria-label="Look">${tabs.map(([id, name]) => `<button class="cv-tab label" type="button" role="tab" data-tab="${id}" aria-selected="${st.tab === id}" tabindex="${st.tab === id ? 0 : -1}">${name}</button>`).join('')}</div>` : ''}
      ${CV.curve(o)}${st.how === 'C' ? '' : sliders(st)}${CV.clipping(o)}
      <div class="adjust-foot"><div class="adjust-acts">${btn('Hold to see without', 'bare', { pressed: false })}${btn('Reset all', 'zero')}${btn('Save changes', 'save', { kind: 'primary' })}</div>
      <p class="caption-strong adjust-said" role="status" data-part="said">${said(st, p)}</p>
      <p class="caption dim adjust-note">For every photo with ${p.name}. Its scores, Passes and Fails stay as they are.</p></div></section>`
  }

  // ---- The photos ------------------------------------------------------------------------------
  const label = (st) => st.show === 'lightroom' ? 'Lightroom' : st.clip ? 'Clipping' : !st.bare && !same(st.draft[st.preset], st.zero) ? 'image-roll, adjusted' : 'image-roll'
  const ours = (x, size) => `<canvas data-ours="${x.file}" data-size="${size}" width="3" height="2" role="img" aria-label="${x.alt}, rendered by image-roll"></canvas>`
  const theirs = (x, size) => `<img data-lr="${x.file}" data-size="${size}" alt="${x.alt}, exported from Lightroom" draggable="false">`
  const pairs = (p) => `<div class="pairs" role="group" aria-label="Photos">${p.photos.map((x) => `<button class="pair" type="button" data-big="${x.file}" aria-label="Open ${x.file}">${theirs(x, 'small')}${ours(x, 'small')}<span class="pair-name"><span class="code-small">${x.file}</span>${x.state === 'passes' ? '<span class="caption dim">Passes</span>' : tag(WORD[x.state])}</span></button>`).join('')}</div>`
  const isDuo = (st) => st.open && st.big && st.side && st.w >= 640
  const pane = (st, x, which) => `<figure class="pane-photo"><div class="view is-ours">${which === 'lightroom' ? '' : ours(x, 'large')}</div>${which === 'ours' ? '' : `<div class="view is-lightroom">${theirs(x, 'large')}</div>`}<figcaption class="tag code-small"${which === 'lightroom' ? '' : ' data-part="which"'}>${which === 'lightroom' ? 'Lightroom' : label(st)}</figcaption></figure>`
  const single = (st, x) => `<div class="single" data-show="${st.show}">${pane(st, x)}</div>`
  const duo = (st, x) => `<div class="duo"><div class="single" data-show="lightroom">${pane(st, x, 'lightroom')}</div><div class="single" data-show="ours">${pane(st, x, 'ours')}</div></div>`

  function viewer(st) {
    const p = presetOf(st.preset); const all = p.photos
    const x = all.find((y) => y.file === st.file); const i = all.indexOf(x)
    const phone = st.w < 640
    const step = `<div class="shot-nav">${btn('Previous photo', 'prev', { off: i === 0 })}<span class="caption dim">${i + 1} of ${all.length}</span>${btn('Next photo', 'next', { off: i === all.length - 1 })}</div>`
    if (!st.open) {
      const [word, count] = p.verdict
      const title = `<div class="view-title is-two"><h2 class="title-1" tabindex="-1" data-title><span class="line">${p.name} ${tag(word)}<span class="caption dim">${count}${adjusted(st, p) ? ' · adjusted' : ''}</span></span> <span class="line"><span class="shot-file">${x.file}</span> ${tag(WORD[x.state])}</span></h2>${btn('Define preset', 'open', { key: 'A' })}</div>`
      const pick = `<div class="pick pick-presets" role="group" aria-label="Presets"><span class="pick-h caption">Presets</span>${PRESETS.map((q) => `<button class="btn btn-quiet label" type="button" data-preset-to="${q.id}" aria-pressed="${q.id === st.preset}"><span>${q.name}</span><span class="caption dim">${q.verdict.join(' ')}${adjusted(st, q) ? ' · adjusted' : ''}</span></button>`).join('')}</div>`
      return `<div class="viewer">${pick}${title}${single(st, x)}${step}</div>`
    }
    const zoom = `<span class="zoom">${btn('Zoom in', 'in', { kind: 'quiet', key: '+', off: st.z >= 8 })}${btn('Zoom out', 'out', { kind: 'quiet', key: '−', off: st.z <= 1 })}${btn('Fit', 'fit', { kind: 'quiet', key: '0', off: st.z === 1 })}<span class="caption dim">${st.z}×</span></span>`
    const body = st.big ? `<div class="define-main"><div class="define-bar">${btn('Show all photos', 'all')}<span><span class="code">${x.file}</span> ${tag(WORD[x.state])}</span>${phone ? '' : step}</div>${isDuo(st) ? duo(st, x) : single(st, x)}${phone ? step : ''}<div class="tools" role="group" aria-label="View">${phone ? '' : btn('Side by side', 'side', { pressed: st.side, key: 'S' })}${btn('Show Lightroom', 'flip', { pressed: st.show === 'lightroom', key: 'F', off: isDuo(st) })}${zoom}</div></div>`
      : `<div class="define-main"><p class="caption dim">Lightroom above, image-roll with your changes below. Press a photo to see it large.</p>${pairs(p)}</div>`
    return `<div class="viewer define${st.big ? ' is-big' : ''}">${body}${panel(st, p)}</div>`
  }
  function head(st) {
    const p = presetOf(st.preset); const [word, count] = p.verdict
    if (!st.open) return '<header class="head"><div class="head-title"><p class="crumb caption">Presets</p><h1 class="title-1">lightroom-exports</h1></div></header>'
    return `<header class="head"><div class="head-title"><p class="crumb caption">Presets</p><h1 class="title-1 line" tabindex="-1" data-title>Define ${p.name} ${tag(word)}<span class="caption dim">${count}${adjusted(st, p) ? ' · adjusted' : ''}</span></h1></div>${btn('Back to presets', 'close', { kind: 'quiet', key: 'Esc' })}</header>`
  }
  const toast = (st) => st.toast ? `<div class="toast" role="status"><span>${st.toast}</span>${st.undo ? btn('Undo', 'undo', { key: 'Z' }) : ''}</div>` : ''
  const hints = (list) => `<footer class="keys">${list.map(([ks, w]) => `<span class="key caption">${ks.map((k) => `<kbd>${k}</kbd>`).join('')}${w}</span>`).join('')}</footer>`
  const END = [[['C'], 'Clipping'], [['Z'], 'Undo'], [['Esc'], 'Back'], [['/'], 'Search'], [['⌘K'], 'Commands']]
  const keysBar = (st) => st.w < 640 ? '' : hints(!st.open ? [[['A'], 'Define'], ...END.slice(3)] : st.big ? [[['S'], 'Side by side'], [['F'], 'Switch, or hold to look'], [['L', 'H'], 'Photo'], [['+', '−', '0'], 'Zoom'], ...END] : END)

  /* Draws what a device shows: at a small size while something moves, at the full one after it.
     Only the last order given is drawn. */
  function painter(paint) {
    let order = 0; let later = 0; let asked = false; let quick = false
    const run = async (fast) => { const mine = ++order; await paint(fast, () => mine !== order) }
    return (fast) => {
      clearTimeout(later)
      quick = fast
      if (!asked) { asked = true; requestAnimationFrame(() => { asked = false; run(quick) }) }
      if (fast) later = setTimeout(() => run(false), 180)
    }
  }
  const pictures = new Map()
  const picture = (job, size) => { const k = size + JSON.stringify(job); if (!pictures.has(k)) pictures.set(k, PX[size](job)); return pictures.get(k) }
  const quarter = new Map()
  /* A picture at half its size, or at a quarter of the pixels, for what must follow a finger. */
  async function half(pic) {
    if (!quarter.has(pic)) {
      const w = pic.w >> 1; const h = pic.h >> 1; const rgb = new Float32Array(w * h * 3)
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) for (let k = 0; k < 3; k++) rgb[(y * w + x) * 3 + k] = pic.rgb[(y * 2 * pic.w + x * 2) * 3 + k]
      quarter.set(pic, { w, h, rgb })
    }
    return quarter.get(pic)
  }

  // ---- Behaviour -------------------------------------------------------------------------------
  let count = 0
  function mount(host, cfg) {
    const st = { uid: `d${++count}`, how: 'A', tab: 'curve', w: 1280, preset: 'warm', file: 'DSCF4146', show: 'ours', z: 1, x: 0.5, y: 0.5, open: true, big: false, side: true, bare: false, clip: false, over: false, chosen: 1, past: [], ...cfg }
    const suit = (set) => (st.how === 'C' ? CV.regional({ ...ZERO, ...set }) : { ...ZERO, ...set })
    st.zero = suit({})
    st.saved = Object.fromEntries(DEFS.map((d) => [d.id, suit(d.saved)]))
    st.draft = { ...st.saved, ...(cfg.draft && { [st.preset]: suit(cfg.draft) }) }
    st.chosen = Math.min(st.chosen, st.draft[st.preset].pts.length + 1)
    const preset = () => presetOf(st.preset)
    const current = () => preset().photos.find((x) => x.file === st.file)
    const dev = document.createElement('div')
    dev.className = `pc-device${st.w < 640 ? ' is-phone' : st.w < 1000 ? ' is-mid' : ''}`
    dev.style.width = `${st.w}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    if (!cfg.global) { dev.tabIndex = 0; dev.setAttribute('role', 'region'); dev.setAttribute('aria-label', `Option ${st.how}, a preset, ${st.w < 640 ? 'phone' : 'desktop'}, live`) }
    const $ = (q) => dev.querySelector(q)
    const set = () => st.draft[st.preset]
    const dirty = () => !same(set(), st.saved[st.preset])

    /* In B the curve shows its points alone: the sliders are on the other tab. */
    const view = () => {
      const s = set(); const slid = TN.slide(s)
      const under = st.how === 'B' ? TN.PLAIN : slid
      return { set: s, under, total: TN.lay(under, s), before: st.before, after: st.after, was: st.saved[st.preset], whose: 'each', regions: st.how === 'C', chosen: Math.min(st.chosen, s.pts.length + 1), clip: st.clip, plain: same({ ...s, black: 0, white: 0, s: 0, c: 0, h: 0 }, st.zero) }
    }
    const paint = painter(async (fast, stale) => {
      const p = preset(); const s = st.bare ? ZERO : set(); const t = TN.curveOf(s)
      const show = st.clip ? (st.over ? 'over' : 'grey') : 'photo'
      const shown = [...dev.querySelectorAll('[data-ours]')]
      const got = []
      for (const c of shown) {
        const x = p.photos.find((y) => y.file === c.dataset.ours)
        const whole = await TN.base(x.job, c.dataset.size)
        const pic = fast ? await half(whole) : whole
        if (stale()) return
        got.push(TN.render(pic, p.id, s, t, { canvas: c, show }))
      }
      const all = await Promise.all((st.big || !st.open ? [current()] : p.photos).map((x) => TN.base(x.job, 'small').then(half)))
      if (stale()) return
      st.before = TN.sum(all.map((pic) => TN.render(pic, p.id, ZERO, TN.PLAIN, { step: 2 })))
      st.after = got.length ? TN.sum(got) : st.before
      if (st.open) CV.update(dev, view())
      dev.dataset.painted = String(Number(dev.dataset.painted || 0) + 1)
    })

    function draw(focus) {
      const top = $('.scroll')?.scrollTop || 0
      const had = dev.contains(document.activeElement)
      dev.innerHTML = shell(st, `<div class="scroll" tabindex="-1">${head(st)}${viewer(st)}</div>${toast(st)}${keysBar(st)}`)
      $('.scroll').scrollTop = top
      place(); tab(); refresh()
      for (const img of dev.querySelectorAll('[data-lr]')) picture(preset().photos.find((y) => y.file === img.dataset.lr).job, img.dataset.size).then((r) => { img.src = r.lightroom })
      if (focus) $(focus)?.focus({ preventScroll: true })
      if (had && !dev.contains(document.activeElement)) $('[data-title]').focus({ preventScroll: true })
    }
    /* What a move changes, with nothing drawn again, so what moves keeps its focus. */
    function refresh(fast) {
      const words = $('[data-part="which"]')
      if (words) words.textContent = label(st)
      paint(!!fast)
      if (!st.open) return
      const p = preset(); const s = set()
      for (const [k] of SLIDERS) {
        const input = $(`[data-adj="${k}"]`); const was = st.saved[p.id][k]
        if (!input) continue
        input.value = s[k]; input.style.cssText = fill(s[k])
        input.setAttribute('aria-valuetext', s[k] === was ? signed(s[k]) : `${signed(s[k])}, was ${signed(was)}`)
        $(`[data-val="${k}"]`).innerHTML = value(s[k], was)
      }
      CV.update(dev, view())
      $('[data-act="save"]').disabled = !dirty()
      $('[data-act="zero"]').disabled = $('[data-act="bare"]').disabled = same(s, st.zero)
      $('[data-act="bare"]').setAttribute('aria-pressed', String(st.bare))
      const el = $('[data-part="said"]')
      if (el.textContent !== said(st, p)) el.textContent = said(st, p)
    }
    function tab() {
      if (!st.open) return
      const tabs = tabsOf(st)
      for (const [id] of tabs) $(`[data-part="${id}"]`).hidden = st.tab !== id
      for (const b of dev.querySelectorAll('[data-tab]')) { const on = b.dataset.tab === st.tab; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1 }
    }
    if (!tabsOf(st).some(([id]) => id === st.tab) && tabsOf(st).length) st.tab = tabsOf(st)[0][0]

    /* One step back for each move: a drag, a run of the same key within a second, one press. */
    let last = { kind: '', at: 0 }
    function change(next, kind) {
      if (same(next, set()) && next.pts.length === set().pts.length) return
      const now = performance.now()
      if (!(kind === 'drag' || (/^(slide|key|type)/.test(kind) && kind === last.kind && st.chosen === last.point && now - last.at < 1000))) st.past.push(set())
      last = { kind, at: now, point: st.chosen }
      st.draft[st.preset] = next; st.justSaved = false
      if (st.toast) { st.toast = st.undo = null; $('.toast')?.remove() }
      refresh(true)
    }
    const tell = (text, undo) => { st.toast = text; st.undo = undo; $('.toast')?.remove(); $('.main').insertAdjacentHTML('beforeend', toast(st)); clear() }
    /* Where the panel is at the foot, the message stands above it. */
    const clear = () => { const t = $('.toast'); if (t && st.open && (st.w < 640 || st.big)) t.style.bottom = `${$('.adjust').offsetHeight + (st.w < 640 ? 8 : 60)}px` }
    CV.wire(dev, {
      view, refresh, phone: () => st.w < 640, plain: () => ({ pts: st.zero.pts, lo: null, hi: null }),
      change, choose: (i) => { st.chosen = i; CV.update(dev, view()) },
      act: (name, next, what) => { const was = set(); change(next, 'press'); tell(name === 'remove' ? `Removed ${what.toLowerCase()}.` : 'Reset the curve.', { draft: was, preset: st.preset, file: st.file, big: st.big }) },
    })
    /* Leaving with changes that are not saved puts them back, and Undo returns to them. */
    function leave() {
      st.toast = st.undo = null
      if (st.open && dirty()) {
        st.undo = { preset: st.preset, file: st.file, draft: set(), big: st.big }
        st.toast = `Left ${preset().name}’s changes unsaved.`
        st.draft[st.preset] = st.saved[st.preset]
      }
      st.past = []; st.open = st.big = st.justSaved = st.bare = st.clip = false
    }
    function place() {
      const m = 0.5 / st.z
      st.x = Math.min(1 - m, Math.max(m, st.x)); st.y = Math.min(1 - m, Math.max(m, st.y))
      for (const v of dev.querySelectorAll('.pane-photo')) { v.style.setProperty('--z', st.z); v.style.setProperty('--x', `${(0.5 - st.x) * 100}%`); v.style.setProperty('--y', `${(0.5 - st.y) * 100}%`) }
    }
    function show(which) {
      st.show = which
      if (!$('.single[data-show]') || isDuo(st)) return
      $('.single').dataset.show = which
      $('[data-part="which"]').textContent = label(st)
      $('[data-act="flip"]')?.setAttribute('aria-pressed', String(which === 'lightroom'))
    }
    let held = null
    const down = () => { if (!held && !isDuo(st)) { held = { at: performance.now(), was: st.show }; show(st.show === 'ours' ? 'lightroom' : 'ours') } }
    const up = (always) => { if (!held) return; const h = held; held = null; if (always || performance.now() - h.at > 300) show(h.was) }
    function step(by, focus) { const all = preset().photos; const x = all[all.findIndex((y) => y.file === st.file) + by]; if (x) { st.file = x.file; st.show = 'ours'; st.z = 1; draw(focus) } }
    const zoom = (z, act) => { st.z = Math.min(8, Math.max(1, z)); draw(`[data-act="${act}"]`) }
    const acts = {
      open: () => { st.open = true; st.toast = null; st.show = 'ours'; draw('[data-title]'); $('.scroll').scrollTop = 0 },
      close: () => { leave(); draw('[data-act="open"]'); $('.scroll').scrollTop = 0 },
      undo: () => { const u = st.undo; if (u) { Object.assign(st, { preset: u.preset, file: u.file, big: u.big, toast: null, undo: null, open: true }); st.draft[u.preset] = u.draft; st.past.pop() } else if (st.past.length) { st.draft[st.preset] = st.past.pop(); st.justSaved = false } else return; st.chosen = Math.min(st.chosen, set().pts.length + 1); if (u) draw('[data-title]'); else refresh() },
      save: () => { st.saved = { ...st.saved, [st.preset]: set() }; st.justSaved = true; st.toast = st.undo = null; draw('[data-title]') },
      zero: () => { const was = set(); change({ ...st.zero }, 'press'); st.chosen = 0; refresh(); tell(`Reset ${preset().name}.`, { draft: was, preset: st.preset, file: st.file, big: st.big }); (dev.querySelector('.cv-tab[aria-selected="true"]') || $('[data-pt="0"]')).focus({ preventScroll: true }) },
      clip: () => { st.clip = !st.clip; if (st.clip) st.show = 'ours'; show(st.show); refresh() },
      all: () => { const f = st.file; st.big = false; st.show = 'ours'; draw(`[data-big="${f}"]`); $(`[data-big="${f}"]`).scrollIntoView({ block: 'nearest' }) },
      side: () => { st.side = !st.side; st.show = 'ours'; draw('[data-act="side"]') },
      in: () => zoom(st.z * 2, 'in'), out: () => zoom(st.z / 2, 'out'), fit: () => zoom(1, 'fit'),
      prev: () => step(-1, '[data-act="prev"]'), next: () => step(1, '[data-act="next"]'),
    }
    dev.addEventListener('click', (e) => {
      const b = e.target.closest('button')
      if (!b || b.disabled) return
      if (b.dataset.tab) { st.tab = b.dataset.tab; tab(); return }
      if (b.dataset.presetTo) { leave(); st.preset = b.dataset.presetTo; st.chosen = 0; draw(`[data-preset-to="${st.preset}"]`); return }
      if (b.dataset.big) { st.file = b.dataset.big; st.big = true; draw('[data-act="all"]'); $('.scroll').scrollTop = 0; return }
      if (b.dataset.act === 'flip') { if (e.detail === 0) show(st.show === 'ours' ? 'lightroom' : 'ours'); return }
      if (b.dataset.act !== 'bare') acts[b.dataset.act]?.()
    })
    dev.addEventListener('input', (e) => { if (e.target.matches('[data-adj]')) change({ ...set(), [e.target.dataset.adj]: Number(e.target.value) }, `slide-${e.target.dataset.adj}`) })
    dev.addEventListener('pointerdown', (e) => { if (!e.button && (e.target.closest('[data-act="flip"]:not(:disabled)') || e.target.closest('figure.pane-photo'))) down() })
    const bare = (on) => { if (st.bare !== on) { st.bare = on; refresh() } }
    dev.addEventListener('pointerdown', (e) => { if (!e.button && e.target.closest('[data-act="bare"]:not(:disabled)')) bare(true) })
    for (const n of ['pointerup', 'pointercancel', 'blur']) addEventListener(n, () => { up(n !== 'pointerup'); bare(false) })
    dev.addEventListener('keyup', (e) => { if (e.key === ' ') bare(false) })
    dev.addEventListener('contextmenu', (e) => { if (e.target.closest('.pane-photo, .cv-graph')) e.preventDefault() })
    dev.addEventListener('keydown', (e) => {
      if (e.key === ' ' && e.target.matches('[data-act="bare"]')) { e.preventDefault(); bare(true) }
      if (e.target.matches('[data-tab]') && ['ArrowLeft', 'ArrowRight'].includes(e.key)) {
        const ids = tabsOf(st).map(([id]) => id); const n = ids.length
        st.tab = ids[(ids.indexOf(st.tab) + (e.key === 'ArrowRight' ? 1 : n - 1)) % n]; tab(); $(`[data-tab="${st.tab}"]`).focus({ preventScroll: true })
        e.preventDefault(); e.stopPropagation()
      }
    })
    const keys = cfg.global ? document : dev
    keys.addEventListener('keydown', (e) => {
      if (!dev.isConnected || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || (e.shiftKey && e.key !== '+')) return
      const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
      if (e.target.matches?.('input') && (k.startsWith('Arrow') || (e.target.type === 'number' && /^[0-9-]$/.test(k)))) return
      const act = (name) => () => { const b = $(`[data-act="${name}"]`); if (b && !b.disabled) acts[name]() }
      const big = { s: act('side'), l: () => step(1, '[data-title]'), h: () => step(-1, '[data-title]'), '+': act('in'), '=': act('in'), '-': act('out'), 0: act('fit'), f: () => { if (!e.repeat) down() } }
      const run = { ...(st.open ? { c: acts.clip, z: acts.undo, Escape: act('close') } : { a: act('open'), z: acts.undo }), ...(st.open && st.big ? big : {}) }[k]
      if (run) { e.preventDefault(); run() }
    })
    keys.addEventListener('keyup', (e) => { if (e.key.toLowerCase() === 'f') up() })

    host.append(dev)
    draw()
    for (const a of cfg.then || []) acts[a]()
    return dev
  }

  /* Scale each .pc-fit's device to the fit's width; the device stays live inside. */
  function fit() {
    for (const f of document.querySelectorAll('.pc-fit')) {
      const dev = f.querySelector('.pc-device')
      if (!dev) continue
      const s = Math.min(1, f.clientWidth / parseFloat(dev.style.width))
      dev.style.transformOrigin = '0 0'
      dev.style.transform = `scale(${s})`
      f.style.height = `${dev.offsetHeight * s}px`
    }
  }
  function mountAll() {
    for (const el of document.querySelectorAll('[data-screen]')) { const { view, ...cfg } = JSON.parse(el.dataset.screen); (view === 'edit' ? window.EV : window.PV).mount(el, cfg) }
    fit()
    addEventListener('resize', fit)
    document.documentElement.dataset.ready = 'yes'
  }
  return { mount, mountAll, presetOf, painter, half, btn, hints, signed, fill }
})()
