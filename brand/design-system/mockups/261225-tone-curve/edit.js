/* The Edit view of the 261225-tone-curve mockup, drawn live: one photo with a preset, and its own
   curve on top of the preset's. The layout is the decided one (../261216-edit-view, 1A). Crop is
   drawn and does nothing here: it is settled there. EV.mount(host, cfg) draws one device. */
window.EV = (() => {
  const { ZERO, same, N } = TN
  const { btn, signed, fill, painter, half, presetOf } = PV
  const NONE = { ...ZERO, black: null, white: null } // null: the preset's own point
  const LIGHT = [['ev', 'Exposure', -20, 20, 'Right makes the whole photo lighter.'], ['ct', 'Contrast', -100, 100, 'Right spreads all tones further apart.']]
  const say = (k, v) => (k === 'ev' ? `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v / 10).toFixed(1)} EV` : signed(v))
  const PRESET_SET = { ...ZERO, s: 15, c: 20, h: -20, lo: 30 / 255, hi: 236 / 255, black: 0.5 }

  let count = 0
  function mount(host, cfg) {
    const st = { uid: `e${++count}`, how: 'A', tab: 'curve', w: 1280, preset: 'warm', file: 'DSCF4146', original: false, clip: false, over: false, chosen: 1, past: [], row: 'ev', ...cfg }
    const p = presetOf(st.preset); const x = p.photos.find((y) => y.file === st.file)
    const from = { ...ZERO, ...PRESET_SET, ...cfg.from }
    const base = TN.curveOf(from) // the preset's curve: this photo's lies on top of it
    const PLACES = [0.24, 0.5, 0.76]
    const zero = st.how === 'C' ? { ...NONE, pts: PLACES.map((a) => [TN.at(base, a), TN.at(base, a)]) } : NONE
    st.saved = zero
    st.cur = { ...zero, ...cfg.draft }
    if (st.how === 'C' && cfg.draft?.pts?.length !== 3) st.cur.pts = zero.pts
    const phone = st.w < 640
    const dev = document.createElement('div')
    dev.className = `pc-device ev${phone ? ' is-phone' : ''}`
    dev.style.width = `${st.w}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    if (!cfg.global) { dev.tabIndex = 0; dev.setAttribute('role', 'region'); dev.setAttribute('aria-label', `Option ${st.how}, one photo, ${phone ? 'phone' : 'desktop'}, live`) }
    const $ = (q) => dev.querySelector(q)
    // A black or white point of this photo takes the place of the preset's: the darkest tones can
    // only be clipped once, before the look. A curve is added to the preset's.
    const whole = (s) => ({ ...s, black: s.black ?? from.black, white: s.white ?? from.white })
    const view = () => ({ set: whole(st.cur), under: base, total: TN.lay(base, st.cur), dash: { table: base, name: p.name }, before: st.before, after: st.after, was: { black: from.black, white: from.white }, wasName: p.name, whose: 'this', regions: st.how === 'C', chosen: Math.min(st.chosen, st.cur.pts.length + 1), clip: st.clip, plain: same({ ...st.cur, black: null, white: null, ev: 0, ct: 0 }, zero) })
    const changes = () => ['ev', 'ct', 'black', 'white'].filter((k) => st.cur[k] !== st.saved[k]).length + (same({ ...st.cur, ev: 0, ct: 0, black: 0, white: 0 }, { ...st.saved, ev: 0, ct: 0, black: 0, white: 0 }) ? 0 : 1)

    const light = () => `<section class="part-light" data-part="light" aria-labelledby="${st.uid}-li"><h3 class="fact-h caption" id="${st.uid}-li">Light</h3>${LIGHT.map(([k, name, min, max, hint]) => `<div class="adj" data-row="${k}"><div class="adj-top"><label for="${st.uid}-${k}">${name}</label><span class="code" data-val="${k}"></span></div><span class="wslider"><input type="range" id="${st.uid}-${k}" min="${min}" max="${max}" step="${k === 'ev' ? 1 : 5}" data-adj="${k}" aria-describedby="${st.uid}-${k}-hint"><i class="adj-zero" aria-hidden="true"></i></span><p class="caption dim adj-hint sr-only" id="${st.uid}-${k}-hint">${hint}</p></div>`).join('')}</section>`
    const crop = `<section class="part-crop" data-part="crop" aria-label="Crop"><h3 class="fact-h caption">Crop</h3><p class="code">Not cropped</p>${btn('Crop photo', 'crop', { key: 'R' })}</section>`
    const tabs = phone ? [['light', 'Light'], ['curve', 'Curve'], ['clipping', 'Clipping'], ['crop', 'Crop']] : st.how === 'B' ? [['light', 'Light'], ['curve', 'Curve']] : []
    if (tabs.length && !tabs.some(([id]) => id === st.tab)) st.tab = tabs[0][0]
    const tablist = tabs.length ? `<div class="cv-tabs" role="tablist" aria-label="Tools">${tabs.map(([id, name]) => `<button class="cv-tab label" type="button" role="tab" data-tab="${id}">${name}</button>`).join('')}</div>` : ''
    const o = { uid: st.uid, phone, regions: st.how === 'C', of: st.file, dash: p.name, small: true }
    const original = btn('Show original', 'original', { pressed: false, key: '\\' })
    const reset = btn('Reset edits', 'reset', { key: '⇧R' })
    const save = btn('Save edits', 'save', { kind: 'primary', key: '⏎' })
    dev.innerHTML = `<div class="ev-main"><header class="ev-head">${btn('Cancel', 'cancel', { kind: 'quiet', key: 'Esc' })}<div class="ev-head-end">${phone ? '' : '<p class="caption" role="status" data-part="status"></p>'}${save}</div></header>
      ${phone ? `<div class="ev-sub caption"><span class="code"><b>27</b> <span class="shot-file">${st.file}</span></span><span class="shot-file">${p.name}</span><span role="status" data-part="status"></span></div>` : ''}
      <div class="ev-body"><div class="ev-stage"><p class="caption ev-note" role="status" data-part="note"></p><div class="ev-photo"><canvas width="3" height="2" role="img" aria-label="${x.alt}"></canvas></div></div>
      <aside class="ev-side" aria-label="Edits">${phone ? tablist : `<div class="ev-shot"><h1 class="title-1" tabindex="-1" data-title>27 <span class="shot-file">${st.file}</span></h1><dl class="ev-facts"><div><dt class="caption dim">File</dt><dd class="code">${st.file}.JPG</dd></div><div><dt class="caption dim">Preset</dt><dd>${p.name}</dd></div></dl></div>${tablist}`}
      ${light()}${CV.curve(o)}${CV.clipping(o)}${crop}
      ${phone ? '' : `<section class="ev-last">${original}${reset}</section>`}</aside></div>
      ${phone ? `<div class="ev-touch">${original}${reset}</div>` : PV.hints([[['↑', '↓'], 'Choose'], [['←', '→'], 'Adjust'], [['C'], 'Clipping'], [['R'], 'Crop'], [['\\'], 'Original'], [['Z'], 'Undo'], [['⏎'], 'Save'], [['Esc'], 'Cancel'], [['?'], 'Shortcuts']])}</div>`
    if (phone) for (const b of dev.querySelectorAll('.ev-head kbd, .ev-touch kbd')) b.remove()
    const ROWS = [...dev.querySelectorAll('[data-row]')].map((r) => r.dataset.row)

    const paint = painter(async (fast, stale) => {
      const full = await TN.base(x.job, 'large'); const small = await TN.base(x.job, 'small')
      const pic = fast ? await half(full) : full
      if (stale()) return
      const t = view().total
      st.before = TN.render(small, p.id, from, base, { step: 2 })
      const canvas = $('canvas')
      if (st.original) { TN.render(pic, 'none', ZERO, TN.PLAIN, { canvas }); st.after = TN.render(small, p.id, whole(st.cur), t, { step: 2 }) } else st.after = TN.render(pic, p.id, whole(st.cur), t, { canvas, show: st.clip ? (st.over ? 'over' : 'grey') : 'photo' })
      CV.update(dev, view())
      dev.dataset.painted = String(Number(dev.dataset.painted || 0) + 1)
    })
    function refresh(fast) {
      for (const [k] of LIGHT) {
        const input = $(`[data-adj="${k}"]`); const max = Number(input.max); const v = st.cur[k]
        input.value = v; input.style.cssText = fill((v / max) * 100)
        input.setAttribute('aria-valuetext', say(k, v))
        $(`[data-val="${k}"]`).textContent = say(k, v)
      }
      for (const r of dev.querySelectorAll('[data-row]')) r.classList.toggle('is-row', !phone && r.dataset.row === st.row)
      for (const [id] of tabs) $(`[data-part="${id}"]`).hidden = st.tab !== id
      for (const b of dev.querySelectorAll('[data-tab]')) { const on = b.dataset.tab === st.tab; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1 }
      const n = changes(); const s = $('[data-part="status"]')
      const words = n ? `${n} change${n === 1 ? '' : 's'} not saved` : 'No changes'
      if (s.textContent !== words) s.textContent = words
      s.classList.toggle('dim', !n)
      const note = st.original ? `Showing the original${phone ? '' : ' <span class="dim">Press <kbd>\\</kbd> to show the edit</span>'}` : st.clip ? (st.over ? 'Showing clipping' : `Showing clipping <span class="dim">Black and white are clipped, all else is grey</span>`) : ''
      if ($('[data-part="note"]').innerHTML !== note) $('[data-part="note"]').innerHTML = note
      $('[data-act="original"]').setAttribute('aria-pressed', String(st.original))
      $('[data-act="reset"]').disabled = same(st.cur, zero)
      CV.update(dev, view())
      paint(!!fast)
    }
    let last = { kind: '', at: 0 }
    function change(next, kind) {
      // The control speaks of the point in use. It is this photo's own once it differs from the preset's.
      next = { ...next, black: next.black === from.black ? null : next.black, white: next.white === from.white ? null : next.white }
      if (same(next, st.cur)) return
      const now = performance.now()
      if (!(kind === 'drag' || (/^(slide|key|type)/.test(kind) && kind === last.kind && st.chosen === last.point && now - last.at < 1000))) st.past.push(st.cur)
      last = { kind, at: now, point: st.chosen }
      st.cur = next
      if (st.original) st.original = false
      $('.toast')?.remove(); st.undo = null
      refresh(true)
    }
    const tell = (text, undo) => { st.undo = undo; $('.toast')?.remove(); $('.ev-main').insertAdjacentHTML('beforeend', `<div class="toast" role="status"><span>${text}</span>${btn('Undo', 'undo', { key: 'Z' })}</div>`); if (phone) $('.toast').style.bottom = `${$('.ev-side').offsetHeight + $('.ev-touch').offsetHeight + 8}px` }
    CV.wire(dev, {
      view, refresh, phone: () => phone, plain: () => ({ pts: zero.pts, lo: null, hi: null }), change,
      choose: (i) => { st.chosen = i; CV.update(dev, view()) },
      act: (name, next) => change(next, 'press'),
    })
    const go = (k) => { st.row = k; refresh(); $(`[data-row="${k}"] input`).focus({ preventScroll: true }) }
    const acts = {
      cancel: () => { const n = changes(); const was = st.cur; st.cur = st.saved; st.past = []; refresh(); if (n) tell(`Discarded ${n} change${n === 1 ? '' : 's'} on ${st.file}.`, { cur: was }) },
      save: () => { const was = st.saved; const cur = st.cur; st.saved = st.cur; st.past = []; refresh(); tell(`Saved the edits on ${st.file}.`, { saved: was, cur }) },
      undo: () => { if (st.undo) { Object.assign(st, st.undo); st.undo = null; $('.toast')?.remove() } else if (st.past.length) st.cur = st.past.pop(); st.chosen = Math.min(st.chosen, st.cur.pts.length + 1); refresh() },
      reset: () => { change({ ...whole(zero) }, 'press'); st.chosen = 0; refresh(); (phone ? $('.cv-tab[aria-selected="true"]') : $('[data-title]')).focus({ preventScroll: true }) },
      original: () => { st.original = !st.original; st.clip = false; refresh() },
      clip: () => { st.clip = !st.clip; st.original = false; refresh() },
      crop: () => {},
    }
    dev.addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b || b.disabled) return; if (b.dataset.tab) { st.tab = b.dataset.tab; refresh() } else acts[b.dataset.act]?.() })
    dev.addEventListener('focusin', (e) => { const r = e.target.closest('[data-row]'); if (r && st.row !== r.dataset.row) { st.row = r.dataset.row; refresh() } })
    dev.addEventListener('input', (e) => { if (e.target.matches('[data-adj]')) change({ ...whole(st.cur), [e.target.dataset.adj]: Number(e.target.value) }, `slide-${e.target.dataset.adj}`) })
    const keys = cfg.global ? document : dev
    keys.addEventListener('keydown', (e) => {
      if (!dev.isConnected || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.target.matches?.('[data-tab]') && ['ArrowLeft', 'ArrowRight'].includes(e.key)) { const ids = tabs.map(([id]) => id); st.tab = ids[(ids.indexOf(st.tab) + (e.key === 'ArrowRight' ? 1 : ids.length - 1)) % ids.length]; refresh(); $(`[data-tab="${st.tab}"]`).focus({ preventScroll: true }); e.preventDefault(); return }
      if (e.target.type === 'number' && (e.key.startsWith('Arrow') || /^[0-9-]$/.test(e.key) || ['Backspace', 'Delete'].includes(e.key))) return
      if (e.key === 'Enter' && e.target.matches?.('button')) return
      const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
      const shown = ROWS.filter((r) => $(`[data-row="${r}"]`).offsetParent)
      const row = (by) => () => { const i = shown.indexOf(st.row); go(shown[Math.min(shown.length - 1, Math.max(0, i + by))]) }
      const nudge = (by) => () => { const i = $(`[data-row="${st.row}"] input`); i.value = Number(i.value) + by * Number(i.step) * (e.shiftKey ? 5 : 1); i.dispatchEvent(new Event('input', { bubbles: true })) }
      const back = () => { const i = $(`[data-row="${st.row}"] input`); i.value = i.dataset.clip ? from[i.dataset.clip] : 0; i.dispatchEvent(new Event('input', { bubbles: true })) }
      const run = { ArrowUp: row(-1), ArrowDown: row(1), k: row(-1), j: row(1), ArrowLeft: nudge(-1), ArrowRight: nudge(1), h: nudge(-1), l: nudge(1), Backspace: back, Delete: back, c: acts.clip, z: acts.undo, '\\': acts.original, Enter: acts.save, Escape: acts.cancel, ...(e.shiftKey ? { r: acts.reset } : {}) }[k]
      if (run) { e.preventDefault(); run() }
    })
    host.append(dev)
    st.chosen = Math.min(st.chosen, st.cur.pts.length + 1)
    refresh()
    for (const a of cfg.then || []) acts[a]()
    return dev
  }
  return { mount, PRESET_SET, N }
})()
