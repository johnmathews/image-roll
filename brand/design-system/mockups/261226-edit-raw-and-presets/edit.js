/* The Edit view of the 261226-edit-raw-and-presets mockup, live: one photo with its presets, tones,
   curve and shape. The layout is the picked one (../261216-edit-view, 1A to 4A) with the tabs of
   ../261225-tone-curve, 1B. ED.mount(host, cfg) draws one device. The options, by question:
     first   1  'open' (A: the RAW is asked for as Edit opens) | 'press' (B) | 'stand' (C: the JPG stands in)
     choose  2  'pictures' (A) | 'names' (B) | 'grid' (C: large, in the photo's place)
     shape   3  'sliders' (A) | 'lines' (B)
     tones   4  'four' (A) | 'two' (B)
     points  5  'own' (A: this photo's point replaces the preset's) | 'add' (B)
     start   6  'std' (A) | 'plain' (B) | 'cam' (C)
   raw: 'none' | 'preparing' | 'ready' | 'failed' | 'waits'. wait: seconds a render takes here, 0
   keeps it waiting. */
window.ED = (() => {
  const { btn } = CV
  const { clamp } = PH
  const FULL = { x: 0, y: 0, w: 1, h: 1 }
  const SHAPE = Object.freeze({ crop: FULL, ratio: 'original', portrait: false, st: 0, v: 0, hz: 0, lines: [] })
  const ZERO = Object.freeze({ preset: null, ev: 0, ct: 0, s: 0, h: 0, pts: [], lo: null, hi: null, black: null, white: null, raw: false, shape: SHAPE })
  const RATIOS = [['free', 'Free', null], ['original', 'Original', 0], ['3:2', '3:2', 3 / 2], ['4:3', '4:3', 4 / 3], ['1:1', '1:1', 1], ['16:9', '16:9', 16 / 9]]
  const ratioOf = (id) => RATIOS.find(([k]) => k === id)
  const signed = (v) => (v > 0 ? `+${v}` : v < 0 ? `−${-v}` : '0')
  const deg = (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}°`
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
  const thousands = (n) => String(Math.round(n))
  const glyph = '<svg class="ed-glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1.2 11.2 10.6H.8Z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M6 4.6V7.2M6 8.6V9.2" stroke="currentColor" stroke-width="1.3"/></svg>'
  const facts = (list) => `<ul class="m-items">${list.map((x) => `<li>${x}</li>`).join('')}</ul>`

  /* name, least, most, step, the value in words, the hint, and whether 0 is in the middle. */
  const ROWS = {
    ev: ['Exposure', -30, 30, 1, (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v / 10).toFixed(1)} EV`, 'Right makes the whole photo lighter.', true],
    ct: ['Contrast', -100, 100, 5, signed, 'Right spreads all tones further apart.', true],
    s: ['Shadows', -100, 100, 1, signed, 'Right makes the dark parts lighter.', true],
    h: ['Highlights', -100, 100, 1, signed, 'Left makes the bright parts darker.', true],
    black: ['Black point', 0, 100, 1, null, '', false],
    white: ['White point', 0, 100, 1, null, '', false],
    st: ['Straighten', -150, 150, 1, (v) => deg(v / 10), 'Right turns the photo clockwise.', true, 'S'],
    v: ['Vertical', -100, 100, 1, signed, 'Right makes the top wider: for a building that leans back.', true, 'V'],
    hz: ['Horizontal', -100, 100, 1, signed, 'Right makes the right side taller.', true, 'H'],
  }
  const SHAPES = ['st', 'v', 'hz']

  // ---- The crop: ../261216-edit-view/proto.js, 2A -----------------------------------------------
  const refit = (c, nr) => {
    if (!nr) return c
    let w = Math.sqrt(c.w * c.h * nr); let h = w / nr
    const k = Math.max(w, h, 1); w /= k; h /= k
    const cx = c.x + c.w / 2; const cy = c.y + c.h / 2
    return { x: clamp(cx - w / 2, 0, 1 - w), y: clamp(cy - h / 2, 0, 1 - h), w, h }
  }
  function dragged(c, hd, dx, dy, nr) {
    if (hd === 'move') return { ...c, x: c.x + dx, y: c.y + dy }
    let L = c.x; let T = c.y; let R = c.x + c.w; let B = c.y + c.h; const least = 0.08
    if (hd.includes('w')) L = Math.min(L + dx, R - least)
    if (hd.includes('e')) R = Math.max(R + dx, L + least)
    if (hd.includes('n')) T = Math.min(T + dy, B - least)
    if (hd.includes('s')) B = Math.max(B + dy, T + least)
    if (nr) {
      if (hd === 'n' || hd === 's') { const w = (B - T) * nr; const m = (L + R) / 2; L = m - w / 2; R = m + w / 2 } else {
        const h = (R - L) / nr
        if (hd.length === 1) { const m = (T + B) / 2; T = m - h / 2; B = m + h / 2 } else if (hd.includes('n')) T = B - h; else B = T + h
      }
    }
    return { x: L, y: T, w: R - L, h: B - T }
  }

  let count = 0
  function mount(host, cfg) {
    const st = { uid: `d${++count}`, photo: 'DSCF4112', first: 'open', choose: 'pictures', shape: 'sliders', tones: 'four', points: 'own', start: 'std', raw: 'ready', wait: 0, presets: 5, tab: null, w: 1280, row: null, chosen: 0, clip: false, original: false, cropping: false, over: false, past: [], toast: null, ...cfg }
    const photo = PH.PHOTOS[st.photo]; const R = photo.w / photo.h
    const phone = st.w < 640 && !st.cut
    const list = PH.PRESETS.slice(0, st.presets)
    if (!photo.raw) st.raw = 'ready'
    else if (st.first === 'open' && st.raw === 'none') st.raw = 'preparing'
    st.saved = { ...ZERO }
    st.cur = { ...ZERO, ...cfg.draft, shape: { ...SHAPE, ...cfg.draft?.shape } }
    st.tab ||= st.choose === 'pictures' || st.choose === 'names' ? 'preset' : 'light'

    const dev = document.createElement('div')
    dev.className = `pc-device ev ed${phone ? ' is-phone' : ''}${st.cut ? ' is-cut' : ''}`
    dev.style.width = `${st.w}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    if (!cfg.global) { dev.tabIndex = 0; dev.setAttribute('role', 'region'); dev.setAttribute('aria-label', `Edit view, ${phone ? 'phone' : 'desktop'}, live, ${st.uid}`) }
    const $ = (q) => dev.querySelector(q)
    host.append(dev)

    // ---- What the settings mean ------------------------------------------------------------------
    const cur = () => st.cur
    const preset = () => PH.presetOf(cur().preset)
    const from = () => preset()?.set || PH.NONE
    const waits = () => photo.raw && st.raw !== 'ready' // the RAW is not here
    const pending = () => waits() && !cur().raw && !same({ ...cur(), shape: 0 }, { ...ZERO, shape: 0 })
    const locked = () => waits() && !(st.first === 'press' && st.raw === 'none') && !(st.first === 'stand' && st.raw !== 'failed')
    const point = (k) => (st.points === 'add' ? clamp(from()[k] + (cur()[k] || 0), 0, 100) : cur()[k] ?? from()[k])
    const own = () => ({ s: cur().s, h: cur().h, pts: cur().pts, lo: cur().lo, hi: cur().hi })
    const fileName = () => `${st.photo}.${cur().raw && !st.original ? photo.raw : photo.shown}`
    /* The picture as it stands: the camera's file until a tone or a preset needs the RAW. */
    function how() {
      if (st.original) return { look: PH.FILES.jpg }
      if (!cur().raw && photo.raw && st.first !== 'stand') return { look: PH.FILES.jpg }
      const p = cur().raw ? preset() : null
      return { look: cur().raw ? p?.look || PH.FILES[photo.presets ? st.start : 'plain'] : PH.FILES.jpg, ev: cur().ev, ct: cur().ct, from: p?.set, own: own(), black: point('black'), white: point('white') }
    }
    const changes = () => ['preset', 'ev', 'ct', 's', 'h', 'black', 'white', 'shape'].filter((k) => !same(cur()[k], st.saved[k])).length + (same([cur().pts, cur().lo, cur().hi], [st.saved.pts, st.saved.lo, st.saved.hi]) ? 0 : 1)

    // ---- The shape -------------------------------------------------------------------------------
    const nr = (s = cur().shape) => { const [, , r] = ratioOf(s.ratio); if (r === null) return null; const v = r || R; return (s.portrait && v !== 1 ? 1 / v : v) / R }
    const crop = () => PH.inside(cur().shape.crop, cur().shape, R)
    const px = (c) => `${thousands(c.w * photo.w)} × ${thousands(c.h * photo.h)}`
    const uncut = (c) => c.w > 0.999 && c.h > 0.999
    const ratioWord = () => { const [, name, r] = ratioOf(cur().shape.ratio); return r && cur().shape.portrait ? name.split(':').reverse().join(':') : name }
    const shapeWords = () => { const s = cur().shape; const c = crop(); return [uncut(c) ? null : `${ratioWord()} · ${px(c)}`, s.st ? deg(s.st) : null, s.v ? `vertical ${signed(s.v)}` : null, s.hz ? `horizontal ${signed(s.hz)}` : null].filter(Boolean) }

    // ---- Markup ----------------------------------------------------------------------------------
    const key = (k) => (phone ? undefined : k)
    function row(k) {
      const [name, min, max, step, , hint, centred, cap] = ROWS[k]
      const add = st.points === 'add' && (k === 'black' || k === 'white')
      const shows = SHAPES.includes(k) || k === 'black' || k === 'white'
      return `<div class="adj" data-row="${k}"><div class="adj-top"><label for="${st.uid}-${k}">${name}${cap && !phone ? ` <kbd>${cap}</kbd>` : ''}</label><span class="code" data-val="${k}"></span></div><span class="wslider"><input type="range" id="${st.uid}-${k}" min="${add ? -100 : min}" max="${max}" step="${step}" data-adj="${k}" aria-describedby="${st.uid}-${k}-hint"${locked() && !SHAPES.includes(k) ? ' disabled' : ''}>${centred || add ? '<i class="adj-zero" aria-hidden="true"></i>' : ''}</span><p class="caption dim adj-hint${shows && !(phone && SHAPES.includes(k)) ? '' : ' sr-only'}" id="${st.uid}-${k}-hint">${hint}</p></div>`
    }
    /* What stands above the tones while the RAW is on its way, waits, or could not be made. */
    function notice() {
      if (!photo.raw || st.raw === 'ready' || (st.raw === 'none' && st.first === 'press')) return ''
      const works = 'Crop works now.'
      if (st.raw === 'failed') return `<section class="ed-error" role="alert"><p class="label">${glyph}The RAW file couldn’t be prepared.</p>${facts(['The original is safe on the server.', 'Crop still works, on the JPG.'])}<p class="caption dim">darktable wrote no picture.</p>${btn('Retry RAW file', 'retry')}</section>`
      if (st.raw === 'waits') return `<section class="ed-notice" role="status"><p class="label">The RAW file waits for an analysis</p>${facts(['The server is analysing another roll: 64 of 112 shots.', 'The RAW file comes next, by itself.', st.first === 'stand' ? 'The JPG stands in for it.' : `Presets and tones wait. ${works}`])}</section>`
      if (st.first === 'stand') return `<section class="ed-notice" role="status"><p class="label">Preparing the RAW file</p>${facts(['The JPG stands in for it, for about 30 seconds.', 'The look changes when it comes.', 'Presets wait for it.'])}</section>`
      return `<section class="ed-notice" role="status"><p class="label">Preparing the RAW file</p>${facts([`It takes about 30 seconds, once for each photo.`, pending() ? 'Your change shows when it is ready.' : `Presets and tones wait. ${works}`])}</section>`
    }
    /* Before the first change: what it will do to the look. */
    const before = () => (photo.raw && !cur().raw && !waits() ? `<p class="caption dim ed-before">The first change switches to the RAW file, and the camera’s look goes.</p>`
      : st.raw === 'none' && st.first === 'press' ? '<p class="caption dim ed-before">The first change needs the RAW file: about 30 seconds.</p>' : '')
    const noPresets = () => (!photo.raw ? ['Presets need a RAW file', [`${st.photo} has only a ${photo.shown} file.`, 'Tones and crop work on it.']]
      : ['No preset fits this camera', ['The presets are made for the X100VI.', `${st.photo} is from a ${photo.camera}.`, 'Tones and crop work on it.']])
    const why = () => { const [head, items] = noPresets(); return `<section class="ed-why"><p class="label">${head}</p>${facts(items)}</section>` }
    const chooser = (big) => {
      const off = waits() && st.first !== 'press'
      const one = (p) => { const id = p?.id || ''; return `<button class="ed-choice" type="button" role="radio" data-preset="${id}" aria-checked="${(cur().preset || '') === id}" tabindex="${(cur().preset || '') === id ? 0 : -1}"${off ? ' disabled' : ''}>${st.choose === 'names' ? '' : `<span class="ed-thumb">${waits() ? '' : `<canvas data-thumb="${id}" width="3" height="2"></canvas>`}</span>`}<span class="${st.choose === 'names' ? 'body' : 'caption'} ed-name">${p?.name || 'No preset'}</span></button>` }
      return `<div class="ed-choices is-${big ? 'grid' : st.choose}" role="radiogroup" aria-label="Preset">${one(null)}${list.map(one).join('')}</div>`
    }
    const TABS = () => { const t = [['light', 'Light'], ['curve', 'Curve']]; if (st.choose !== 'grid' || phone) t.unshift(['preset', 'Preset']); return phone ? [...t, ['clipping', 'Clipping'], ['crop', 'Crop']] : t }
    const leftOut = () => { const l = [cur().s && `Shadows ${signed(cur().s)}`, cur().h && `Highlights ${signed(cur().h)}`, point('black') && `Black point ${point('black')}`, point('white') && `White point ${point('white')}`].filter(Boolean); return l.length ? `The line leaves out ${l.join(', ')}.` : '' }
    const clipping = () => `<section class="cv-clipping" aria-labelledby="${st.uid}-cl"><h3 class="fact-h caption" id="${st.uid}-cl">Clipping</h3>${row('black')}${row('white')}${btn('Show clipping', 'clip', { pressed: st.clip, key: key('C') })}</section>`
    function part() {
      const t = st.tab
      if (t === 'preset') return `<section class="part-preset" aria-label="Preset">${photo.presets ? `${notice()}${st.raw === 'none' ? before() : ''}${chooser()}` : why()}</section>`
      if (t === 'light') return `<section class="part-light" aria-label="Light">${notice()}${before()}${(st.tones === 'two' ? ['ev', 'ct'] : ['ev', 'ct', 's', 'h']).map(row).join('')}</section>`
      if (t === 'curve') return `${notice()}${before()}${waits() && locked() ? '<div class="ed-off" inert>' : ''}${CV.curve({ uid: st.uid, phone, regions: false, of: st.photo, dash: preset()?.name, small: true })}<p class="caption ed-left" data-part="left"></p>${phone ? '' : clipping()}${waits() && locked() ? '</div>' : ''}`
      if (t === 'clipping') return `${notice()}${clipping()}`
      return cropTools()
    }
    const cropTools = () => {
      const s = cur().shape
      const lines = `<section class="ed-lines"><p class="caption">Draw a line on the photo along something that is level or upright.</p>${facts(['1 line straightens the photo.', '2 upright lines correct the vertical, and 2 level lines the horizontal.'])}<p class="code" data-part="lines"></p>${btn('Remove lines', 'unline')}</section>`
      return `<section class="ed-crop" aria-label="Crop">${phone ? '' : '<h3 class="fact-h caption">Crop</h3>'}<div class="ed-ratios" role="radiogroup" aria-label="Ratio">${RATIOS.map(([id, name, r]) => `<button class="ed-ratio ${r ? 'code' : 'label'}" type="button" role="radio" aria-checked="${s.ratio === id}" data-ratio="${id}">${name}</button>`).join('')}</div>
        ${st.shape === 'lines' ? lines : SHAPES.map(row).join('')}
        ${phone ? '' : '<div class="ed-size"><span class="caption dim">Size</span><span class="code" data-part="size"></span></div>'}
        <div class="ed-acts">${ratioOf(s.ratio)[2] === 1 ? '' : btn(s.portrait ? 'Swap to landscape' : 'Swap to portrait', 'swap', { key: key('O') })}${btn('Reset crop', 'uncrop', { key: key('⌫') })}${phone ? '' : btn('Apply crop', 'apply', { key: '⏎' })}</div></section>`
    }
    function side() {
      const tabs = TABS()
      if (!tabs.some(([id]) => id === st.tab)) st.tab = tabs[0][0]
      const tablist = `<div class="cv-tabs" role="tablist" aria-label="Edits">${tabs.map(([id, name]) => `<button class="cv-tab label" type="button" role="tab" data-tab="${id}" aria-selected="${id === st.tab}" tabindex="${id === st.tab ? 0 : -1}">${name}</button>`).join('')}</div>`
      if (phone) return `${tablist}<div class="ed-part">${part()}</div>`
      const title = `<div class="ev-shot"><h1 class="title-1" tabindex="-1" data-title>${photo.no} <span class="shot-file">${st.photo}</span></h1><dl class="ev-facts"><div><dt class="caption dim">File</dt><dd class="code" data-part="file"></dd></div>${st.choose === 'grid' ? '' : `<div><dt class="caption dim">Preset</dt><dd data-part="preset"></dd></div>`}</dl></div>`
      if (st.cropping) return `${title}${cropTools()}`
      const grid = st.choose !== 'grid' ? '' : !photo.presets ? why() : `<section class="part-crop"><h3 class="fact-h caption">Preset</h3><p>${preset()?.name || 'No preset'}</p>${btn(st.over ? 'Show photo' : 'Change preset', 'over', { key: 'P' })}</section>`
      return `${title}${grid}${tablist}<div class="ed-part">${part()}</div>
        <section class="ed-foot"><div class="part-crop"><h3 class="fact-h caption">Crop</h3><span class="code ed-shape" data-part="shape"></span>${btn('Crop photo', 'crop', { key: 'R' })}</div>
        <div class="ev-last">${btn('Show original', 'original', { pressed: st.original, key: '\\' })}${btn('Reset edits', 'reset', { key: '⇧R' })}</div></section>`
    }
    const HINTS = () => st.cropping
      ? [[['←', '→', '↑', '↓'], 'Move'], [['⇧'], 'Move further'], ...(st.shape === 'lines' ? [] : [[['S', 'V', 'H'], 'Straighten, Vertical, Horizontal']]), [['A'], 'Ratio'], [['O'], 'Swap'], [['⌫'], 'Reset crop'], [['⏎'], 'Apply'], [['Esc'], 'Back']]
      : [[['P'], 'Preset'], [['T'], 'Next tab'], [['↑', '↓'], 'Choose'], [['←', '→'], 'Adjust'], [['C'], 'Clipping'], [['R'], 'Crop'], [['\\'], 'Original'], [['Z'], 'Undo'], [['⏎'], 'Save'], [['Esc'], 'Cancel']]
    const hints = () => `<footer class="keys">${HINTS().map(([ks, w]) => `<span class="key caption">${ks.map((k) => `<kbd>${k}</kbd>`).join('')}${w}</span>`).join('')}</footer>`
    const toast = () => (st.toast ? `<div class="toast" role="status"><span>${st.toast.text}</span>${st.toast.undo ? btn('Undo', 'undo', { key: 'Z' }) : ''}</div>` : '')

    dev.innerHTML = `<div class="ev-main"><header class="ev-head">${btn('Cancel', 'cancel', { kind: 'quiet', key: key('Esc') })}<div class="ev-head-end">${phone ? '' : '<p class="caption" role="status" data-part="status"></p>'}${btn('Save edits', 'save', { kind: 'primary', key: key('⏎') })}</div></header>
      ${phone ? `<div class="ev-sub caption"><span class="code"><b>${photo.no}</b> <span class="shot-file" data-part="file"></span></span><span role="status" data-part="status"></span></div>` : ''}
      <div class="ev-body"><div class="ev-stage"><p class="caption ev-note" role="status" data-part="note"></p><div class="ed-hold"><canvas width="3" height="2" role="img" aria-label="${photo.alt}"></canvas></div><div class="ed-overlay"></div></div><aside class="ev-side" aria-label="Edits"></aside></div>
      ${phone ? `<div class="ev-touch">${btn('Show original', 'original', { pressed: false })}${btn('Reset edits', 'reset')}</div>` : '<div data-part="keys"></div>'}<div data-part="toast"></div></div>`

    // ---- Drawing ---------------------------------------------------------------------------------
    /* The canvas is drawn once with its tones. Its place, turn and lean are a CSS matrix. */
    function lay() {
      const stage = $('.ev-stage'); const hold = $('.ed-hold'); const canvas = $('.ed-hold canvas'); const over = $('.ed-overlay')
      const pad = phone ? 12 : st.cut ? 16 : 32
      const note = 28
      const W = stage.clientWidth - 2 * pad; const H = stage.clientHeight - 2 * Math.max(pad, phone ? pad : note)
      const s = st.original ? SHAPE : cur().shape; const c = st.original ? FULL : crop()
      const cropping = st.cropping && !st.original
      let box = c
      if (cropping) { const q = PH.quad(s, R); const xs = q.map((p) => p[0]); const ys = q.map((p) => p[1]); const x = Math.min(0, ...xs); const y = Math.min(0, ...ys); box = { x, y, w: Math.max(1, ...xs) - x, h: Math.max(1, ...ys) - y } }
      const S = Math.min(W / (box.w * R), H / box.h) // px for the photo's whole height
      const w = box.w * R * S; const h = box.h * S
      hold.style.cssText = `width:${w}px;height:${h}px;${cropping ? 'overflow:visible' : ''}`
      canvas.style.cssText = `width:${R * S}px;height:${S}px;left:${-box.x * R * S}px;top:${-box.y * S}px;transform:${PH.isPlain(s) ? 'none' : PH.css(s, R, S)}`
      over.hidden = !cropping
      if (cropping) {
        over.style.cssText = `width:${w}px;height:${h}px`
        const P = (v, a) => `${(((v - (a ? box.y : box.x)) / (a ? box.h : box.w)) * 100).toFixed(3)}%`
        const L = c.x; const T = c.y; const Q = c.x + c.w; const B = c.y + c.h; const mx = (L + Q) / 2; const my = (T + B) / 2
        const grid = s.st || s.v || s.hz || st.shape === 'lines' ? 6 : 3
        const spots = [['nw', L, T, 'Top left corner'], ['n', mx, T, 'Top edge'], ['ne', Q, T, 'Top right corner'], ['e', Q, my, 'Right edge'], ['se', Q, B, 'Bottom right corner'], ['s', mx, B, 'Bottom edge'], ['sw', L, B, 'Bottom left corner'], ['w', L, my, 'Left edge']]
        if (!$('.ed-box')) over.innerHTML = `<div class="ed-box" data-h="move" tabindex="0" role="group"><div class="ed-grid"></div></div><svg class="ed-drawn" aria-hidden="true"></svg>${spots.map(([id, , , name]) => `<button class="ev-handle" type="button" data-h="${id}" aria-label="${name} of the crop"></button>`).join('')}`
        const el = $('.ed-box'); el.setAttribute('aria-label', `Crop, ${px(c)}`)
        el.style.cssText = `left:${P(L)};top:${P(T, 1)};width:${(c.w / box.w) * 100}%;height:${(c.h / box.h) * 100}%`
        $('.ed-grid').style.cssText = `--n:${grid}`
        for (const [id, x, y] of spots) $(`.ev-handle[data-h="${id}"]`).style.cssText = `left:${P(x)};top:${P(y, 1)}`
        const m = PH.shapeOf(s); const put = (p) => { const [x, y] = PH.frac(R, PH.ap(m, PH.unit(R, p))); return [((x - box.x) / box.w) * w, ((y - box.y) / box.h) * h] }
        const drawn = $('.ed-drawn'); drawn.setAttribute('viewBox', `0 0 ${w} ${h}`)
        drawn.innerHTML = st.shape === 'lines' ? [...s.lines, ...(st.drawing ? [st.drawing] : [])].map(([a, b]) => { const [x1, y1] = put(a); const [x2, y2] = put(b); const line = (k) => `<line class="${k}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`; return line('is-halo') + line('is-line') }).join('') : ''
        st.box = box
      } else over.innerHTML = ''
    }

    let order = 0; let later = 0; let asked = false; let quick = false
    async function paint(fast) {
      const mine = ++order
      const pic = await PH.base(st.photo, fast || st.cut || phone ? 'small' : 'large'); const small = await PH.base(st.photo, 'small')
      if (mine !== order) return
      const h = how()
      const after = PH.render(pic, h, { canvas: $('.ed-hold canvas'), clip: st.clip && !st.original })
      if ($('.cv-graph')) {
        const p = preset(); const base = TN.curveOf(from())
        st.view = { before: PH.render(small, { look: h.look }, { step: 2 }), after }
        CV.update(dev, view(base, p))
      }
      dev.dataset.painted = String(Number(dev.dataset.painted || 0) + 1)
    }
    function draw(fast) {
      clearTimeout(later); quick = fast
      if (!asked) { asked = true; requestAnimationFrame(() => { asked = false; paint(quick) }) }
      if (fast) later = setTimeout(() => paint(false), 180)
    }
    const view = (base = TN.curveOf(from()), p = preset()) => { const set = own(); return { set, under: base, total: TN.lay(base, set), dash: p ? { table: base, name: p.name } : null, before: st.view?.before, after: st.view?.after, was: {}, whose: 'this', regions: false, chosen: Math.min(st.chosen, set.pts.length + 1), clip: st.clip, plain: !set.pts.length && set.lo === null && set.hi === null } }
    async function thumbs() {
      const all = [...dev.querySelectorAll('canvas[data-thumb]')]
      if (!all.length) return
      const pic = await PH.base(st.photo, st.over ? 'small' : 'thumb')
      for (const c of all) {
        const p = PH.presetOf(c.dataset.thumb)
        const look = p ? p.look : cur().raw ? PH.FILES[st.start] : PH.FILES.jpg
        PH.render(pic, { look, ev: cur().ev, ct: cur().ct, from: p?.set, black: p?.set.black, white: p?.set.white }, { canvas: c })
      }
    }
    /* What follows a slider or a drag. */
    function refresh(fast) {
      const c = cur()
      for (const i of dev.querySelectorAll('[data-adj]')) {
        const k = i.dataset.adj; const [, , , , say, , centred] = ROWS[k]; const pt = k === 'black' || k === 'white'
        const add = st.points === 'add'
        const v = SHAPES.includes(k) ? (k === 'st' ? Math.round(c.shape.st * 10) : c.shape[k]) : pt ? (add ? c[k] || 0 : point(k)) : c[k]
        const min = Number(i.min); const at = (v - min) / (Number(i.max) - min)
        i.value = v; i.style.cssText = centred || (pt && add) ? `--lo:${Math.min(0.5, at)};--hi:${Math.max(0.5, at)}` : `--lo:0;--hi:${at}`
        let words = pt ? (v ? String(v) : 'Off') : say(v)
        let full = words
        if (pt) {
          const p = preset(); const n = point(k); const which = k === 'black' ? 'darkest' : 'lightest'; const end = k
          if (add) { words = signed(v); full = p && from()[k] ? `${words} <span class="dim">· ${n} with ${p.name}</span>` : words } else if (p && c[k] !== null && c[k] !== from()[k]) full = `${words} <span class="dim">· ${p.name} ${from()[k] || 'off'}</span>`
          else if (p && from()[k]) full = `${words} <span class="dim">· from ${p.name}</span>`
          $(`#${st.uid}-${k}-hint`).textContent = n === 0 ? `Off. This photo keeps its own ${which} tones.` : n === 100 ? `This photo’s ${which} tones become ${end}.` : `This photo’s ${which} tones move towards ${end}, and reach it at 100.`
        }
        i.setAttribute('aria-valuetext', words); $(`[data-val="${k}"]`).innerHTML = full
      }
      for (const r of dev.querySelectorAll('[data-row]')) r.classList.toggle('is-row', !phone && r.dataset.row === st.row)
      const set = (name, text, html) => { for (const el of dev.querySelectorAll(`[data-part="${name}"]`)) if (html) el.innerHTML = text; else el.textContent = text }
      const n = changes()
      set('status', n ? `${n} change${n === 1 ? '' : 's'} not saved` : 'No changes')
      set('file', fileName())
      set('preset', photo.presets ? preset()?.name || 'None' : photo.raw ? 'Off: another camera' : 'Off: no RAW file')
      set('size', px(crop())); set('left', leftOut())
      set('shape', shapeWords().map((w, i, all) => `<span>${w}${i < all.length - 1 ? ' ·' : ''}</span>`).join('') || 'Not cropped', true)
      const l = c.shape.lines.length
      set('lines', l ? `${l} line${l === 1 ? '' : 's'} · ${[deg(c.shape.st), c.shape.v ? `vertical ${signed(c.shape.v)}` : '', c.shape.hz ? `horizontal ${signed(c.shape.hz)}` : ''].filter(Boolean).join(' · ')}` : 'No line yet')
      set('note', st.original ? `Showing the original, the camera’s ${photo.shown}` : st.clip ? 'Showing what is clipped' : pending() && st.first === 'stand' ? 'Shown on the JPG until the RAW file comes' : '')
      for (const b of dev.querySelectorAll('[data-act="original"]')) b.setAttribute('aria-pressed', String(st.original))
      for (const b of dev.querySelectorAll('[data-act="reset"]')) b.disabled = same(c, ZERO)
      for (const b of dev.querySelectorAll('[data-act="unline"]')) b.disabled = !l
      if ($('.cv-graph')) CV.update(dev, view())
      lay(); draw(fast)
    }
    /* The panel and the bars again: after a press that changes what stands there. */
    function redraw() {
      const f = dev.contains(document.activeElement) ? document.activeElement : null
      const at = f && ['preset', 'tab', 'act', 'adj', 'pt', 'ratio'].map((k) => (f.dataset[k] !== undefined ? `[data-${k}="${f.dataset[k]}"]` : null)).find(Boolean)
      const scroll = $('.ed-choices')?.scrollLeft; const top = $('.ev-side').scrollTop; const inner = $('.ed-part')?.scrollTop
      $('.ev-side').innerHTML = side()
      if (scroll) $('.ed-choices')?.scrollTo(scroll, 0)
      $('.ev-side').scrollTop = top; if (inner && $('.ed-part')) $('.ed-part').scrollTop = inner
      if ($('[data-part="keys"]')) $('[data-part="keys"]').innerHTML = hints()
      $('[data-part="toast"]').innerHTML = toast()
      if (phone && st.toast) $('.toast').style.bottom = `${$('.ev-side').offsetHeight + $('.ev-touch').offsetHeight + 8}px`
      $('.ev-stage .ed-big')?.remove()
      if (st.over) $('.ev-stage').insertAdjacentHTML('beforeend', `<div class="ed-big" tabindex="-1">${notice()}${chooser(true)}</div>`)
      const rows = [...dev.querySelectorAll('[data-row]')].map((r) => r.dataset.row)
      if (!rows.includes(st.row)) st.row = st.cropping ? null : rows[0]
      if (at) $(at)?.focus({ preventScroll: true })
      refresh(); thumbs()
    }

    // ---- Changing --------------------------------------------------------------------------------
    const TONES = ['preset', 'ev', 'ct', 's', 'h', 'pts', 'lo', 'hi', 'black', 'white']
    let last = { kind: '', at: 0 }
    const say = (text, undo = true) => { st.toast = { text, undo } }
    const lookGone = () => say(`${st.photo} now uses its RAW file, without the camera’s look.`)
    function change(next, kind) {
      if (same(next, cur())) return
      const toned = TONES.some((k) => !same(next[k], cur()[k]))
      if (toned && locked()) return
      const now = performance.now()
      const whole = !(kind === 'drag' || (/^(slide|key|type)/.test(kind) && kind === last.kind && now - last.at < 1000))
      if (whole) st.past.push(cur())
      last = { kind, at: now }
      st.toast = null; st.original = false
      let again = !['drag'].includes(kind) && !/^slide/.test(kind) && !/^key/.test(kind) && !/^type/.test(kind)
      if (toned && photo.raw && !cur().raw) {
        if (st.raw === 'ready') { next = { ...next, raw: true }; if (next.preset === cur().preset) lookGone(); again = true } else if (st.raw === 'none') { st.cur = next; prepare(); return }
      }
      st.cur = next
      if (again) redraw(); else refresh(true)
      settle()
    }
    /* One crop serves both files (ADR-0043, item 3), so only the look changes here. With every tone
       back at 0 the JPG returns, once the hand rests: a slider on its way through 0 changes nothing. */
    const untoned = () => same({ ...cur(), shape: 0, raw: 0 }, { ...ZERO, shape: 0, raw: 0 })
    let resting = 0; let down = false
    function settle() {
      clearTimeout(resting)
      if (!photo.raw || !cur().raw || !untoned()) return
      resting = setTimeout(() => { if (down) return settle(); if (!cur().raw || !untoned()) return; st.cur = { ...cur(), raw: false }; say(`${st.photo} shows the camera’s JPG again.`, false); redraw() }, 900)
    }
    function prepare() { st.raw = 'preparing'; redraw(); if (st.wait) setTimeout(arrive, st.wait * 1000) }
    function arrive() {
      if (!dev.isConnected || st.raw !== 'preparing') return
      const held = pending(); st.raw = 'ready'
      if (held) { st.cur = { ...cur(), raw: true }; if (!cur().preset) lookGone() }
      redraw()
    }
    const shape = (with_, kind) => change({ ...cur(), shape: { ...cur().shape, ...with_ } }, kind)
    const choose = (id) => { change({ ...cur(), preset: id || null }, 'preset'); const b = $(`[data-preset="${id}"]`); b?.focus({ preventScroll: true }); b?.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }
    const setRow = (k, v, kind) => {
      if (SHAPES.includes(k)) return shape({ [k]: k === 'st' ? v / 10 : v }, kind)
      if ((k === 'black' || k === 'white') && v === (st.points === 'add' ? 0 : from()[k])) v = null
      change({ ...cur(), [k]: v }, kind)
    }
    CV.wire(dev, {
      view, refresh, phone: () => phone, plain: () => ({ pts: [], lo: null, hi: null }),
      change: (set, kind) => change({ ...cur(), pts: set.pts, lo: set.lo, hi: set.hi }, kind),
      choose: (i) => { st.chosen = i; if ($('.cv-graph')) CV.update(dev, view()) },
      act: (name, set) => change({ ...cur(), pts: set.pts, lo: set.lo, hi: set.hi }, 'press'),
    })
    const startCrop = () => { st.cropping = true; st.cropFrom = cur(); st.original = false; st.clip = false; st.over = false; st.row = null; redraw(); if (!phone) $('.ed-box').focus({ preventScroll: true }) }
    const endCrop = () => { st.cropping = false; redraw(); if (!phone) $('[data-act="crop"]')?.focus({ preventScroll: true }) }
    const acts = {
      cancel: () => { if (st.cropping && !phone) return acts.uncropped(); const n = changes(); if (!n) return; st.past.push(cur()); st.cur = st.saved; st.cropping = false; say(`Discarded ${n} change${n === 1 ? '' : 's'} on ${st.photo}.`); redraw() },
      save: () => { st.saved = cur(); st.cropping = false; st.past.push(cur()); say(`Saved the edits on ${st.photo}.`); redraw() },
      undo: () => { if (!st.past.length) return; st.cur = st.past.pop(); st.toast = null; st.chosen = Math.min(st.chosen, cur().pts.length + 1); redraw() },
      reset: () => { if (same(cur(), ZERO)) return; st.past.push(cur()); st.cur = { ...ZERO }; st.chosen = 0; say(`Reset the edits on ${st.photo}.`); redraw() },
      original: () => { st.original = !st.original; st.clip = false; refresh() },
      clip: () => { if (locked()) return; st.clip = !st.clip; st.original = false; for (const b of dev.querySelectorAll('[data-act="clip"]')) b.setAttribute('aria-pressed', String(st.clip)); refresh() },
      retry: () => prepare(),
      over: () => { if (!photo.presets) return; st.over = !st.over; redraw(); (st.over ? $('.ed-big [aria-checked="true"]') : $('[data-act="over"]'))?.focus({ preventScroll: true }) },
      crop: startCrop, apply: endCrop,
      uncropped: () => { st.cur = { ...cur(), shape: st.cropFrom.shape }; endCrop() },
      uncrop: () => shape({ ...SHAPE }, 'press'),
      unline: () => shape({ lines: [], st: 0, v: 0, hz: 0 }, 'press'),
      swap: () => { const s = { ...cur().shape, portrait: !cur().shape.portrait }; const c = s.crop; s.crop = s.ratio === 'free' ? refit(c, (c.h * photo.h) / (c.w * photo.w) / R) : refit(c, nr(s)); shape(s, 'press') },
      ratio: (id) => { const s = { ...cur().shape, ratio: id }; if (id !== 'free') s.crop = refit(crop(), nr(s)); shape(s, 'press') },
    }
    const toTab = (id) => { const was = st.tab; st.tab = id; if (phone && id === 'crop') { st.cropping = true; st.cropFrom = cur(); st.original = false } else if (phone && was === 'crop') st.cropping = false; redraw() }

    dev.addEventListener('click', (e) => {
      const b = e.target.closest('button'); if (!b || b.disabled) return
      if (b.dataset.tab) toTab(b.dataset.tab); else if (b.dataset.preset !== undefined) choose(b.dataset.preset); else if (b.dataset.ratio) acts.ratio(b.dataset.ratio); else acts[b.dataset.act]?.()
    })
    dev.addEventListener('focusin', (e) => { const r = e.target.closest('[data-row]'); if (r && st.row !== r.dataset.row) { st.row = r.dataset.row; for (const x of dev.querySelectorAll('[data-row]')) x.classList.toggle('is-row', !phone && x === r) } })
    dev.addEventListener('input', (e) => { const k = e.target.dataset.adj; if (k) setRow(k, Number(e.target.value), `slide-${k}`) })

    dev.addEventListener('pointerdown', () => { down = true }, true)
    for (const n of ['pointerup', 'pointercancel']) addEventListener(n, () => { down = false })

    // The crop's handles, and 3B's lines.
    let drag = null
    const spot = (e) => { const r = $('.ed-overlay').getBoundingClientRect(); return [st.box.x + ((e.clientX - r.left) / r.width) * st.box.w, st.box.y + ((e.clientY - r.top) / r.height) * st.box.h] }
    const asTaken = (p) => PH.frac(R, PH.ap(PH.inv(PH.shapeOf(cur().shape)), PH.unit(R, p)))
    const reach = (c, to) => { const s = cur().shape; const ok = PH.holds(s, R); if (ok(to)) return to; let lo = 0; let hi = 1; const mid = (k) => ({ x: c.x + (to.x - c.x) * k, y: c.y + (to.y - c.y) * k, w: c.w + (to.w - c.w) * k, h: c.h + (to.h - c.h) * k }); for (let i = 0; i < 16; i++) { const k = (lo + hi) / 2; if (ok(mid(k))) lo = k; else hi = k } return mid(lo) }
    dev.addEventListener('pointerdown', (e) => {
      const t = e.target.closest('[data-h]'); if (!t || e.button || !st.cropping) return
      e.preventDefault(); t.focus({ preventScroll: true })
      const p = spot(e)
      if (st.shape === 'lines' && t.dataset.h === 'move') { st.drawing = [asTaken(p), asTaken(p)]; drag = { line: true } } else drag = { h: t.dataset.h, p, c: crop(), n: 0 }
      t.setPointerCapture(e.pointerId)
    })
    dev.addEventListener('pointermove', (e) => {
      if (!drag) return
      const p = spot(e)
      if (drag.line) { st.drawing = [st.drawing[0], asTaken(p)]; lay(); return }
      shape({ crop: reach(drag.c, dragged(drag.c, drag.h, p[0] - drag.p[0], p[1] - drag.p[1], nr())) }, drag.n++ ? 'drag' : 'slide-start')
    })
    for (const n of ['pointerup', 'pointercancel']) dev.addEventListener(n, () => {
      if (drag?.line) { const l = st.drawing; st.drawing = null; if (Math.hypot(l[0][0] - l[1][0], l[0][1] - l[1][1]) > 0.05) { const lines = [...cur().shape.lines, l].slice(-4); shape({ lines, ...PH.solve(lines, R) }, 'press') } else lay() }
      drag = null
    })

    const keys = cfg.global ? document : dev
    keys.addEventListener('keydown', (e) => {
      if (!dev.isConnected || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return
      const t = e.target; const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
      if (cfg.global && t.closest?.('.bar')) return
      if (t.type === 'number' && (k.startsWith('Arrow') || /^[0-9-]$/.test(k) || ['Backspace', 'Delete'].includes(k))) return
      if ((k === 'Enter' || k === ' ') && t.matches?.('button')) return
      const go = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[k]
      const group = go && t.closest?.('[role="tablist"], [role="radiogroup"]')
      let run
      if (group) {
        const all = [...group.querySelectorAll('[role="tab"], [role="radio"]')].filter((b) => !b.disabled); const i = all.indexOf(t)
        const cols = group.matches('.ed-choices.is-pictures') && !phone ? 2 : group.matches('.is-grid') ? 3 : 1
        const by = go[0] || go[1] * cols; const to = all[i + by] || (cols === 1 ? all[(i + by + all.length) % all.length] : null)
        if (to) run = () => { const { tab, preset: p, ratio } = to.dataset; if (tab) { toTab(tab); $(`[data-tab="${tab}"]`).focus({ preventScroll: true }) } else if (p !== undefined) choose(p); else { acts.ratio(ratio); $(`[data-ratio="${ratio}"]`).focus({ preventScroll: true }) } }
        else run = () => {}
      } else {
        const slider = t.matches?.('input[type="range"]') ? t : null
        const nudge = (i, by) => { if (!i || i.disabled) return; const v = clamp(Number(i.value) + by * Number(i.step) * (e.shiftKey ? 5 : 1), Number(i.min), Number(i.max)); setRow(i.dataset.adj, v, `key-${i.dataset.adj}`) }
        const zero = (i) => { const n = i.dataset.adj; setRow(n, (n === 'black' || n === 'white') && st.points === 'own' ? from()[n] : 0, 'key') }
        const focus = (n) => () => { st.row = n; $(`[data-adj="${n}"]`)?.focus({ preventScroll: true }) }
        if (st.cropping) {
          const move = () => { const h = t.dataset.h || 'move'; const by = e.shiftKey ? 0.05 : 0.01; const c = crop(); shape({ crop: reach(c, dragged(c, h, go[0] * by, go[1] * by, nr())) }, 'key-crop') }
          const next = () => { const i = RATIOS.findIndex(([id]) => id === cur().shape.ratio); acts.ratio(RATIOS[(i + 1) % RATIOS.length][0]) }
          run = go ? (slider ? (go[0] ? () => nudge(slider, go[0]) : () => { const i = SHAPES.indexOf(slider.dataset.adj) + go[1]; if (SHAPES[i]) focus(SHAPES[i])() }) : move)
            : { s: focus('st'), v: focus('v'), h: focus('hz'), a: next, o: acts.swap, Backspace: slider ? () => zero(slider) : acts.uncrop, Delete: slider ? () => zero(slider) : acts.uncrop, Enter: phone ? null : acts.apply, Escape: phone ? null : acts.uncropped, z: acts.undo }[k]
        } else {
          const rows = [...dev.querySelectorAll('[data-row]')].map((r) => r.dataset.row); const i = rows.indexOf(st.row); const input = $(`[data-adj="${st.row}"]`)
          const step = (by) => () => { const n = rows[clamp(i + by, 0, rows.length - 1)]; if (n) focus(n)() }
          const tabs = TABS().map(([id]) => id)
          const toPreset = () => { if (st.choose === 'grid') return acts.over(); toTab('preset'); $('.ed-choices [aria-checked="true"]')?.focus({ preventScroll: true }) }
          run = { ArrowUp: step(-1), ArrowDown: step(1), k: step(-1), j: step(1), ArrowLeft: () => nudge(input, -1), ArrowRight: () => nudge(input, 1), h: () => nudge(input, -1), l: () => nudge(input, 1), Backspace: input && (() => zero(input)), Delete: input && (() => zero(input)), p: toPreset, t: () => toTab(tabs[(tabs.indexOf(st.tab) + 1) % tabs.length]), c: acts.clip, r: e.shiftKey ? acts.reset : phone ? () => toTab('crop') : acts.crop, '\\': acts.original, z: acts.undo, Enter: acts.save, Escape: st.over ? acts.over : acts.cancel }[k]
        }
      }
      if (run) { e.preventDefault(); run() }
    })

    if (st.cropping && phone) st.tab = 'crop'
    if (st.cropping) st.cropFrom = cur()
    if (st.said) lookGone()
    redraw()
    if (st.raw === 'preparing' && st.wait) setTimeout(arrive, st.wait * 1000)
    st.lay = () => { lay() }
    dev.redo = st.lay
    return dev
  }

  /* 6: one photo as each start gives it. */
  async function looks(host, file, look, name) {
    const fig = document.createElement('figure'); fig.className = 'look'
    fig.innerHTML = `<canvas width="3" height="2" role="img" aria-label="${PH.PHOTOS[file].alt}, ${name}"></canvas>`
    host.append(fig)
    PH.render(await PH.base(file, 'small'), { look: PH.FILES[look] }, { canvas: fig.firstChild })
  }
  /* Scale each .pc-fit's device to the fit's width; it stays live inside. */
  function fit() {
    for (const f of document.querySelectorAll('.pc-fit')) {
      const dev = f.querySelector('.pc-device'); if (!dev) continue
      const s = Math.min(1, f.clientWidth / parseFloat(dev.style.width))
      dev.style.transformOrigin = '0 0'; dev.style.transform = `scale(${s})`
      f.style.height = `${dev.offsetHeight * s}px`
    }
  }
  function mountAll() {
    for (const el of document.querySelectorAll('[data-screen]')) mount(el, JSON.parse(el.dataset.screen))
    fit(); addEventListener('resize', fit)
    document.documentElement.dataset.ready = 'yes'
  }
  return { mount, mountAll, looks, ZERO }
})()
