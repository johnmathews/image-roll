/* The preset check, drawn live for the 261223-preset-comparison mockup. PC.ready() paints and
   measures the pictures (pictures.js); PC.mount(host, cfg) draws one device. Three options share
   the shell, the words and the figures, and differ in what the page is built round:
     A  every preset with its verdict and its photos; a photo opens in C's view
     B  one photo, Lightroom beside image-roll, zoom and pan linked
     C  one photo in one place: press F to switch, a split line, the difference map */
window.PC = (() => {
  const LIMIT = { median: 2, p95: 5 }
  const FOLDER = 'lightroom-exports'

  // ---- The data --------------------------------------------------------------------------------
  const PHOTOS = [
    ['DSCF4103', 'p1', 'A portrait by a window', 1], ['DSCF4112', 'c1', 'A lighthouse at dusk', 1.2],
    ['DSCF4121', 'lamp', 'A lamp in a dark room', 1.6], ['DSCF4108', 'leaves', 'Leaves', 1.3],
    ['DSCF4127', 'fruit', 'Market fruit', 3.1], ['DSCF4116', 's1', 'A street in hard sun', 1.1],
    ['DSCF4131', 'v1', 'A beach', 1.2], ['DSCF4134', 'neon', 'Lit signs at night', 6.5],
    ['DSCF4139', 'snow', 'Snow', 1], ['DSCF4142', 'flowers', 'Poppies', 1.7],
    ['DSCF4146', 's3', 'Three people in a street', 0.9], ['DSCF4150', 'v2', 'A sailing boat at dusk', 1.4],
    ['DSCF4155', 'door', 'An orange door', 1.6], ['DSCF4158', 'grey', 'Grey buildings', 0.8],
    ['DSCF4163', 'wood', 'A path in a wood', 1.5],
  ].map(([file, scene, alt, engine]) => ({ file, scene, alt, engine }))
  const photo = (file) => PHOTOS.find((p) => p.file === file)
  const PRESETS = [
    { id: 'none', name: 'No preset', pairs: PHOTOS.map((p) => ({ file: p.file })) },
    { id: 'warm', name: 'Warm evening', pairs: [{ file: 'DSCF4103', shadows: 0.01, profile: 0.02 }, { file: 'DSCF4112', shadows: 0.02, profile: 0.02 }] },
    { id: 'mono', name: 'Soft mono', pairs: [{ file: 'DSCF4103', shadows: 0.015 }, { file: 'DSCF4112', shadows: 0.01 }] },
    { id: 'green', name: 'Faded green', pairs: [{ file: 'DSCF4103', shadows: 0.1, profile: 0.2 }, { file: 'DSCF4112', shadows: 0.02, profile: 0.02 }] },
    { id: 'lamp', name: 'Low lamp', pairs: [{ file: 'DSCF4103', shadows: 0.01, profile: 0.03 }, { file: 'DSCF4112', shadows: 0.01 }, { file: 'DSCF4121', state: 'rendering' }] },
    { id: 'sky', name: 'Clean sky', pairs: [{ file: 'DSCF4103' }, { file: 'DSCF4112', state: 'missing' }] },
  ]
  for (const p of PRESETS) {
    for (const x of p.pairs) {
      const ph = photo(x.file)
      x.preset = p; x.alt = ph.alt; x.state ||= 'done'
      x.job = { scene: ph.scene, look: p.id, engine: p.id === 'none' ? ph.engine : 1, shadows: x.shadows || 0, profile: x.profile || 0 }
    }
  }
  const pairOf = (preset, file) => PRESETS.find((p) => p.id === preset).pairs.find((x) => x.file === file)

  let painted = null
  function ready() {
    painted ||= (async () => {
      for (const p of PRESETS) {
        for (const x of p.pairs) {
          Object.assign(x, await PX.small(x.job))
          x.pass = x.m.median <= LIMIT.median && x.m.p95 <= LIMIT.p95
          await new Promise((r) => setTimeout(r))
        }
      }
    })()
    return painted
  }

  // ---- Words -----------------------------------------------------------------------------------
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;')
  const n1 = (v) => v.toFixed(1)
  const seen = (v) => (v < 1 ? 'no difference to the eye' : v <= 2 ? 'just visible' : v <= 5 ? 'visible at a glance' : 'another colour')
  const cap = (s) => s[0].toUpperCase() + s.slice(1)
  const photos = (n) => `${n} photo${n === 1 ? '' : 's'}`

  function verdict(p) {
    const done = p.pairs.filter((x) => x.state === 'done')
    const passed = done.filter((x) => x.pass).length
    const rendering = p.pairs.filter((x) => x.state === 'rendering').length
    const missing = p.pairs.filter((x) => x.state === 'missing').length
    const word = done.some((x) => !x.pass) ? 'Fails' : rendering ? 'Rendering' : missing ? 'Export missing' : 'Passes'
    return { word, passed, done: done.length, total: p.pairs.length, rendering, missing }
  }
  const mark = (word) => word === 'Passes' ? '<span class="tag tag-pass label-small">Passes</span>'
    : word === 'Fails' ? '<span class="tag tag-fail label-small">Fails</span>' : `<span class="wait caption">${word}</span>`
  const pairWord = (x) => x.state === 'rendering' ? 'Rendering' : x.state === 'missing' ? 'Export missing' : x.pass ? 'Passes' : 'Fails'
  const list = (items) => `<ul class="m-items">${items.map((i) => `<li>${i}</li>`).join('')}</ul>`

  /* What a preset's result means, as facts. */
  function because(p) {
    const v = verdict(p)
    if (p.id === 'none') {
      return [`${v.passed} of ${photos(v.total)} pass.`, 'This is the RAW rendering alone, before any preset.',
        'A photo that fails here can fail with a preset too.']
    }
    const failed = p.pairs.filter((x) => x.state === 'done' && !x.pass)
    const out = v.word === 'Passes' ? ['Good enough to use.'] : v.word === 'Fails' ? ['Not good enough to use.'] : []
    out.push(`${v.passed} of ${photos(v.done)} pass${v.done === 1 ? 'es' : ''}${v.done < v.total ? ' so far' : ''}.`)
    for (const x of failed) {
      const f = x.m.families[0]
      out.push(`${x.file} is furthest off in ${f.name.toLowerCase()}${f.way ? `: image-roll is ${f.way}` : ''}.`)
      if (pairOf('none', x.file).pass) out.push('It passes with no preset, so the preset is the cause.')
    }
    if (v.rendering) out.push(`image-roll is rendering ${p.pairs.find((x) => x.state === 'rendering').file}.`)
    if (v.missing) out.push(`${p.pairs.find((x) => x.state === 'missing').file} has no export with this preset.`)
    return out
  }

  const MEANS = `<section class="note" data-part="means"><h2 class="label">What the scores mean</h2>
    <p>A score says how far apart two colours look.</p>
    <dl class="scale"><div><dt class="code">under 1</dt><dd>No difference to the eye</dd></div><div><dt class="code">1 to 2</dt><dd>Just visible, side by side</dd></div><div><dt class="code">2 to 5</dt><dd>Visible at a glance</dd></div><div><dt class="code">over 5</dt><dd>Another colour</dd></div></dl>
    <p class="then">A photo passes when both hold:</p>${list(['Typical is 2 or less. Half of the photo differs by no more than Typical.', 'Worst spots is 5 or less. 95% of the photo differs by no more than Worst spots.'])}
    <p class="caption dim">The measure is CIEDE2000.</p></section>`
  const LEFT_OUT = `<section class="note"><h2 class="label">What the scores leave out</h2>
    ${list(['Off in both pictures, because a LUT can’t hold them: Clarity, Texture, Dehaze, Grain, vignetting, sharpening and noise reduction.',
    'Copied only roughly, because they depend on the photo: Highlights, Shadows, Whites, Blacks, Auto and masks.',
    'Not copied: a preset’s camera profile and its white balance in Kelvin.'])}
    <p class="then">A preset that uses the first group looks different in Lightroom, also when it passes here.</p></section>`

  // ---- Parts -----------------------------------------------------------------------------------
  const key = (k) => `<kbd class="kbd-desk">${k}</kbd>`
  const btn = (label, act, o = {}) => `<button class="btn btn-${o.kind || 'secondary'} label" type="button" data-act="${act}"${o.pressed === undefined ? '' : ` aria-pressed="${o.pressed}"`}${o.off ? ' disabled' : ''}>${label}${o.key ? key(o.key) : ''}</button>`

  function shell(st, main) {
    const side = st.w >= 1000 ? `<div class="side"><p class="side-name title-2">image-roll</p>
      <nav aria-label="Rolls"><p class="rolls-h caption">Rolls</p><ul class="rolls">${[['2026-12-21_x100vi_01', '64 shots · in review'], ['2026-12-11_x100vi_01', '48 shots · uploaded'], ['2026-12-02_x100vi_02', '36 shots · uploaded']].map(([a, b]) => `<li><span class="roll"><span class="roll-name code">${a}</span><span class="roll-meta caption">${b}</span></span></li>`).join('')}</ul></nav>
      <div class="side-acct"><ul><li><span class="acct-row" aria-current="page">Presets</span></li><li><span class="acct-row">Profile</span></li><li><span class="acct-row">Settings</span></li><li><span class="acct-row">Log out</span></li></ul></div></div>`
      : `<div class="side-narrow"><p class="title-2">image-roll</p><span class="label">Rolls</span><span class="label">Search</span><span class="label">Commands</span></div>`
    return `${side}<div class="main">${main}</div>`
  }

  function head(st) {
    const vs = PRESETS.filter((p) => p.id !== 'none').map((p) => verdict(p).word)
    const count = (f) => vs.filter(f).length
    const waits = count((w) => w === 'Rendering' || w === 'Export missing')
    const counts = st.empty ? '' : `<ul class="counts caption"><li><b class="title-3">${vs.length}</b> presets</li><li><b class="title-3">${count((w) => w === 'Passes')}</b> pass</li><li><b class="title-3">${count((w) => w === 'Fails')}</b> fails</li><li><b class="title-3">${waits}</b> not finished</li></ul>`
    return `<header class="head"><div class="head-title"><p class="crumb caption">Presets</p><h1 class="title-1">${FOLDER}</h1></div>${counts}${btn('Check for new exports', 'check')}</header>
      <p class="said caption" role="status">${st.said || ''}</p>`
  }

  const empty = () => `<div class="empty-wrap"><section class="msg"><p class="label">No exports yet</p>
    ${list(['Export the chart and your 15 RAW photos from Lightroom with no preset.', 'Export the chart and the same 2 photos with each preset.', `Put the folder <code>${FOLDER}</code> on the server.`])}
    <p>Then check for new exports. Every step is in <code>docs/presets.md</code>, §2.</p></section></div><div class="notes">${MEANS}${LEFT_OUT}</div>`

  // ---- A: the presets --------------------------------------------------------------------------
  function tile(st, x) {
    const id = `${x.preset.id}/${x.file}`
    const here = st.at === id
    const lost = x.state !== 'done'
    const words = x.state === 'done'
      ? `<span class="caption">Typical ${n1(x.m.median)} · Worst spots ${n1(x.m.p95)}</span><span class="caption dim">${cap(seen(x.m.median))}</span>`
      : `<span class="caption dim">${x.state === 'rendering' ? 'The score comes when it is done.' : 'Lightroom’s export is not in the folder.'}</span>`
    const half = (which) => {
      const gone = (which === 'ours' && x.state === 'rendering') || (which === 'lightroom' && x.state === 'missing')
      return gone ? `<span class="half is-${which} is-gone caption">${which === 'ours' ? 'Rendering…' : 'No export'}</span>` : `<span class="half is-${which}"><img src="${x[which]}" alt="" draggable="false"></span>`
    }
    return `<button class="tile${lost ? ' is-waiting' : ''}" type="button" data-open="${id}" tabindex="${here ? 0 : -1}" aria-label="${esc(`${x.file}, ${x.preset.name}. ${pairWord(x)}.${x.state === 'done' ? ` Typical ${n1(x.m.median)}, worst spots ${n1(x.m.p95)}.` : ''}`)}">
      <span class="tile-photo">${half('lightroom')}${half('ours')}<span class="tag code-small at-left">Lightroom</span><span class="tag code-small at-right">image-roll</span></span>
      <span class="tile-row"><span class="code">${x.file}</span>${mark(pairWord(x))}</span>${words}</button>`
  }
  function overview(st) {
    // The presets first: they are the question. The photos with no preset explain a failure.
    const rows = [...PRESETS.slice(1), PRESETS[0]].map((p) => {
      const v = verdict(p)
      const few = 4
      // The photos that fail come first, so a closed row never hides one.
      const pairs = p.id === 'none' ? [...p.pairs].sort((a, b) => a.pass - b.pass) : p.pairs
      const shown = pairs.length > few && !st.all && p.id === 'none' ? pairs.slice(0, few) : pairs
      const more = p.id === 'none' ? btn(st.all ? 'Show fewer photos' : `Show all ${photos(pairs.length)}`, 'all') : ''
      const word = p.id === 'none' ? `<span class="caption dim">${v.passed} of ${v.total} pass</span>` : mark(v.word)
      return `<section class="preset" data-preset="${p.id}" aria-label="${p.name}"><div class="preset-words"><div class="preset-h"><h2 class="title-3">${p.name}</h2>${word}</div>${list(because(p).slice(p.id === 'none' ? 1 : 0))}${more}</div><div class="tiles">${shown.map((x) => tile(st, x)).join('')}</div></section>`
    }).join('')
    return `<div class="rule caption"><p>A preset passes when every photo of it is at 2 or less, and its worst spots at 5 or less. At 2, a difference is just visible side by side.</p>${btn('What the scores mean', 'means', { kind: 'quiet' })}</div>${rows}<div class="notes">${MEANS}${LEFT_OUT}</div>`
  }

  // ---- B and C: one photo ----------------------------------------------------------------------
  function meter(name, v, limit, says) {
    const f = Math.min(1, v / 10)
    return `<div class="meter"><div class="meter-top"><span>${name}</span><span class="code">${n1(v)}</span></div>
      <div class="meter-track" aria-hidden="true"><span style="width:${f * 100}%"></span><i style="left:${limit * 10}%"></i></div>
      <p class="caption dim">${cap(seen(v))} · ${v > limit ? 'over the' : ''} limit ${v > limit ? 'of ' : ''}${limit}. ${says}</p></div>`
  }
  function facts(st, x) {
    if (x.state !== 'done') {
      const why = x.state === 'missing'
        ? `<section><h3 class="label">${x.file} has no export with ${x.preset.name}</h3>${list([`image-roll looked for <code>${x.file}.tif</code> in <code>${FOLDER}/${x.preset.name}/</code>.`, `The folder holds <code>${x.file}-2.tif</code>, a name Lightroom gives a second export.`, 'image-roll’s own picture is ready.'])}<p class="then">Export the photo again under its own name, then check for new exports.</p></section>`
        : `<section><h3 class="label">image-roll is rendering ${x.file}</h3>${list(['Lightroom’s export is here.', 'The score and the map come when the picture is done.'])}<p class="then">This page updates by itself.</p></section>`
      return `<div class="facts">${why}${LEFT_OUT}</div>`
    }
    const plain = pairOf('none', x.file)
    const fams = x.m.families.slice(0, 4)
    const compare = x.preset.id === 'none' ? '' : `<p class="caption dim">With no preset this photo has ${n1(plain.m.median)} and ${n1(plain.m.p95)}: it ${plain.pass ? 'passes' : 'fails'}.${!x.pass && plain.pass ? ' The preset is the cause.' : ''}</p>`
    return `<div class="facts"><section data-part="score"><h3 class="fact-h caption">Score</h3>
        ${meter('Typical', x.m.median, LIMIT.median, 'Half of the photo differs by no more than this.')}${meter('Worst spots', x.m.p95, LIMIT.p95, '95% of the photo differs by no more than this.')}${compare}</section>
      <section data-part="where"><h3 class="fact-h caption">Where it differs</h3><dl class="fams">${fams.map((f) => `<div><dt>${f.name}</dt><dd><span class="caption dim">${f.median >= 1 && f.way ? `image-roll is ${f.way}` : ''}</span><span class="code">${n1(f.median)}</span></dd></div>`).join('')}</dl>
        <p class="caption dim">The typical score of each kind of colour, the furthest off first.</p></section>${LEFT_OUT}${st.w < 1000 ? MEANS : ''}</div>`
  }
  function picker(st) {
    const p = PRESETS.find((q) => q.id === st.preset)
    const presets = `<div class="pick" role="group" aria-label="Presets"><span class="pick-h caption">Presets</span>${PRESETS.map((q) => `<button class="btn btn-quiet label" type="button" data-preset-to="${q.id}" aria-pressed="${q.id === st.preset}">${q.name} <span class="caption dim">${q.id === 'none' ? `${verdict(q).passed} of ${verdict(q).total}` : verdict(q).word}</span></button>`).join('')}</div>`
    const row = `<div class="pick" role="group" aria-label="Photos"><span class="pick-h caption">Photos</span>${p.pairs.map((x) => `<button class="btn btn-quiet code" type="button" data-photo-to="${x.file}" aria-pressed="${x.file === st.file}">${x.file} <span class="caption dim">${pairWord(x)}</span></button>`).join('')}</div>`
    return `<div class="picker">${presets}${row}</div>`
  }
  const legend = (x) => `<div class="map-legend caption"><p class="caption-strong">Difference map</p><ul><li><span class="chip"></span>2 or less, ${Math.round(x.m.shares.same * 100)}% of the photo</li><li><span class="chip is-seen"></span>2 to 5, ${Math.round(x.m.shares.seen * 100)}%</li><li><span class="chip is-off"></span>Over 5, ${Math.round(x.m.shares.off * 100)}%</li></ul></div>`
  const gone = (which) => `<div class="gone"><p>${which === 'ours' ? 'Rendering…' : 'No export'}</p></div>`
  const layer = (x, which) => ((which === 'ours' && x.state === 'rendering') || (which === 'lightroom' && x.state === 'missing')) ? gone(which)
    : `<img data-pic="${which}" src="${x[which]}" alt="${esc(`${x.alt}, ${which === 'ours' ? 'rendered by image-roll' : 'exported from Lightroom'}`)}" draggable="false">`
  const map = (x) => `<div class="map"><img class="map-grey" src="${x.ours}" alt="The difference map of ${x.file}"><span class="map-seen"></span><span class="map-off"></span></div>`

  function pair(st, x) {
    const box = (which, name, inner) => `<figure class="pane-photo" data-pane="${which}"><div class="view">${inner}</div><figcaption class="tag code-small">${name}</figcaption></figure>`
    return `<div class="pair">${box('lightroom', 'Lightroom', layer(x, 'lightroom'))}${box('ours', st.map ? 'Difference map' : 'image-roll', st.map ? map(x) : layer(x, 'ours'))}</div>`
  }
  function single(st, x) {
    const split = st.split && x.state === 'done' && !st.map
    const words = split ? '' : st.map && st.show === 'ours' ? 'Difference map' : st.show === 'ours' ? 'image-roll' : 'Lightroom'
    return `<div class="single${split ? ' is-split' : ''}" data-show="${st.show}" style="--split:${st.at50}"><figure class="pane-photo" data-pane="one"><div class="view is-ours">${st.map ? map(x) : layer(x, 'ours')}</div><div class="view is-lightroom">${layer(x, 'lightroom')}</div>
      ${split ? '<span class="divider" aria-hidden="true"></span><span class="tag code-small at-left">Lightroom</span><span class="tag code-small at-right">image-roll</span>' : `<figcaption class="tag code-small" data-part="which">${words}</figcaption>`}</figure>
      ${split ? `<label class="wslider"><span class="sr-only">Where the split sits: Lightroom at the left, image-roll at the right</span><input type="range" min="0" max="100" value="${st.at50}" data-split style="--f:${st.at50 / 100}"></label>` : ''}</div>`
  }

  function viewer(st) {
    const x = pairOf(st.preset, st.file)
    const isPair = st.opt === 'B'
    const done = x.state === 'done'
    const i = x.preset.pairs.indexOf(x)
    const phone = st.w < 640
    const back = st.opt === 'A' ? `<header class="detail-head">${btn('Back to presets', 'back', { kind: 'quiet', key: 'Esc' })}<p class="caption dim">Photo ${i + 1} of ${x.preset.pairs.length}</p></header>` : ''
    const title = `<div class="view-title"><h${st.opt === 'A' ? 1 : 2} class="title-1" tabindex="-1" data-title>${x.preset.name} <span class="shot-file">${x.file}</span></h${st.opt === 'A' ? 1 : 2}>${mark(pairWord(x))}</div>`
    const tools = `<div class="tools" role="group" aria-label="View">${isPair ? '' : btn('Show Lightroom', 'flip', { pressed: st.show === 'lightroom', key: 'F', off: !!st.split })}${isPair ? '' : btn('Split', 'split', { kind: 'quiet', pressed: !!st.split, key: 'S', off: !done })}${btn('Difference map', 'map', { kind: 'quiet', pressed: !!st.map, key: 'D', off: !done })}
      <span class="zoom">${btn('Worst spot', 'spot', { kind: 'quiet', key: 'W', off: !done })}${btn('Zoom in', 'in', { kind: 'quiet', key: '+', off: st.z >= 8 })}${btn('Zoom out', 'out', { kind: 'quiet', key: '−', off: st.z <= 1 })}${btn('Fit', 'fit', { kind: 'quiet', key: '0', off: st.z === 1 })}<span class="caption dim" data-part="zoom" role="status">${st.z}×</span></span></div>`
    const nav = phone ? `<div class="shot-nav">${btn('Previous photo', 'prev', { off: i === 0 })}<span class="caption dim">${i + 1} of ${x.preset.pairs.length}</span>${btn('Next photo', 'next', { off: i === x.preset.pairs.length - 1 })}</div>` : ''
    const stage = `${isPair ? pair(st, x) : single(st, x)}${st.map && done ? legend(x) : ''}`
    const wide = !isPair && st.w >= 1200
    const body = wide ? `${st.opt === 'A' ? '' : picker(st)}${title}<div class="wide"><div class="wide-main">${stage}${tools}</div>${facts(st, x)}</div>` : phone ? `${title}${stage}${nav}${tools}${st.opt === 'A' ? '' : picker(st)}${facts(st, x)}`
      : `${st.opt === 'A' ? '' : picker(st)}${title}${stage}${tools}${facts(st, x)}`
    return `${back}<div class="viewer">${body}</div>`
  }

  function keysBar(st) {
    if (st.w < 640 || st.empty) return ''
    const h = (ks, w) => `<span class="key caption">${ks.map((k) => `<kbd>${k}</kbd>`).join('')}${w}</span>`
    const bar = st.page === 'list'
      ? [h(['L', 'H'], 'Photo'), h(['J', 'K'], 'Preset'), h(['⏎'], 'Open')]
      : [h(['L', 'H'], 'Photo'), h(['J', 'K'], 'Preset'), ...(st.opt === 'B' ? [] : [h(['F'], 'Switch, or hold to look'), h(['S'], 'Split')]), h(['D'], 'Difference map'), h(['W'], 'Worst spot'), h(['+', '−', '0'], 'Zoom'), h(['⇧←', '⇧→'], 'Move when zoomed'), ...(st.opt === 'A' ? [h(['Esc'], 'Back')] : [])]
    return `<footer class="keys">${bar.join('')}</footer>`
  }

  // ---- Behaviour -------------------------------------------------------------------------------
  function mount(host, cfg) {
    const st = { opt: 'A', w: 1000, page: 'list', preset: 'green', file: 'DSCF4103', show: 'ours', split: false, at50: 50, map: false, z: 1, x: 0.5, y: 0.5, all: false, empty: false, at: 'warm/DSCF4103', ...cfg }
    if (st.opt !== 'A') st.page = 'photo'
    const dev = document.createElement('div')
    dev.className = `pc-device${st.w < 640 ? ' is-phone' : st.w < 1000 ? ' is-mid' : ''}`
    dev.style.width = `${st.w}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    if (!cfg.global) { dev.tabIndex = 0; dev.setAttribute('role', 'region'); dev.setAttribute('aria-label', `Option ${st.opt}, ${st.w < 640 ? 'phone' : 'desktop'}, live`) }

    const $ = (q) => dev.querySelector(q)
    const scroller = () => $('.scroll')
    const current = () => pairOf(st.preset, st.file)

    function draw(focus) {
      const top = scroller()?.scrollTop || 0
      const inner = st.empty ? head(st) + empty() : st.page === 'list' ? head(st) + overview(st) : (st.opt === 'A' ? '' : head(st)) + viewer(st)
      dev.innerHTML = shell(st, `<div class="scroll">${inner}</div>${keysBar(st)}`)
      scroller().scrollTop = top
      if (st.page === 'photo' && !st.empty) { place(); sharpen() }
      if (focus) $(focus)?.focus({ preventScroll: true })
    }
    /* The large pictures and the map's stencils replace the small ones when they are painted. */
    function sharpen() {
      const x = current()
      PX.large(x.job).then((big) => {
        if (current() !== x) return
        for (const img of dev.querySelectorAll('[data-pic]')) {
          // Decoded first, so the small picture never gives way to a blank one.
          const next = new Image()
          next.src = big[img.dataset.pic]
          next.decode().then(() => { img.src = next.src }, () => {})
        }
        for (const [q, k] of [['.map-seen', 'seen'], ['.map-off', 'off']]) {
          const el = $(q)
          if (el) { el.style.webkitMaskImage = `url(${big[k]})`; el.style.maskImage = `url(${big[k]})` }
        }
      })
    }
    function place() {
      const m = 0.5 / st.z
      st.x = Math.min(1 - m, Math.max(m, st.x)); st.y = Math.min(1 - m, Math.max(m, st.y))
      for (const v of dev.querySelectorAll('.pane-photo')) {
        v.style.setProperty('--z', st.z); v.style.setProperty('--x', `${(0.5 - st.x) * 100}%`); v.style.setProperty('--y', `${(0.5 - st.y) * 100}%`)
        v.classList.toggle('is-zoomed', st.z > 1)
      }
      const label = $('[data-part="zoom"]')
      if (label) label.textContent = `${st.z}×`
      for (const [a, off] of [['in', st.z >= 8], ['out', st.z <= 1], ['fit', st.z === 1]]) {
        const b = $(`[data-act="${a}"]`)
        if (b) b.disabled = off
      }
    }
    function show(which) {
      st.show = which
      const one = $('.single')
      if (!one) return
      one.dataset.show = which
      const words = $('[data-part="which"]')
      if (words) words.textContent = which === 'lightroom' ? 'Lightroom' : st.map ? 'Difference map' : 'image-roll'
      $('[data-act="flip"]')?.setAttribute('aria-pressed', String(which === 'lightroom'))
    }
    const can = () => st.page === 'photo' && !st.empty
    /* One rule for F, the button and a press on the photo: a short press switches, a long one looks. */
    let held = null
    const down = () => { if (!held && can() && !st.split && st.opt !== 'B') { held = { at: performance.now(), was: st.show }; show(st.show === 'ours' ? 'lightroom' : 'ours') } }
    const up = (always) => { if (!held) return; const h = held; held = null; if (always || performance.now() - h.at > 300) show(h.was) }

    function zoom(by) {
      st.z = by === 0 ? 1 : Math.min(8, Math.max(1, st.z * by))
      const lost = document.activeElement
      place()
      if (lost?.disabled) $(st.z === 1 ? '[data-act="in"]' : '[data-act="out"]')?.focus({ preventScroll: true })
    }
    const pan = (dx, dy) => { if (st.z > 1) { st.x += dx / st.z; st.y += dy / st.z; place() } }
    function to(preset, file, focus) {
      const p = PRESETS.find((q) => q.id === preset)
      st.preset = preset
      st.file = p.pairs.some((x) => x.file === file) ? file : p.pairs[0].file
      st.at = `${st.preset}/${st.file}`
      st.show = 'ours'; st.z = 1; st.x = st.y = 0.5
      if (current().state !== 'done') st.map = st.split = false
      draw(focus)
    }
    function step(photoBy, presetBy, focus) {
      const p = PRESETS.findIndex((q) => q.id === st.preset)
      if (presetBy) { const q = PRESETS[p + presetBy]; if (q) to(q.id, st.file, focus); return }
      const x = PRESETS[p].pairs[PRESETS[p].pairs.indexOf(current()) + photoBy]
      if (x) to(st.preset, x.file, focus)
    }
    /* On the list the keys move focus: L and H along every photo, J and K to another preset. */
    function walk(by, row) {
      const all = [...dev.querySelectorAll('.tile')]
      let i = all.findIndex((t) => t.dataset.open === st.at)
      if (row) {
        const rows = [...dev.querySelectorAll('.preset')]
        const r = rows[rows.indexOf(all[Math.max(0, i)].closest('.preset')) + by]
        if (!r) return
        i = all.indexOf(r.querySelector('.tile'))
      } else i += by
      const t = all[i]
      if (!t) return
      all.forEach((o) => { o.tabIndex = o === t ? 0 : -1 })
      st.at = t.dataset.open
      t.focus({ preventScroll: true })
      t.closest(row ? '.preset' : '.tile').scrollIntoView({ block: 'nearest' })
    }
    const open = (id) => { const [p, f] = id.split('/'); st.page = 'photo'; st.back = scroller().scrollTop; to(p, f); scroller().scrollTop = 0; $('[data-title]').focus({ preventScroll: true }) }
    const acts = {
      check: () => { st.said = st.empty ? 'Checked. The folder is still empty.' : 'Checked. No new exports.'; draw('[data-act="check"]') },
      all: () => { st.all = !st.all; if (!st.all && st.at.startsWith('none/')) st.at = 'warm/DSCF4103'; draw('[data-act="all"]') },
      means: () => $('[data-part="means"]').scrollIntoView({ block: 'start' }),
      back: () => { st.page = 'list'; if (st.preset === 'none') st.all = true; draw(); scroller().scrollTop = st.back || 0; const t = $(`[data-open="${st.at}"]`); t?.focus({ preventScroll: true }); t?.scrollIntoView({ block: 'nearest' }) },
      split: () => { st.split = !st.split; st.map = false; st.show = 'ours'; draw('[data-act="split"]') },
      map: () => { st.map = !st.map; st.split = false; st.show = 'ours'; draw('[data-act="map"]') },
      spot: () => { const { spot } = current().m; st.z = 4; st.x = spot.x; st.y = spot.y; place() },
      in: () => zoom(2), out: () => zoom(0.5), fit: () => zoom(0),
      prev: () => step(-1, 0, '[data-act="prev"]'), next: () => step(1, 0, '[data-act="next"]'),
    }

    dev.addEventListener('click', (e) => {
      const b = e.target.closest('button')
      if (!b || b.disabled) return
      if (b.dataset.open) return open(b.dataset.open)
      if (b.dataset.presetTo) return to(b.dataset.presetTo, st.file, `[data-preset-to="${b.dataset.presetTo}"]`)
      if (b.dataset.photoTo) return to(st.preset, b.dataset.photoTo, `[data-photo-to="${b.dataset.photoTo}"]`)
      // The pointer's press on Show Lightroom is handled below; Enter and Space arrive here alone.
      if (b.dataset.act === 'flip') { if (e.detail === 0) show(st.show === 'ours' ? 'lightroom' : 'ours'); return }
      acts[b.dataset.act]?.()
    })
    dev.addEventListener('input', (e) => {
      if (!e.target.matches('[data-split]')) return
      st.at50 = Number(e.target.value)
      e.target.style.setProperty('--f', st.at50 / 100)
      $('.single').style.setProperty('--split', st.at50)
    })
    let drag = null
    dev.addEventListener('pointerdown', (e) => {
      if (e.button) return
      if (e.target.closest('[data-act="flip"]:not(:disabled)')) { down(); return }
      const v = e.target.closest('.pane-photo')
      if (!v) return
      if (st.z > 1 || st.split) { drag = { x: e.clientX, y: e.clientY, box: v.getBoundingClientRect(), moved: false }; v.setPointerCapture?.(e.pointerId); if (st.split && st.z === 1) slide(e) } else if (st.opt !== 'B') down()
    })
    function slide(e) {
      const input = $('[data-split]')
      input.value = String(Math.round(((e.clientX - drag.box.left) / drag.box.width) * 100))
      input.dispatchEvent(new Event('input', { bubbles: true }))
    }
    dev.addEventListener('pointermove', (e) => {
      if (!drag) return
      if (st.split && st.z === 1) return slide(e)
      st.x -= (e.clientX - drag.x) / drag.box.width / st.z; st.y -= (e.clientY - drag.y) / drag.box.height / st.z
      drag.x = e.clientX; drag.y = e.clientY
      place()
    })
    const end = (e) => { drag = null; up(e.type === 'pointercancel') }
    addEventListener('pointerup', end); addEventListener('pointercancel', end)
    dev.addEventListener('contextmenu', (e) => { if (e.target.closest('.pane-photo')) e.preventDefault() })

    const keys = cfg.global ? document : dev
    keys.addEventListener('keydown', (e) => {
      if (!dev.isConnected || e.metaKey || e.ctrlKey || e.altKey || st.empty) return
      const range = e.target.matches?.('input')
      const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
      const arrow = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[k]
      if (range && (arrow || k === 'Home' || k === 'End')) return
      let run = null
      if (st.page === 'list') {
        run = { l: () => walk(1), ArrowRight: () => walk(1), h: () => walk(-1), ArrowLeft: () => walk(-1), j: () => walk(1, true), ArrowDown: () => walk(1, true), k: () => walk(-1, true), ArrowUp: () => walk(-1, true) }[k]
      } else if (arrow && e.shiftKey) {
        run = () => pan(arrow[0] * 0.15, arrow[1] * 0.15)
      } else {
        const act = (name) => () => { const b = $(`[data-act="${name}"]`); if (b && !b.disabled) acts[name]() }
        run = { l: () => step(1, 0, '[data-title]'), ArrowRight: () => step(1, 0, '[data-title]'), h: () => step(-1, 0, '[data-title]'), ArrowLeft: () => step(-1, 0, '[data-title]'), j: () => step(0, 1, '[data-title]'), ArrowDown: () => step(0, 1, '[data-title]'), k: () => step(0, -1, '[data-title]'), ArrowUp: () => step(0, -1, '[data-title]'),
          d: act('map'), s: act('split'), w: act('spot'), '+': act('in'), '=': act('in'), '-': act('out'), 0: act('fit'), f: () => { if (!e.repeat) down() }, Escape: st.opt === 'A' ? acts.back : null }[k]
      }
      if (run) { e.preventDefault(); run() }
    })
    keys.addEventListener('keyup', (e) => { if (e.key.toLowerCase() === 'f') up() })
    addEventListener('blur', () => up(true))

    draw()
    host.append(dev)
    if (st.page === 'photo' && !st.empty) place()
    if (cfg.scrollTo) requestAnimationFrame(() => { const t = $(cfg.scrollTo); if (t) scroller().scrollTop = t.offsetTop - 12 })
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
  async function mountAll() {
    await ready()
    for (const el of document.querySelectorAll('[data-screen]')) { const cfg = JSON.parse(el.dataset.screen); el.textContent = ''; mount(el, cfg) }
    fit()
    addEventListener('resize', fit)
    document.documentElement.dataset.ready = 'yes'
  }
  return { ready, mount, mountAll, PRESETS, verdict }
})()
