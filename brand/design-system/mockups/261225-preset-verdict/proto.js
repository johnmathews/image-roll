/* The Presets page with the new verdict rule, drawn live for the 261225-preset-verdict mockup.
   The page is the built one (frontend/src/views/PresetsView.vue). What an option changes is how
   the 15 photos are listed and where the reasons stand:
     T  the built page with 15 photos, for comparison
     A  the photos in groups by result, what fails first
     B  a row of small pictures, in the order they were taken
     C  a list with every photo's two scores, the furthest off first
   PV.mount(host, cfg) draws one device. The scores are in scores.js, made by PV.measureAll(). */
window.PV = (() => {
  // PROPOSED limits: John has not confirmed them. "Badly" is more than twice a limit.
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
    { id: 'mono', name: 'Soft mono', off: { lamp: FAR } },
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

  // ---- The lists of photos ---------------------------------------------------------------------
  /* The order L and H follow is the order on the page. */
  function ordered(st, p) {
    if (st.opt === 'A' || st.opt === 'C') {
      const far = (x) => (x.m ? Math.max(x.m.median / LIMIT.typical, x.m.p95 / LIMIT.worst) : 0)
      return [...p.photos].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state) || (st.opt === 'C' ? far(b) - far(a) : 0) || a.i - b.i)
    }
    return p.photos
  }
  const pressed = (st, x) => `aria-pressed="${x.file === st.file}"`

  function presetRow(st) {
    const word = (p) => st.opt === 'T' ? (p.name ? verdictOf(p)[0] : verdictOf(p)[1]) : verdictOf(p).join(' ').trim()
    return `<div class="pick pick-presets" role="group" aria-label="Presets"><span class="pick-h caption">Presets</span>${st.check.map((p) => `<button class="btn btn-quiet label" type="button" data-preset-to="${p.id}" aria-pressed="${p.id === st.preset}"><span>${nameOf(p)}</span><span class="caption dim">${word(p)}</span></button>`).join('')}</div>`
  }
  /* T, as built: a word on every button. */
  const wall = (st, p) => `<div class="pick" role="group" aria-label="Photos"><span class="pick-h caption">Photos</span>${ordered(st, p).map((x) => `<button class="btn btn-quiet code" type="button" data-photo-to="${x.file}" ${pressed(st, x)}>${x.file}<span class="caption dim">${x.state === 'badly' ? 'Fails' : x.state === 'lost' ? 'Not judged' : WORD[x.state]}</span></button>`).join('')}</div>`
  /* A: the word once, over its photos. */
  function groups(st, p) {
    const all = ordered(st, p)
    const one = (x) => `<button class="btn btn-quiet code" type="button" data-photo-to="${x.file}" ${pressed(st, x)}>${x.file}</button>`
    return `<div class="groups"><span class="pick-h caption">Photos</span><div class="groups-in">${ORDER.filter((s) => all.some((x) => x.state === s)).map((s) => {
      const xs = all.filter((x) => x.state === s)
      return `<div class="group" role="group" aria-label="${WORD[s]}, ${photosN(xs.length)}"><span class="group-first"><span class="group-h ${s === 'passes' || s === 'rendering' ? 'caption dim' : 'caption-strong'}" aria-hidden="true">${WORD[s]} ${xs.length}</span>${one(xs[0])}</span>${xs.slice(1).map(one).join('')}</div>`
    }).join('')}</div></div>`
  }
  /* B: small pictures, one row high at every width. */
  const strip = (st, p) => `<div class="strip" role="group" aria-label="Photos">${p.photos.map((x) => `<button class="frame" type="button" data-photo-to="${x.file}" ${pressed(st, x)}><span class="frame-photo">${x.m ? `<img alt="" data-small="${x.file}">` : ''}</span><span class="code-small">${x.file}</span>${x.state === 'passes' || x.state === 'rendering' ? `<span class="caption dim">${WORD[x.state]}</span>` : tag(WORD[x.state]).replace('wait ', 'lost ')}</button>`).join('')}</div>`
  /* C: every photo's scores, in the facts. On a phone the photos that pass are closed at first. */
  function scores(st, p) {
    const all = ordered(st, p)
    const phone = st.w < 640
    const shown = phone && !st.open ? all.filter((x) => x.state !== 'passes' || x.file === st.file) : all
    const fig = (v, over) => `<span class="code${v === null || v <= over ? ' dim' : ''}">${v === null ? '–' : n1(v)}</span>`
    return `<section class="scores"><h3 class="fact-h caption">Photos</h3><div class="score-row score-head caption dim" aria-hidden="true"><span>Photo</span><span>Typical</span><span>Worst</span><span></span></div>
      <div class="score-rows" role="group" aria-label="Photos">${shown.map((x) => `<button class="btn score-row" type="button" data-photo-to="${x.file}" ${pressed(st, x)}><span class="code">${x.file}</span>${fig(x.m ? x.m.median : null, LIMIT.typical)}${fig(x.m ? x.m.p95 : null, LIMIT.worst)}<span class="${x.state === 'passes' || x.state === 'rendering' ? 'caption dim' : 'caption-strong'}">${WORD[x.state]}</span></button>`).join('')}</div>
      ${phone && p.c.passes ? btn(st.open ? 'Show only what fails' : `Show the ${p.c.passes} that pass`, 'open') : ''}</section>`
  }

  // ---- The facts -------------------------------------------------------------------------------
  function meter(name, v, limit, says) {
    const how = v > limit * 2 ? `more than twice the limit of ${limit}` : v > limit ? `over the limit of ${limit}` : `limit ${limit}`
    return `<div class="meter"><div class="meter-top"><span>${name}</span><span class="code">${n1(v)}</span></div>
      <div class="meter-track" aria-hidden="true"><span style="width:${Math.min(100, v * 10)}%"></span><i style="left:${limit * 10}%"></i></div>
      <p class="caption dim">${cap(seen(v))} · ${how}. ${says}</p></div>`
  }
  function facts(st, p, x) {
    const why = st.opt === 'T' || !p.name ? '' : `<section class="note" data-part="reasons"><h3 class="label">${p.c.verdict === 'rendering' ? `${p.name} has no verdict yet` : `Why ${p.name} ${p.c.verdict}`}</h3>${list(reasons(p))}</section>`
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
    const rule = st.opt === 'T' ? '' : `<section class="note" data-part="rule"><h3 class="label">When a preset passes</h3>${list([`At most 1 in ${ONE_IN} photos fail: ${p.c.may} of ${p.c.of}.`, 'No photo fails badly.', 'A photo that can’t be compared counts as failing.'])}
      <h3 class="label rule-next">When a photo passes</h3>${list([`Typical is ${LIMIT.typical} or less.`, `Worst spots is ${LIMIT.worst} or less.`, `It fails badly when Typical is over ${BADLY.typical}, or Worst spots over ${BADLY.worst}.`])}</section>`
    const leftOut = `<section class="note"><h3 class="label">What the scores leave out</h3>${list(['Off in both pictures, because a LUT can’t hold them: Clarity, Texture, Dehaze, Grain, vignetting, sharpening and noise reduction.', 'Copied only roughly, because they depend on the photo: Highlights, Shadows, Whites, Blacks, Auto and masks.', 'Not copied: a preset’s camera profile and its white balance in Kelvin.'])}<p class="then">A preset that uses the first group looks different in Lightroom, also when it passes here.</p></section>`
    const means = `<section class="note"><h3 class="label">What the scores mean</h3><p>A score says how far apart two colours look.</p><dl class="scale"><div><dt class="code">under 1</dt><dd>No difference to the eye</dd></div><div><dt class="code">1 to 2</dt><dd>Just visible, side by side</dd></div><div><dt class="code">2 to 5</dt><dd>Visible at a glance</dd></div><div><dt class="code">over 5</dt><dd>Another colour</dd></div></dl><p class="caption dim">The measure is CIEDE2000.</p></section>`
    return `<div class="facts">${why}${st.opt === 'C' ? scores(st, p) : ''}${score}${rule}${leftOut}${st.w < 1000 ? means : ''}</div>`
  }

  // ---- The photo -------------------------------------------------------------------------------
  function single(st, x) {
    if (!x.m) return `<div class="single"><div class="pane-photo"><div class="gone"><p>${x.state === 'lost' ? 'Not compared' : 'Rendering…'}</p></div></div></div>`
    const split = st.split && !st.map
    const img = (which) => `<img data-pic="${which}" alt="${x.alt}, ${which === 'ours' ? 'rendered by image-roll' : 'exported from Lightroom'}" draggable="false">`
    const map = `<div class="map"><img class="map-grey" data-pic="ours" alt="The difference map of ${x.file}"><span class="map-seen"></span><span class="map-off"></span></div>`
    return `<div class="single${split ? ' is-split' : ''}" data-show="${st.show}" style="--split:${st.at50}"><figure class="pane-photo"><div class="view is-ours">${st.map ? map : img('ours')}</div><div class="view is-lightroom">${img('lightroom')}</div>
      ${split ? '<span class="divider" aria-hidden="true"></span><span class="tag code-small at-left">Lightroom</span><span class="tag code-small at-right">image-roll</span>' : `<figcaption class="tag code-small" data-part="which">${st.map ? 'Difference map' : 'image-roll'}</figcaption>`}</figure></div>`
  }
  const slider = (st, x) => st.split && !st.map && x.m ? `<label class="wslider"><span class="sr-only">Where the split sits: Lightroom at the left, image-roll at the right</span><input type="range" min="0" max="100" value="${st.at50}" data-split style="--f:${st.at50 / 100}"></label>` : ''
  const legend = (x) => `<div class="map-legend caption"><p class="caption-strong">Difference map</p><ul><li><span class="chip"></span>2 or less, ${x.m.shares[0]}% of the photo</li><li><span class="chip is-seen"></span>2 to 5, ${x.m.shares[1]}%</li><li><span class="chip is-off"></span>Over 5, ${x.m.shares[2]}%</li></ul></div>`

  function viewer(st) {
    const p = st.check.find((q) => q.id === st.preset)
    const all = ordered(st, p)
    const x = all.find((y) => y.file === st.file)
    const i = all.indexOf(x)
    const phone = st.w < 640
    const [word, count] = verdictOf(p)
    const title = st.opt === 'T'
      ? `<div class="view-title"><h2 class="title-1" tabindex="-1" data-title>${nameOf(p)} <span class="shot-file">${x.file}</span></h2>${tag(x.state === 'badly' ? 'Fails' : x.state === 'lost' ? 'Not judged' : WORD[x.state])}</div>`
      : `<div class="view-title is-two"><h2 class="title-1" tabindex="-1" data-title><span class="line">${nameOf(p)} ${word ? tag(word) : ''}<span class="caption dim" data-part="count">${count}${word ? '' : ' pass'}</span></span> <span class="line"><span class="shot-file">${x.file}</span> ${tag(WORD[x.state])}</span></h2></div>`
    const tools = `<div class="tools" role="group" aria-label="View">${btn('Show Lightroom', 'flip', { pressed: st.show === 'lightroom', key: 'F', off: !x.m || (st.split && !st.map) })}${btn('Split', 'split', { kind: 'quiet', pressed: !!st.split, key: 'S', off: !x.m })}${btn('Difference map', 'map', { kind: 'quiet', pressed: !!st.map, key: 'D', off: !x.m })}
      <span class="zoom">${btn('Worst spot', 'spot', { kind: 'quiet', key: 'W', off: !x.m })}${btn('Zoom in', 'in', { kind: 'quiet', key: '+', off: !x.m || st.z >= 8 })}${btn('Zoom out', 'out', { kind: 'quiet', key: '−', off: !x.m || st.z <= 1 })}${btn('Fit', 'fit', { kind: 'quiet', key: '0', off: !x.m || st.z === 1 })}<span class="caption dim">${st.z}×</span></span></div>`
    const nav = phone ? `<div class="shot-nav">${btn('Previous photo', 'prev', { off: i === 0 })}<span class="caption dim">${i + 1} of ${all.length}</span>${btn('Next photo', 'next', { off: i === all.length - 1 })}</div>` : ''
    const picker = `<div class="picker">${presetRow(st)}${{ T: wall, A: groups, B: strip, C: () => '' }[st.opt](st, p)}</div>`
    const stage = `${single(st, x)}${nav}${slider(st, x)}${st.map && x.m ? legend(x) : ''}`
    if (phone) return `<div class="viewer">${title}${stage}${tools}${picker}${facts(st, p, x)}</div>`
    if (st.w >= 1200) return `<div class="viewer">${picker}${title}<div class="wide"><div class="wide-main">${stage}${tools}</div>${facts(st, p, x)}</div></div>`
    return `<div class="viewer">${picker}${title}${stage}${tools}${facts(st, p, x)}</div>`
  }
  const HINTS = [[['L', 'H'], 'Photo'], [['J', 'K'], 'Preset'], [['F'], 'Switch, or hold to look'], [['S'], 'Split'], [['D'], 'Difference map'], [['W'], 'Worst spot'], [['+', '−', '0'], 'Zoom'], [['Esc'], 'Back'], [['/'], 'Search'], [['⌘K'], 'Commands']]
  const keysBar = (st) => st.w < 640 ? '' : `<footer class="keys">${HINTS.map(([ks, w]) => `<span class="key caption">${ks.map((k) => `<kbd>${k}</kbd>`).join('')}${w}</span>`).join('')}</footer>`

  // ---- Behaviour -------------------------------------------------------------------------------
  const smalls = new Map()
  const small = (job) => { const k = JSON.stringify(job); if (!smalls.has(k)) smalls.set(k, PX.small(job)); return smalls.get(k) }

  function mount(host, cfg) {
    const st = { opt: 'A', w: 1280, preset: 'warm', show: 'ours', split: false, at50: 50, map: false, z: 1, x: 0.5, y: 0.5, open: false, running: false, ...cfg }
    st.check = check(st.running)
    const preset = () => st.check.find((p) => p.id === st.preset)
    const current = () => preset().photos.find((x) => x.file === st.file)
    // The page opens at a photo that fails, badly before the rest.
    st.file ||= ordered(st.opt === 'C' ? st : { opt: 'A' }, preset())[0].file
    const dev = document.createElement('div')
    dev.className = `pc-device opt-${st.opt}${st.w < 640 ? ' is-phone' : st.w < 1000 ? ' is-mid' : ''}`
    dev.style.width = `${st.w}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    if (!cfg.global) { dev.tabIndex = 0; dev.setAttribute('role', 'region'); dev.setAttribute('aria-label', `${st.opt === 'T' ? 'The built page' : `Option ${st.opt}`}, ${st.w < 640 ? 'phone' : 'desktop'}, live`) }
    const $ = (q) => dev.querySelector(q)

    function draw(focus) {
      const top = $('.scroll')?.scrollTop || 0
      const had = dev.contains(document.activeElement)
      const left = $('.strip')?.scrollLeft || 0
      dev.innerHTML = shell(st, `<div class="scroll" tabindex="-1">${head(st)}${viewer(st)}</div>${keysBar(st)}`)
      $('.scroll').scrollTop = top
      paint()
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
    }
    function place() {
      const m = 0.5 / st.z
      st.x = Math.min(1 - m, Math.max(m, st.x)); st.y = Math.min(1 - m, Math.max(m, st.y))
      const v = $('.pane-photo')
      v.style.setProperty('--z', st.z); v.style.setProperty('--x', `${(0.5 - st.x) * 100}%`); v.style.setProperty('--y', `${(0.5 - st.y) * 100}%`)
    }
    function show(which) {
      st.show = which
      if (!$('.single[data-show]')) return
      $('.single').dataset.show = which
      const words = $('[data-part="which"]')
      if (words) words.textContent = which === 'lightroom' ? 'Lightroom' : st.map ? 'Difference map' : 'image-roll'
      $('[data-act="flip"]').setAttribute('aria-pressed', String(which === 'lightroom'))
    }
    /* F, its button and a press on the photo: a short press switches, a long one looks. */
    let held = null
    const down = () => { if (!held && current().m && (!st.split || st.map)) { held = { at: performance.now(), was: st.show }; show(st.show === 'ours' ? 'lightroom' : 'ours') } }
    const up = (always) => { if (!held) return; const h = held; held = null; if (always || performance.now() - h.at > 300) show(h.was) }
    function to(id, file, focus) { st.preset = id; st.file = file; st.show = 'ours'; st.z = 1; st.x = st.y = 0.5; draw(focus) }
    function step(photoBy, presetBy, focus) {
      if (presetBy) { const q = st.check[st.check.findIndex((p) => p.id === st.preset) + presetBy]; if (q) to(q.id, st.file, focus); return }
      const all = ordered(st, preset())
      const x = all[all.findIndex((y) => y.file === st.file) + photoBy]
      if (x) to(st.preset, x.file, focus)
    }
    const zoom = (z, act) => { st.z = Math.min(8, Math.max(1, z)); draw(`[data-act="${act}"]`) }
    const acts = {
      check: () => { $('.said').textContent = 'No new results.' },
      open: () => { st.open = !st.open; draw('[data-act="open"]') },
      split: () => { st.split = !st.split; st.map = false; st.show = 'ours'; draw('[data-act="split"]') },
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
      if (b.dataset.act === 'flip') { if (e.detail === 0) show(st.show === 'ours' ? 'lightroom' : 'ours'); return }
      acts[b.dataset.act]?.()
    })
    dev.addEventListener('input', (e) => {
      if (!e.target.matches('[data-split]')) return
      st.at50 = Number(e.target.value)
      e.target.style.setProperty('--f', st.at50 / 100)
      $('.single').style.setProperty('--split', st.at50)
    })
    dev.addEventListener('pointerdown', (e) => { if (!e.button && (e.target.closest('[data-act="flip"]:not(:disabled)') || e.target.closest('figure.pane-photo'))) down() })
    addEventListener('pointerup', () => up()); addEventListener('pointercancel', () => up(true)); addEventListener('blur', () => up(true))
    dev.addEventListener('contextmenu', (e) => { if (e.target.closest('.pane-photo')) e.preventDefault() })
    const keys = cfg.global ? document : dev
    keys.addEventListener('keydown', (e) => {
      if (!dev.isConnected || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey && e.key !== '+') return
      const k = e.key.length === 1 ? e.key.toLowerCase() : e.key
      if (e.target.matches?.('input') && k.startsWith('Arrow')) return
      const act = (name) => () => { const b = $(`[data-act="${name}"]`); if (b && !b.disabled) acts[name]() }
      const go = (a, b) => () => step(a, b, '[data-title]')
      const run = { l: go(1, 0), ArrowRight: go(1, 0), h: go(-1, 0), ArrowLeft: go(-1, 0), j: go(0, 1), ArrowDown: go(0, 1), k: go(0, -1), ArrowUp: go(0, -1), d: act('map'), s: act('split'), w: act('spot'), '+': act('in'), '=': act('in'), '-': act('out'), 0: act('fit'), f: () => { if (!e.repeat) down() } }[k]
      if (run) { e.preventDefault(); run() }
    })
    keys.addEventListener('keyup', (e) => { if (e.key.toLowerCase() === 'f') up() })

    host.append(dev)
    draw()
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
  /* Makes scores.js: each figure is CIEDE2000 between the two drawn pictures. */
  async function measureAll() {
    const out = {}
    for (const d of DEFS) {
      for (const p of PHOTOS) {
        const { m } = await PX.small(jobOf(d, p))
        const whole = [Math.round(m.shares.seen * 100), Math.round(m.shares.off * 100)]
        out[`${d.id}/${p.file}`] = { median: m.median, p95: m.p95, families: m.families.slice(0, 4).map((f) => [f.name, Math.round(f.median * 10) / 10, f.way]), shares: [100 - whole[0] - whole[1], ...whole], spot: [m.spot.x, m.spot.y] }
      }
    }
    return out
  }
  return { mount, mountAll, measureAll, check, reasons, verdictOf }
})()
