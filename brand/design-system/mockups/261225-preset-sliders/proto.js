/* The Presets page with sliders that define a preset, drawn live for the 261225-preset-sliders
   mockup. The page is the built one (../261225-preset-verdict, option B, whose proto.js this file
   comes from). What an option changes is where the three sliders stand:
     A  a panel beside the photo, in the place of the facts
     B  a view of its own, with all photos of the preset at once
   PV.mount(host, cfg) draws one device. The scores are ../261225-preset-verdict/scores.js. */
window.PV = (() => {
  const LIMIT = { typical: 3, worst: 8 }
  const BADLY = { typical: LIMIT.typical * 2, worst: LIMIT.worst * 2 }
  const ONE_IN = 5

  // ---- The data: names, pictures and results are made up ---------------------------------------
  const PHOTOS = [
    ['DSCF4103', 'p1', 'A portrait by a window'], ['DSCF4108', 'leaves', 'Leaves'], ['DSCF4112', 'c1', 'A lighthouse at dusk'],
    ['DSCF4116', 's1', 'A street in hard sun'], ['DSCF4121', 'lamp', 'A lamp in a dark room'], ['DSCF4127', 'fruit', 'Market fruit'],
    ['DSCF4131', 'v1', 'A beach'], ['DSCF4134', 'neon', 'Lit signs at night'], ['DSCF4139', 'snow', 'Snow'],
    ['DSCF4142', 'flowers', 'Poppies'], ['DSCF4146', 's3', 'Three people in a street'], ['DSCF4150', 'v2', 'A sailing boat at dusk'],
    ['DSCF4155', 'door', 'An orange door'], ['DSCF4158', 'grey', 'Grey buildings'], ['DSCF4163', 'wood', 'A path in a wood'],
  ].map(([file, scene, alt], i) => ({ file, scene, alt, i }))
  const MID = { engine: 2.6, shadows: 0.1, profile: 0.1 }
  const FAR = { engine: 4, shadows: 0.12, profile: 0.2 }
  const DEFS = [
    { id: 'none', name: null, off: { snow: FAR, door: FAR } },
    { id: 'green', name: 'Faded green', off: { p1: MID, leaves: MID, flowers: FAR, door: FAR, wood: FAR } },
    { id: 'lamp', name: 'Low lamp', off: { leaves: MID }, late: 9 },
    { id: 'mono', name: 'Soft mono', off: { lamp: FAR }, saved: { s: 15, c: 30, h: -20 } },
    { id: 'sky', name: 'Clean sky', off: { snow: FAR }, lost: ['s3'] },
    { id: 'warm', name: 'Warm evening', off: { flowers: FAR, door: FAR } },
  ]
  const jobOf = (d, p) => ({ scene: p.scene, look: d.id, engine: 0.8 + (p.i % 5) * 0.2, shadows: 0.02, profile: 0.02, ...d.off[p.scene] })

  const resultOf = (m) => m.median > BADLY.typical || m.p95 > BADLY.worst ? 'badly' : m.median > LIMIT.typical || m.p95 > LIMIT.worst ? 'fails' : 'passes'
  /* A check: every preset with its photos. In a running one the last preset is not finished. */
  function check(running) {
    return DEFS.map((d) => {
      const photos = PHOTOS.map((p) => {
        const x = { ...p, job: jobOf(d, p), m: window.PV_SCORES?.[`${d.id}/${p.file}`] || null }
        x.state = running && d.late !== undefined && p.i >= d.late ? 'rendering' : d.lost?.includes(p.scene) ? 'lost' : x.m ? resultOf(x.m) : 'rendering'
        if (x.state === 'lost' || x.state === 'rendering') x.m = null
        return x
      })
      const n = (s) => photos.filter((x) => x.state === s).length
      const c = { badly: n('badly'), fails: n('fails'), lost: n('lost'), passes: n('passes'), rendering: n('rendering'), of: photos.length }
      c.may = Math.floor(c.of / ONE_IN)
      c.failing = c.badly + c.fails + c.lost
      // A verdict comes as soon as no later photo can change it.
      c.verdict = c.badly || c.failing > c.may ? 'fails' : c.rendering ? 'rendering' : 'passes'
      return { ...d, photos, c }
    })
  }

  // ---- Words -----------------------------------------------------------------------------------
  const WORD = { badly: 'Fails badly', fails: 'Fails', lost: 'Not compared', passes: 'Passes', rendering: 'Rendering' }
  const ORDER = ['badly', 'fails', 'lost', 'rendering', 'passes']
  const n1 = (v) => v.toFixed(1)
  const cap = (s) => s[0].toUpperCase() + s.slice(1)
  const seen = (v) => (v < 1 ? 'no difference to the eye' : v <= 2 ? 'just visible' : v <= 5 ? 'visible at a glance' : 'another colour')
  const photosN = (n) => `${n} photo${n === 1 ? '' : 's'}`
  const nameOf = (p) => p.name || 'No preset'

  /* The verdict's word and what follows it. The number always counts the word before it. */
  function verdictOf(p) {
    const { c } = p
    if (!p.name) return ['', `${c.passes} of ${c.of}`]
    if (c.verdict === 'passes') return ['Passes', `${c.passes} of ${c.of}`]
    if (c.verdict === 'rendering') return ['Rendering', `${c.of - c.rendering} of ${c.of}`]
    return ['Fails', c.failing > c.may ? `${c.failing} of ${c.of}` : `${c.badly} badly`]
  }
  /* The reasons, the deciding one first. */
  function reasons(p) {
    const { c } = p
    const out = []
    const may = `Up to ${c.may} of ${c.of} may.`
    for (const x of p.photos.filter((x) => x.state === 'badly')) {
      const over = x.m.median > BADLY.typical ? `Typical is ${n1(x.m.median)}, over ${BADLY.typical}` : `Worst spots is ${n1(x.m.p95)}, over ${BADLY.worst}`
      out.push(`${x.file} fails badly: ${over}.`, 'No photo may fail badly.')
    }
    if (c.lost) {
      if (c.fails) out.push(`${photosN(c.fails)} fail${c.fails === 1 ? 's' : ''}.`)
      out.push(`${photosN(c.lost)} can’t be compared, and counts as failing.`, `That makes ${c.failing}. ${may}`)
    } else if (c.failing - c.badly || !c.badly) out.push(`${c.failing ? photosN(c.failing) : 'No photo'} fail${c.failing > 1 ? '' : 's'}${c.rendering ? ' so far' : ''}. ${may}`)
    if (!c.badly) out.push(`None fails badly${c.rendering ? ' so far' : ''}.`)
    if (c.rendering) out.unshift(`${c.of - c.rendering} of ${photosN(c.of)} are done.`)
    return out
  }

  // ---- Parts -----------------------------------------------------------------------------------
  const list = (items) => `<ul class="m-items">${items.map((i) => `<li>${i}</li>`).join('')}</ul>`
  const key = (k) => `<kbd class="kbd-desk">${k}</kbd>`
  const btn = (label, act, o = {}) => `<button class="btn btn-${o.kind || 'secondary'} label" type="button" data-act="${act}"${o.pressed === undefined ? '' : ` aria-pressed="${o.pressed}"`}${o.off ? ' disabled' : ''}>${label}${o.key ? key(o.key) : ''}</button>`
  /* VerdictTag: a box for Passes and Fails, plain words for the rest. */
  const tag = (word) => word === 'Passes' ? '<span class="tag tag-pass label-small">Passes</span>'
    : /^Fails/.test(word) ? `<span class="tag tag-fail label-small">${word}</span>` : `<span class="wait caption">${word}</span>`

  function shell(st, main) {
    const side = st.w >= 1000 ? `<div class="side"><p class="side-name title-2">image-roll</p>
      <nav aria-label="Rolls"><p class="rolls-h caption">Rolls</p><ul class="rolls"><li><span class="roll"><span class="roll-name code">2026-12-11_demo_01</span><span class="roll-meta caption">43 shots · in review</span></span></li></ul></nav>
      <div class="side-acct"><ul><li><span class="acct-row" aria-current="page">Presets</span></li><li><span class="acct-row">Profile</span></li><li><span class="acct-row">Settings</span></li><li><span class="acct-row">Log out</span></li></ul></div></div>`
      : '<div class="side-narrow"><p class="title-2">image-roll</p><span class="label">Rolls</span><span class="label">Search</span><span class="label">Commands</span></div>'
    return `${side}<div class="main">${main}</div>`
  }
  function head(st) {
    const named = st.check.filter((p) => p.name)
    const n = (v) => named.filter((p) => p.c.verdict === v).length
    const counts = [[named.length, 'presets'], [n('passes'), n('passes') === 1 ? 'passes' : 'pass'], [n('fails'), n('fails') === 1 ? 'fails' : 'fail'], [n('rendering'), 'not finished']]
    return `<header class="head"><div class="head-title"><p class="crumb caption">Presets</p><h1 class="title-1">lightroom-exports</h1>${st.running ? '' : '<p class="crumb caption">Checked on 2026-12-25 at 10:40</p>'}</div>
      <ul class="counts caption">${counts.map(([a, b]) => `<li><b class="title-3">${a}</b> ${b}</li>`).join('')}</ul>${btn('Check for new results', 'check')}</header>
      <p class="said caption" role="status">${st.running ? 'A preset check is running. This page updates by itself.' : ''}</p>`
  }

  // ---- The sliders -----------------------------------------------------------------------------
  const ZERO = { s: 0, c: 0, h: 0 }
  const SLIDERS = [['s', 'Shadows', 'Right makes the dark parts lighter.'], ['c', 'Midtone contrast', 'Right spreads the middle greys further apart.'], ['h', 'Highlights', 'Left makes the bright parts darker.']]
  const same = (a, b) => a.s === b.s && a.c === b.c && a.h === b.h
  const signed = (v) => (v > 0 ? `+${v}` : v < 0 ? `−${-v}` : '0')
  /* One tone curve for the whole picture: 65 points, x and y as stored in the file, never falling. */
  function table({ s, c, h }) {
    const at = (x, m) => Math.exp(-(((x - m) / 0.12) ** 2) / 2)
    let top = 0
    return Array.from({ length: 65 }, (_, i) => {
      const x = i / 64
      let y = x + (0.09 * s * at(x, 0.24)) / 100 + (0.09 * h * at(x, 0.78)) / 100
      if (x > 0.2 && x < 0.76) y -= (0.035 * c * Math.sin((2 * Math.PI * (x - 0.2)) / 0.56)) / 100
      top = Math.max(top, Math.min(1, Math.max(0, y)))
      return top.toFixed(4)
    }).join(' ')
  }
  const adjusted = (st, p) => !!p.name && !same(st.saved[p.id], ZERO)
  const value = (v, was) => `${signed(v)}${v === was ? '' : ` <span class="dim">· was ${signed(was)}</span>`}`
  const place100 = (v) => (v + 100) / 200
  const fill = (v) => `--lo:${Math.min(0.5, place100(v))};--hi:${Math.max(0.5, place100(v))}`
  function sliders(st, p) {
    const d = st.draft[p.id]; const was = st.saved[p.id]
    return SLIDERS.map(([k, name, hint]) => `<div class="adj"><div class="adj-top"><label for="${st.uid}-${k}">${name}</label><span class="code" data-val="${k}">${value(d[k], was[k])}</span></div>
      <span class="wslider"><input type="range" id="${st.uid}-${k}" min="-100" max="100" value="${d[k]}" data-adj="${k}" aria-valuetext="${signed(d[k])}" aria-describedby="${st.uid}-${k}-hint" style="${fill(d[k])}"><i class="adj-zero" aria-hidden="true"></i></span>
      <p class="caption dim adj-hint" id="${st.uid}-${k}-hint">${hint}</p></div>`).join('')
  }
  const NOTE = (p) => `The check compares ${p.name} without the sliders. They don’t change its scores, Passes or Fails.`
  function said(st, p) {
    if (st.justSaved) return `Saved for every photo with ${p.name}.`
    return same(st.draft[p.id], st.saved[p.id]) ? (adjusted(st, p) ? 'Saved.' : 'No change yet.') : 'Not saved yet.'
  }
  function panel(st, p) {
    return `<section class="adjust" aria-labelledby="${st.uid}-adj"><div class="adjust-h"><h3 class="title-3" id="${st.uid}-adj">${st.opt === 'A' ? `Adjust ${p.name}` : 'Sliders'}</h3>${st.opt === 'A' ? btn('Close', 'close', { kind: 'quiet' }) : ''}</div>
      <p class="caption dim adjust-for">For all of its ${p.c.of} photos, and every photo that gets it later.</p>
      ${sliders(st, p)}
      <div class="adjust-acts">${btn('Hold to see without', 'bare', { pressed: false })}${btn('Reset to 0', 'zero')}${btn('Save sliders', 'save', { kind: 'primary' })}</div>
      <p class="caption-strong adjust-said" role="status" data-part="said">${said(st, p)}</p>
      <p class="caption dim adjust-note">${NOTE(p)}</p></section>`
  }

  // ---- The lists of photos ---------------------------------------------------------------------
  const worstFirst = (p) => [...p.photos].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state) || a.i - b.i)
  const pressed = (st, x) => `aria-pressed="${x.file === st.file}"`

  function presetRow(st) {
    const word = (p) => `${verdictOf(p).join(' ').trim()}${adjusted(st, p) ? ' · adjusted' : ''}`
    return `<div class="pick pick-presets" role="group" aria-label="Presets"><span class="pick-h caption">Presets</span>${st.check.map((p) => `<button class="btn btn-quiet label" type="button" data-preset-to="${p.id}" aria-pressed="${p.id === st.preset}"><span>${nameOf(p)}</span><span class="caption dim">${word(p)}</span></button>`).join('')}</div>`
  }
  /* The PhotoRow: small pictures, one row high at every width. */
  const strip = (st, p) => `<div class="strip" role="group" aria-label="Photos">${p.photos.map((x) => `<button class="frame" type="button" data-photo-to="${x.file}" ${pressed(st, x)}><span class="frame-photo">${x.m ? `<img alt="" data-small="${x.file}">` : ''}</span><span class="code-small">${x.file}</span>${x.state === 'passes' || x.state === 'rendering' ? `<span class="caption dim">${WORD[x.state]}</span>` : tag(WORD[x.state]).replace('wait ', 'lost ')}</button>`).join('')}</div>`
  /* Option B: every photo twice, Lightroom's above image-roll's. */
  const pairs = (p) => `<div class="pairs" role="group" aria-label="Photos">${p.photos.map((x) => `<button class="pair" type="button" data-big="${x.file}" aria-label="Open ${x.file}">${x.m ? `<img alt="" data-small-lr="${x.file}"><img alt="" data-small="${x.file}">` : ''}<span class="pair-name"><span class="code-small">${x.file}</span>${x.state === 'passes' || x.state === 'rendering' ? `<span class="caption dim">${WORD[x.state]}</span>` : tag(WORD[x.state])}</span></button>`).join('')}</div>`

  // ---- The facts -------------------------------------------------------------------------------
  function meter(name, v, limit, says) {
    const how = v > limit * 2 ? `more than twice the limit of ${limit}` : v > limit ? `over the limit of ${limit}` : `limit ${limit}`
    return `<div class="meter"><div class="meter-top"><span>${name}</span><span class="code">${n1(v)}</span></div>
      <div class="meter-track" aria-hidden="true"><span style="width:${Math.min(100, v * 10)}%"></span><i style="left:${limit * 10}%"></i></div>
      <p class="caption dim">${cap(seen(v))} · ${how}. ${says}</p></div>`
  }
  function facts(st, p, x) {
    const set = !adjusted(st, p) ? '' : `<section class="note"><h3 class="label">${p.name} is adjusted</h3>${list(SLIDERS.map(([k, name]) => `${name} ${signed(st.saved[p.id][k])}`))}<p class="then">The check compared it without the sliders.</p></section>`
    const why = !p.name ? '' : `<section class="note" data-part="reasons"><h3 class="label">${p.c.verdict === 'rendering' ? `${p.name} has no verdict yet` : `Why ${p.name} ${p.c.verdict}`}</h3>${list(reasons(p))}</section>`
    let score
    if (x.m) {
      const plain = st.check[0].photos.find((y) => y.file === x.file)
      const fine = plain.state === 'passes'
      const bad = x.state === 'fails' || x.state === 'badly'
      score = `<section><h3 class="fact-h caption">Score</h3>${meter('Typical', x.m.median, LIMIT.typical, 'Half of the photo differs by no more than this.')}${meter('Worst spots', x.m.p95, LIMIT.worst, '95% of the photo differs by no more than this.')}${p.name ? `<p class="caption dim">With no preset this photo has ${n1(plain.m.median)} and ${n1(plain.m.p95)}: it ${fine ? 'passes' : 'fails'}.${bad && fine ? ' The preset is the cause.' : ''}</p>` : ''}</section>
        <section><h3 class="fact-h caption">Where it differs</h3><dl class="fams">${x.m.families.map(([name, v, way]) => `<div><dt>${name}</dt><dd><span class="caption dim">${v >= 1 && way ? `image-roll is ${way}` : ''}</span><span class="code">${n1(v)}</span></dd></div>`).join('')}</dl><p class="caption dim">The typical score of each kind of colour, the furthest off first.</p></section>`
    } else if (x.state === 'lost') {
      score = `<section class="note"><h3 class="label">${x.file} can’t be compared</h3><p>The two pictures show the same thing and don’t line up.</p></section>`
    } else {
      score = `<section class="note"><h3 class="label">${x.file} is on its way</h3><p>image-roll is judging the photos.</p><p class="then">The scores and the pictures come by themselves.</p></section>`
    }
    const rule = `<section class="note" data-part="rule"><h3 class="label">When a preset passes</h3>${list([`At most 1 in ${ONE_IN} photos fail: ${p.c.may} of ${p.c.of}.`, 'No photo fails badly.', 'A photo that can’t be compared counts as failing.'])}
      <h3 class="label rule-next">When a photo passes</h3>${list([`Typical is ${LIMIT.typical} or less.`, `Worst spots is ${LIMIT.worst} or less.`, `It fails badly when Typical is over ${BADLY.typical}, or Worst spots over ${BADLY.worst}.`])}</section>`
    const leftOut = `<section class="note"><h3 class="label">What the scores leave out</h3>${list(['Off in both pictures, because a LUT can’t hold them: Clarity, Texture, Dehaze, Grain, vignetting, sharpening and noise reduction.', 'Copied only roughly, because they depend on the photo: Highlights, Shadows, Whites, Blacks, Auto and masks.', 'Not copied: a preset’s camera profile and its white balance in Kelvin.'])}<p class="then">A preset that uses the first group looks different in Lightroom, also when it passes here.</p></section>`
    const means = `<section class="note"><h3 class="label">What the scores mean</h3><p>A score says how far apart two colours look.</p><dl class="scale"><div><dt class="code">under 1</dt><dd>No difference to the eye</dd></div><div><dt class="code">1 to 2</dt><dd>Just visible, side by side</dd></div><div><dt class="code">2 to 5</dt><dd>Visible at a glance</dd></div><div><dt class="code">over 5</dt><dd>Another colour</dd></div></dl><p class="caption dim">The measure is CIEDE2000.</p></section>`
    return `<div class="facts">${set}${why}${score}${rule}${leftOut}${st.w < 1000 ? means : ''}</div>`
  }

  // ---- The photo -------------------------------------------------------------------------------
  const label = (st) => st.show === 'lightroom' ? 'Lightroom' : st.map ? 'Difference map, without the sliders' : !st.bare && !same(st.draft[st.preset], ZERO) ? 'image-roll, adjusted' : 'image-roll'
  function single(st, x) {
    if (!x.m) return `<div class="single"><div class="pane-photo"><div class="gone"><p>${x.state === 'lost' ? 'Not compared' : 'Rendering…'}</p></div></div></div>`
    const split = st.split && !st.map
    const img = (which) => `<img data-pic="${which}" alt="${x.alt}, ${which === 'ours' ? 'rendered by image-roll' : 'exported from Lightroom'}" draggable="false">`
    const map = `<div class="map"><img class="map-grey" data-pic="ours" alt="The difference map of ${x.file}"><span class="map-seen"></span><span class="map-off"></span></div>`
    return `<div class="single${split ? ' is-split' : ''}" data-show="${st.show}" style="--split:${st.at50}"><figure class="pane-photo"><div class="view is-ours">${st.map ? map : img('ours')}</div><div class="view is-lightroom">${img('lightroom')}</div>
      ${split ? '<span class="divider" aria-hidden="true"></span><span class="tag code-small at-left">Lightroom</span><span class="tag code-small at-right">image-roll</span>' : `<figcaption class="tag code-small" data-part="which">${label(st)}</figcaption>`}</figure></div>`
  }
  /* B's large photo: both pictures at once, zoomed to the same place. A phone has room for one. */
  const isDuo = (st) => st.opt === 'B' && st.open && st.big && st.side && st.w >= 640
  const duo = (st, x) => `<div class="duo">${[['lightroom', 'Lightroom'], ['ours', label(st)]].map(([k, name]) => `<div class="single" data-show="${k}"><figure class="pane-photo"><div class="view is-${k}"><img data-pic="${k}" alt="${x.alt}, ${k === 'ours' ? 'rendered by image-roll' : 'exported from Lightroom'}" draggable="false"></div><figcaption class="tag code-small"${k === 'ours' ? ' data-part="which"' : ''}>${name}</figcaption></figure></div>`).join('')}</div>`
  const slider = (st, x) => st.split && !st.map && x.m ? `<label class="wslider"><span class="sr-only">Where the split sits: Lightroom at the left, image-roll at the right</span><input type="range" min="0" max="100" value="${st.at50}" data-split style="--f:${st.at50 / 100}"></label>` : ''
  const legend = (x) => `<div class="map-legend caption"><p class="caption-strong">Difference map</p><ul><li><span class="chip"></span>2 or less, ${x.m.shares[0]}% of the photo</li><li><span class="chip is-seen"></span>2 to 5, ${x.m.shares[1]}%</li><li><span class="chip is-off"></span>Over 5, ${x.m.shares[2]}%</li></ul></div>`

  function viewer(st) {
    const p = st.check.find((q) => q.id === st.preset)
    const all = p.photos
    const x = all.find((y) => y.file === st.file)
    const i = all.indexOf(x)
    const phone = st.w < 640
    const [word, count] = verdictOf(p)
    const open = !p.name || (st.opt === 'A' && st.open) ? '' : st.opt === 'A' ? btn('Adjust preset', 'open', { key: 'A' }) : btn('Define preset', 'open', { key: 'A' })
    const title = `<div class="view-title is-two"><h2 class="title-1" tabindex="-1" data-title><span class="line">${nameOf(p)} ${word ? tag(word) : ''}<span class="caption dim" data-part="count">${count}${word ? '' : ' pass'}${adjusted(st, p) ? ' · adjusted' : ''}</span></span> <span class="line"><span class="shot-file">${x.file}</span> ${tag(WORD[x.state])}</span></h2>${phone ? '' : open}</div>`
    const tools = `<div class="tools" role="group" aria-label="View">${btn('Show Lightroom', 'flip', { pressed: st.show === 'lightroom', key: 'F', off: !x.m || (st.split && !st.map) })}${btn('Split', 'split', { kind: 'quiet', pressed: !!st.split, key: 'S', off: !x.m })}${btn('Difference map', 'map', { kind: 'quiet', pressed: !!st.map, key: 'D', off: !x.m })}
      <span class="zoom">${btn('Worst spot', 'spot', { kind: 'quiet', key: 'W', off: !x.m })}${btn('Zoom in', 'in', { kind: 'quiet', key: '+', off: !x.m || st.z >= 8 })}${btn('Zoom out', 'out', { kind: 'quiet', key: '−', off: !x.m || st.z <= 1 })}${btn('Fit', 'fit', { kind: 'quiet', key: '0', off: !x.m || st.z === 1 })}<span class="caption dim">${st.z}×</span></span></div>`
    const step = `<div class="shot-nav">${btn('Previous photo', 'prev', { off: i === 0 })}<span class="caption dim">${i + 1} of ${all.length}</span>${btn('Next photo', 'next', { off: i === all.length - 1 })}</div>`
    const nav = phone ? step + (st.opt === 'B' && st.open ? '' : open) : ''
    const picker = `<div class="picker">${presetRow(st)}${strip(st, p)}</div>`
    const stage = `${single(st, x)}${nav}${slider(st, x)}${st.map && x.m ? legend(x) : ''}`
    if (st.opt === 'B' && st.open) {
      const body = st.big ? `<div class="define-main"><div class="define-bar">${btn('Show all photos', 'all')}<span><span class="code">${x.file}</span> ${tag(WORD[x.state])}</span>${phone ? '' : step}</div>${isDuo(st) && x.m ? duo(st, x) : single(st, x)}${nav}<div class="tools" role="group" aria-label="View">${phone ? '' : btn('Side by side', 'side', { pressed: st.side, key: 'S', off: !x.m })}${btn('Show Lightroom', 'flip', { pressed: st.show === 'lightroom', key: 'F', off: isDuo(st) || !x.m })}
        <span class="zoom">${btn('Zoom in', 'in', { kind: 'quiet', key: '+', off: !x.m || st.z >= 8 })}${btn('Zoom out', 'out', { kind: 'quiet', key: '−', off: !x.m || st.z <= 1 })}${btn('Fit', 'fit', { kind: 'quiet', key: '0', off: !x.m || st.z === 1 })}<span class="caption dim">${st.z}×</span></span></div></div>`
        : `<div class="define-main"><p class="caption dim">Lightroom above, image-roll with the sliders below. Press a photo to see it large.</p>${pairs(p)}</div>`
      return `<div class="viewer define${st.big ? ' is-big' : ''}">${body}${panel(st, p)}</div>`
    }
    const side = st.opt === 'A' && st.open && p.name ? panel(st, p) : ''
    if (phone) return `<div class="viewer">${title}${stage}${side}${tools}${picker}${side ? '' : facts(st, p, x)}</div>`
    if (st.w >= 1200) return `<div class="viewer">${picker}${title}<div class="wide"><div class="wide-main">${stage}${tools}</div>${side || facts(st, p, x)}</div></div>`
    return `<div class="viewer">${picker}${title}${stage}${side}${tools}${side ? '' : facts(st, p, x)}</div>`
  }
  function defineHead(st) {
    const p = st.check.find((q) => q.id === st.preset)
    const [word, count] = verdictOf(p)
    return `<header class="head"><div class="head-title"><p class="crumb caption">Presets</p><h1 class="title-1 line" tabindex="-1" data-title>Define ${p.name} ${tag(word)}<span class="caption dim">${count}${adjusted(st, p) ? ' · adjusted' : ''}</span></h1></div>${btn('Back to presets', 'close', { kind: 'quiet', key: 'Esc' })}</header>`
  }
  const toast = (st) => st.toast ? `<div class="toast" role="status"><span>${st.toast}</span>${st.undo ? btn('Undo', 'undo', { key: 'Z' }) : ''}</div>` : ''
  const HINTS = [[['L', 'H'], 'Photo'], [['J', 'K'], 'Preset'], [['F'], 'Switch, or hold to look'], [['S'], 'Split'], [['D'], 'Difference map'], [['A'], 'Adjust'], [['W'], 'Worst spot'], [['+', '−', '0'], 'Zoom'], [['Esc'], 'Back'], [['/'], 'Search'], [['⌘K'], 'Commands']]
  const DEFINE_HINTS = [[['S'], 'Side by side'], [['F'], 'Switch, or hold to look'], [['L', 'H'], 'Photo'], [['+', '−', '0'], 'Zoom'], [['Esc'], 'Back'], [['/'], 'Search'], [['⌘K'], 'Commands']]
  const keysBar = (st) => st.w < 640 ? '' : `<footer class="keys">${(st.opt === 'B' && st.open ? (st.big ? DEFINE_HINTS : DEFINE_HINTS.slice(4)) : HINTS).map(([ks, w]) => `<span class="key caption">${ks.map((k) => `<kbd>${k}</kbd>`).join('')}${w}</span>`).join('')}</footer>`

  // ---- Behaviour -------------------------------------------------------------------------------
  const smalls = new Map()
  const small = (job) => { const k = JSON.stringify(job); if (!smalls.has(k)) smalls.set(k, PX.small(job)); return smalls.get(k) }

  let count = 0
  function mount(host, cfg) {
    const st = { uid: `d${++count}`, opt: 'A', w: 1280, preset: 'warm', show: 'ours', split: false, at50: 50, map: false, z: 1, x: 0.5, y: 0.5, open: false, big: false, side: true, bare: false, running: false, ...cfg }
    st.check = check(st.running)
    st.saved = Object.fromEntries(DEFS.map((d) => [d.id, d.saved || ZERO]))
    st.draft = { ...st.saved, ...cfg.draft && { [st.preset]: cfg.draft } }
    const tone = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    tone.setAttribute('class', 'sr-only'); tone.setAttribute('aria-hidden', 'true')
    tone.innerHTML = `<filter id="${st.uid}-tone" color-interpolation-filters="sRGB" x="0" y="0" width="100%" height="100%"><feComponentTransfer><feFuncR type="table"/><feFuncG type="table"/><feFuncB type="table"/></feComponentTransfer></filter>`
    host.append(tone)
    const preset = () => st.check.find((p) => p.id === st.preset)
    const current = () => preset().photos.find((x) => x.file === st.file)
    // The page opens at a photo that fails, badly before the rest.
    st.file ||= worstFirst(preset())[0].file
    const dev = document.createElement('div')
    dev.className = `pc-device opt-${st.opt}${st.w < 640 ? ' is-phone' : st.w < 1000 ? ' is-mid' : ''}`
    dev.style.width = `${st.w}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    if (!cfg.global) { dev.tabIndex = 0; dev.setAttribute('role', 'region'); dev.setAttribute('aria-label', `Option ${st.opt}, ${st.w < 640 ? 'phone' : 'desktop'}, live`) }
    const $ = (q) => dev.querySelector(q)

    function draw(focus) {
      const top = $('.scroll')?.scrollTop || 0
      const had = dev.contains(document.activeElement)
      const left = $('.strip')?.scrollLeft || 0
      dev.innerHTML = shell(st, `<div class="scroll" tabindex="-1">${st.opt === 'B' && st.open ? defineHead(st) : head(st)}${viewer(st)}</div>${toast(st)}${keysBar(st)}`)
      $('.scroll').scrollTop = top
      paint()
      refresh()
      const row = $('.strip')
      if (row) {
        const f = row.querySelector('[aria-pressed="true"]')
        row.scrollLeft = left
        if (f.offsetLeft < left || f.offsetLeft + f.offsetWidth > left + row.clientWidth) row.scrollLeft = f.offsetLeft - (row.clientWidth - f.offsetWidth) / 2
      }
      if (focus) $(focus)?.focus({ preventScroll: true })
      // A button that turned off can't hold focus, and the keys need it inside the device.
      if (had && !dev.contains(document.activeElement)) $('[data-title]').focus({ preventScroll: true })
    }
    const dirty = () => !same(st.draft[st.preset], st.saved[st.preset])
    /* What a moving slider changes, with nothing drawn again, so the thumb keeps its focus. */
    function refresh() {
      const p = preset(); const d = st.draft[p.id]
      for (const f of tone.querySelectorAll('feComponentTransfer > *')) f.setAttribute('tableValues', table(st.bare ? ZERO : d))
      for (const img of dev.querySelectorAll('[data-pic="ours"]:not(.map-grey), [data-small]')) img.style.filter = `url(#${st.uid}-tone)`
      const words = $('[data-part="which"]')
      if (words) words.textContent = label(st)
      if (!$('.adjust')) return
      for (const [k] of SLIDERS) {
        const input = $(`[data-adj="${k}"]`); const was = st.saved[p.id][k]
        input.value = d[k]
        input.style.cssText = fill(d[k])
        input.setAttribute('aria-valuetext', d[k] === was ? signed(d[k]) : `${signed(d[k])}, was ${signed(was)}`)
        $(`[data-val="${k}"]`).innerHTML = value(d[k], was)
      }
      $('[data-act="save"]').disabled = !dirty()
      $('[data-act="zero"]').disabled = $('[data-act="bare"]').disabled = same(d, ZERO)
      $('[data-act="bare"]').setAttribute('aria-pressed', String(st.bare))
      const s = $('[data-part="said"]')
      if (s.textContent !== said(st, p)) s.textContent = said(st, p)
    }
    /* Leaving with sliders that are not saved puts them back, and Undo returns to them. */
    function leave() {
      st.toast = null; st.undo = null
      if (st.open && dirty()) {
        st.undo = { preset: st.preset, file: st.file, draft: st.draft[st.preset] }
        st.toast = `Left ${preset().name}’s sliders unsaved.`
        st.draft[st.preset] = st.saved[st.preset]
      }
      st.open = st.big = st.justSaved = st.bare = false
    }
    const toTitle = () => { if (st.w < 640 && st.opt === 'A') $('.scroll').scrollTop = $('.view-title').offsetTop - 12; else if (st.opt === 'B') $('.scroll').scrollTop = 0 }
    function paint() {
      const x = current()
      place()
      if (x.m) {
        PX.large(x.job).then((big) => {
          if (current().file !== x.file || current().job !== x.job) return
          for (const img of dev.querySelectorAll('[data-pic]')) img.src = big[img.dataset.pic]
          for (const [q, k] of [['.map-seen', 'seen'], ['.map-off', 'off']]) {
            const el = $(q)
            if (el) el.style.webkitMaskImage = el.style.maskImage = `url(${big[k]})`
          }
        })
      }
      const p = preset()
      for (const img of dev.querySelectorAll('[data-small]')) small(p.photos.find((y) => y.file === img.dataset.small).job).then((r) => { img.src = r.ours })
      for (const img of dev.querySelectorAll('[data-small-lr]')) small(p.photos.find((y) => y.file === img.dataset.smallLr).job).then((r) => { img.src = r.lightroom })
    }
    function place() {
      const m = 0.5 / st.z
      st.x = Math.min(1 - m, Math.max(m, st.x)); st.y = Math.min(1 - m, Math.max(m, st.y))
      for (const v of dev.querySelectorAll('.pane-photo')) { v.style.setProperty('--z', st.z); v.style.setProperty('--x', `${(0.5 - st.x) * 100}%`); v.style.setProperty('--y', `${(0.5 - st.y) * 100}%`) }
    }
    function show(which) {
      st.show = which
      if (!$('.single[data-show]')) return
      $('.single').dataset.show = which
      const words = $('[data-part="which"]')
      if (words) words.textContent = label(st)
      $('[data-act="flip"]').setAttribute('aria-pressed', String(which === 'lightroom'))
    }
    /* F, its button and a press on the photo: a short press switches, a long one looks. */
    let held = null
    const down = () => { if (!held && current().m && (!st.split || st.map) && !isDuo(st)) { held = { at: performance.now(), was: st.show }; show(st.show === 'ours' ? 'lightroom' : 'ours') } }
    const up = (always) => { if (!held) return; const h = held; held = null; if (always || performance.now() - h.at > 300) show(h.was) }
    function to(id, file, focus) { if (id !== st.preset) { const kept = st.opt === 'A' && st.open && st.check.find((q) => q.id === id).name; leave(); st.open = !!kept } st.preset = id; st.file = file; st.show = 'ours'; st.z = 1; st.x = st.y = 0.5; draw(focus) }
    function step(photoBy, presetBy, focus) {
      if (presetBy) { const q = st.check[st.check.findIndex((p) => p.id === st.preset) + presetBy]; if (q) to(q.id, st.file, focus); return }
      const all = preset().photos
      const x = all[all.findIndex((y) => y.file === st.file) + photoBy]
      if (x) to(st.preset, x.file, focus)
    }
    const zoom = (z, act) => { st.z = Math.min(8, Math.max(1, z)); draw(`[data-act="${act}"]`) }
    const acts = {
      check: () => { $('.said').textContent = 'No new results.' },
      open: () => { st.open = true; st.toast = null; st.show = 'ours'; draw(); toTitle(); (st.opt === 'A' ? $('[data-adj="s"]') : $('[data-title]')).focus({ preventScroll: true }) },
      close: () => { leave(); draw('[data-act="open"]'); if (st.opt === 'B') toTitle() },
      undo: () => { const u = st.undo; if (!u) return; st.preset = u.preset; st.file = u.file; st.draft[u.preset] = u.draft; st.open = true; st.toast = st.undo = null; draw('[data-adj="s"]') },
      save: () => { st.saved = { ...st.saved, [st.preset]: st.draft[st.preset] }; st.justSaved = true; st.toast = null; draw('[data-title]') },
      zero: () => { st.draft[st.preset] = ZERO; st.justSaved = false; refresh(); $('[data-adj="s"]').focus({ preventScroll: true }) },
      all: () => { const f = st.file; st.big = false; st.show = 'ours'; draw(`[data-big="${f}"]`); $(`[data-big="${f}"]`).scrollIntoView({ block: 'nearest' }) },
      split: () => { st.split = !st.split; st.map = false; st.show = 'ours'; draw('[data-act="split"]') },
      side: () => { st.side = !st.side; st.show = 'ours'; draw('[data-act="side"]') },
      map: () => { st.map = !st.map; st.split = false; st.show = 'ours'; draw('[data-act="map"]') },
      spot: () => { [st.x, st.y] = current().m.spot; st.z = 4; draw('[data-act="spot"]') },
      in: () => zoom(st.z * 2, 'in'), out: () => zoom(st.z / 2, 'out'), fit: () => zoom(1, 'fit'),
      prev: () => step(-1, 0, '[data-act="prev"]'), next: () => step(1, 0, '[data-act="next"]'),
    }
    dev.addEventListener('click', (e) => {
      const b = e.target.closest('button')
      if (!b || b.disabled) return
      if (b.dataset.presetTo) return to(b.dataset.presetTo, st.file, `[data-preset-to="${b.dataset.presetTo}"]`)
      if (b.dataset.photoTo) return to(st.preset, b.dataset.photoTo, `[data-photo-to="${b.dataset.photoTo}"]`)
      if (b.dataset.big) { st.file = b.dataset.big; st.big = true; draw('[data-act="all"]'); toTitle(); return }
      if (b.dataset.act === 'bare') return
      if (b.dataset.act === 'flip') { if (e.detail === 0) show(st.show === 'ours' ? 'lightroom' : 'ours'); return }
      acts[b.dataset.act]?.()
    })
    dev.addEventListener('input', (e) => {
      if (e.target.matches('[data-adj]')) { st.draft[st.preset] = { ...st.draft[st.preset], [e.target.dataset.adj]: Number(e.target.value) }; st.justSaved = false; refresh(); return }
      if (!e.target.matches('[data-split]')) return
      st.at50 = Number(e.target.value)
      e.target.style.setProperty('--f', st.at50 / 100)
      $('.single').style.setProperty('--split', st.at50)
    })
    dev.addEventListener('pointerdown', (e) => { if (!e.button && (e.target.closest('[data-act="flip"]:not(:disabled)') || e.target.closest('figure.pane-photo'))) down() })
    addEventListener('pointerup', () => up()); addEventListener('pointercancel', () => up(true)); addEventListener('blur', () => up(true))
    /* "Hold to see without": while the button is held, by a pointer or the space bar. */
    const bare = (on) => { if (st.bare !== on) { st.bare = on; refresh() } }
    dev.addEventListener('pointerdown', (e) => { if (!e.button && e.target.closest('[data-act="bare"]:not(:disabled)')) bare(true) })
    addEventListener('pointerup', () => bare(false)); addEventListener('pointercancel', () => bare(false)); addEventListener('blur', () => bare(false))
    dev.addEventListener('keydown', (e) => { if (e.key === ' ' && e.target.matches('[data-act="bare"]')) { e.preventDefault(); bare(true) } })
    dev.addEventListener('keyup', (e) => { if (e.key === ' ') bare(false) })
    dev.addEventListener('contextmenu', (e) => { if (e.target.closest('.pane-photo')) e.preventDefault() })
    const keys = cfg.global ? document : dev
    keys.addEventListener('keydown', (e) => {
      if (!dev.isConnected || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey && e.key !== '+') return
      const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
      if (e.target.matches?.('input') && k.startsWith('Arrow')) return
      if (st.opt === 'B' && st.open && !st.big && !['Escape', 'z'].includes(k)) return
      const act = (name) => () => { const b = $(`[data-act="${name}"]`); if (b && !b.disabled) acts[name]() }
      const go = (a, b) => () => step(a, b, '[data-title]')
      const run = { a: act('open'), z: act('undo'), Escape: act('close'), l: go(1, 0), ArrowRight: go(1, 0), h: go(-1, 0), ArrowLeft: go(-1, 0), ...(st.opt === 'B' && st.open ? {} : { j: go(0, 1), ArrowDown: go(0, 1), k: go(0, -1), ArrowUp: go(0, -1) }), d: act('map'), s: act(st.opt === 'B' && st.open ? 'side' : 'split'), w: act('spot'), '+': act('in'), '=': act('in'), '-': act('out'), 0: act('fit'), f: () => { if (!e.repeat) down() } }[k]
      if (run) { e.preventDefault(); run() }
    })
    keys.addEventListener('keyup', (e) => { if (e.key.toLowerCase() === 'f') up() })

    host.append(dev)
    draw()
    if (cfg.open && st.w < 640) toTitle()
    for (const a of cfg.then || []) acts[a]()
    if (cfg.scrollTo) $('.scroll').scrollTop = $(cfg.scrollTo).offsetTop - 12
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
    for (const el of document.querySelectorAll('[data-screen]')) mount(el, JSON.parse(el.dataset.screen))
    fit()
    addEventListener('resize', fit)
    document.documentElement.dataset.ready = 'yes'
  }
  return { mount, mountAll }
})()
