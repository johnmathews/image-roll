/* The shot view on a phone, for the 261223-overlay-row-phone mockup. OR.mount(host, cfg) draws one
   live phone whose overlay row arrives after the shot, as in the app (frontend/src/views/
   ShotView.vue and components/OverlayBar.vue). Four places for the row:
     today  between the photo and next and previous
     A      under next and previous
     B      where it is today, its room kept from the start
     C      in the panel, under the score */
window.OR = (() => {
  const SHOTS = [
    { no: 28, file: 'DSCF4133', id: 'c1', score: 86, bands: [118, 160], box: [84, 48, 118, 118], shares: [59, 21, 20] },
    { no: 29, file: 'DSCF4134', id: 's1', score: 74, bands: [96, 152], box: [90, 78, 122, 153], shares: [48, 28, 24] },
    { no: 30, file: 'DSCF4135', id: 'c3', score: 52, bands: [126, 158], box: [144, 80, 164, 122], shares: [63, 16, 21] },
    { no: 31, file: 'DSCF4136', id: 'v1', score: null, video: true },
    { no: 32, file: 'DSCF4137', id: 'p1', score: 91, bands: [60, 130], box: [70, 4, 170, 198], shares: [30, 35, 35] },
    { no: 33, file: 'DSCF4138', id: 's3', score: null },
    { no: 34, file: 'DSCF4139', id: 'c2', score: 83, bands: [112, 158], box: [92, 44, 126, 112], shares: [56, 23, 21] },
  ]
  const has = (s) => !!s.bands
  const LAYERS = [['objects', 'Objects'], ['mask', 'Subject mask'], ['depth', 'Depth']]
  const STAR = '<svg class="star" viewBox="0 0 12 12" aria-hidden="true" focusable="false"><path d="M6 0.8L7.4 4.5 11.4 4.7 8.3 7.2 9.4 11.1 6 8.9 2.6 11.1 3.7 7.2 0.6 4.7 4.6 4.5Z"/></svg>'
  const RING = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>'

  /* What a layer draws, roughly: the question here is the row, and not the overlay. */
  function drawn(s, layer) {
    if (!layer || !has(s)) return ''
    const [x1, y1, x2, y2] = s.box
    const two = (el) => `${el('halo')}${el('ink')}`
    const inner = layer === 'depth'
      ? `<g opacity=".4"><rect class="far" width="300" height="${s.bands[0]}"/><rect class="middle" y="${s.bands[0]}" width="300" height="${s.bands[1] - s.bands[0]}"/><rect class="near" y="${s.bands[1]}" width="300" height="${200 - s.bands[1]}"/></g>`
      : layer === 'objects' ? two((c) => `<rect class="${c}" x="${x1}" y="${y1}" width="${x2 - x1}" height="${y2 - y1}"/>`)
        : two((c) => `<ellipse class="${c}" cx="${(x1 + x2) / 2}" cy="${(y1 + y2) / 2}" rx="${(x2 - x1) / 2}" ry="${(y2 - y1) / 2}"/>`)
    return `<svg class="ov" viewBox="0 0 300 200" preserveAspectRatio="none" aria-hidden="true">${inner}</svg>`
  }
  function legend(s, layer) {
    if (!layer) return ''
    const body = layer === 'depth'
      ? `<ul>${[['far', 'Background', 0], ['middle', 'Middle', 1], ['near', 'Foreground', 2]].map(([c, n, i]) => `<li><span class="chip ${c}"></span>${n} <span class="code">${s.shares[i]}%</span></li>`).join('')}</ul><p>The subject is in the middle band.</p><p>Colours: three hues. Change them in Settings.</p>`
      : layer === 'objects' ? '<ul><li>Solid line: the subject</li></ul><p>Nothing competes with the subject.</p><p>Only what the detector knows has a box.</p>'
        : '<ul><li>The subject, as the analysis sees it</li></ul><p>The subject meets no edge.</p>'
    return `<div class="legend caption"><p class="caption-strong">${LAYERS.find(([l]) => l === layer)[1]}</p>${body}<p>The overlay explains the score. It keeps and skips nothing.</p></div>`
  }
  function row(st, off) {
    return `<div class="ov-row" role="group" aria-label="Overlay"><span class="ov-h caption">Overlay</span>${LAYERS.map(([l, name]) => `<button class="btn btn-quiet label" type="button" data-layer="${l}" aria-pressed="${st.layer === l && !off}"${off ? ' disabled' : ''}>${name}</button>`).join('')}</div>`
  }

  function screen(st) {
    const s = SHOTS[st.i]
    const here = st.arrived && has(s)
    const bar = here ? `<div class="ov-bar">${row(st, false)}${legend(s, st.layer)}</div>` : ''
    const kept = here ? bar : st.arrived ? '<div class="ov-bar"><p class="ov-none caption">This shot has no overlay.</p></div>' : `<div class="ov-bar">${row(st, true)}</div>`
    const nav = `<div class="shot-nav"><button class="btn btn-secondary label" type="button" data-move="-1"${st.i === 0 ? ' disabled' : ''}>Previous shot</button><span class="caption dim">${st.i + 1} of ${SHOTS.length}</span><button class="btn btn-secondary label" type="button" data-move="1"${st.i === SHOTS.length - 1 ? ' disabled' : ''}>Next shot</button></div>`
    const under = { today: bar + nav, A: nav + bar, B: kept + nav, C: nav }[st.place]
    const facts = s.score === null ? `<p>${s.video ? 'Videos are not scored.' : 'Not scored yet'}</p>`
      : `<dl class="facts"><div><dt class="caption dim">Score</dt><dd class="code">${s.score}</dd></div><div><dt class="caption dim">Rank in its group</dt><dd class="code">1 of 4</dd></div></dl>`
    return `<div class="top"><p class="title-2">image-roll</p><span class="label">Rolls</span><span class="label">Search</span><span class="label">Commands</span></div>
      <div class="or-scroll"><header class="detail-head"><button class="btn btn-quiet label" type="button" data-inert>Back to contact sheet</button><p class="caption dim">Group 8 · Similar</p></header>
      <figure class="photo"><svg viewBox="0 0 300 200" preserveAspectRatio="xMidYMid slice" role="img" aria-label="${s.file}"><use href="#ph-${s.id}"/></svg>${here ? drawn(s, st.layer) : ''}<span class="tag code-small">${s.video ? 'MOV 4K' : 'RAW+JPG'}</span></figure>
      ${under}
      <aside class="panel" aria-label="About this shot"><div><h3 class="title-1"><span class="shot-no">${s.no}</span>${s.file}</h3><p class="state caption">${RING}Undecided</p></div>${facts}
      ${st.place === 'C' ? bar : ''}
      ${s.score === null ? '' : '<section><h4 class="caption dim">Reasons</h4><p>No problems found.</p></section><section><h4 class="caption dim">Signals</h4><dl class="facts"><div><dt>Sharpness</dt><dd class="code">91</dd></div><div><dt>Subject</dt><dd class="code">88</dd></div><div><dt>Depth</dt><dd class="code">84</dd></div></dl></section>'}
      <section><h4 class="caption dim">Files</h4><p class="code">${s.file}${s.video ? '.MOV' : '.RAF'}</p></section></aside></div>
      <div class="touch"><div class="stars">${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-inert aria-label="${n} star${n > 1 ? 's' : ''}">${STAR}</button>`).join('')}</div><div class="touch-row"><button class="btn btn-secondary label" type="button" data-inert>Keep shot</button><button class="btn btn-secondary label" type="button" aria-disabled="true" data-inert>Edit shot</button></div></div>`
  }

  function mount(host, cfg) {
    const st = { place: 'today', i: 0, layer: null, arrived: true, delay: 400, next: 0, missed: 0, none: 0, ...cfg }
    const dev = document.createElement('div')
    dev.className = 'or-device'
    dev.setAttribute('role', 'region')
    dev.setAttribute('aria-label', st.place === 'today' ? 'Today, live' : `Option ${st.place}, live`)
    if (cfg.h) dev.style.height = `${cfg.h}px`
    dev.style.width = `${cfg.w || 390}px`
    let timer = 0
    const told = (what) => cfg.onChange?.(what, api)
    const nextTop = () => { const b = dev.querySelector('[data-move="1"]'); return b.offsetTop }

    function draw(focus) {
      const top = dev.querySelector('.or-scroll')?.scrollTop || 0
      dev.innerHTML = screen(st)
      dev.querySelector('.or-scroll').scrollTop = top
      if (focus) dev.querySelector(focus)?.focus({ preventScroll: true })
    }
    /* The shot shows at once, and its overlay's answer comes st.delay later. */
    function go(i, focus) {
      clearTimeout(timer)
      st.i = Math.max(0, Math.min(SHOTS.length - 1, i))
      st.arrived = false
      draw(focus)
      const was = nextTop()
      timer = setTimeout(() => {
        const at = dev.contains(document.activeElement) ? document.activeElement : null
        const keep = at?.dataset.move ? `[data-move="${at.dataset.move}"]` : null
        st.arrived = true
        draw(keep)
        st.moved = nextTop() - was
        told('arrived')
      }, st.delay)
      told('shot')
    }
    function toggle(layer, focus) { st.layer = st.layer === layer ? null : layer; draw(focus && `[data-layer="${layer}"]`); told('layer') }

    dev.addEventListener('click', (e) => {
      const b = e.target.closest('button')
      // A tap beside every button, close under or over next and previous, was meant for one.
      if (!b && e.target.closest('.or-scroll') && !e.target.closest('.photo')) { st.none += 1; told('none') }
      if (!b || b.disabled) return
      if (b.dataset.move) { st.next += 1; go(st.i + Number(b.dataset.move), `[data-move="${b.dataset.move}"]`) }
      else if (b.dataset.layer) { st.missed += 1; toggle(b.dataset.layer, true) }
    })

    /* The defect, played: a tap on Next shot on a video, which has no row, then one on the same
       spot just after the next shot's row came. */
    const wait = (ms) => new Promise((r) => setTimeout(r, ms))
    let playing = false
    async function replay() {
      if (playing) return
      playing = true
      st.layer = null; st.moved = 0
      clearTimeout(timer); st.i = 3; st.arrived = true; draw()
      dev.querySelector('.or-scroll').scrollTop = 0
      const scale = () => dev.getBoundingClientRect().width / dev.offsetWidth
      const box = (el) => { const d = dev.getBoundingClientRect(); const r = el.getBoundingClientRect(); const k = scale(); return { x: (r.left - d.left) / k, y: (r.top - d.top) / k, w: r.width / k, h: r.height / k } }
      const n = box(dev.querySelector('[data-move="1"]'))
      const spot = { x: n.x + n.w / 2, y: n.y + n.h / 2 }
      const press = async () => {
        const dot = document.createElement('span')
        dot.className = 'finger'
        dot.style.left = `${spot.x}px`; dot.style.top = `${spot.y}px`
        dev.append(dot)
        await wait(260)
        // The same reach as the app: 8px round next and previous, 9px round the row's buttons.
        const hit = [...dev.querySelectorAll('.shot-nav button, .ov-row button')].find((b) => { const r = box(b); const reach = b.dataset.layer ? 9 : 8; return spot.x >= r.x && spot.x <= r.x + r.w && spot.y >= r.y - reach && spot.y <= r.y + r.h + reach })
        const name = hit ? hit.textContent.trim() : 'nothing'
        if (hit?.dataset.move) go(st.i + 1); else if (hit && !hit.disabled) toggle(hit.dataset.layer)
        dev.append(dot)
        return { name, dot }
      }
      told('playing')
      await wait(500)
      const first = await press()
      await wait(300); first.dot.remove()
      await wait(Math.max(0, st.delay - 300) + 60)
      const second = await press()
      st.hit = second.name
      told('played')
      await wait(1400)
      second.dot.remove()
      dev.querySelector('.finger')?.remove()
      playing = false
    }
    const api = { dev, st, go, replay, draw }
    draw()
    host.append(dev)
    return api
  }

  function pictures() {
    if (document.getElementById('or-photos')) return
    const d = document.createElement('div')
    d.id = 'or-photos'
    d.innerHTML = window.IR_PHOTOS
    document.body.prepend(d)
  }
  function fit() {
    for (const f of document.querySelectorAll('.or-fit')) {
      const dev = f.querySelector('.or-device')
      if (!dev) continue
      const s = Math.min(1, f.clientWidth / dev.offsetWidth)
      dev.style.transformOrigin = '0 0'
      dev.style.transform = `scale(${s})`
      f.style.height = `${dev.offsetHeight * s}px`
    }
  }
  return { mount, pictures, fit, SHOTS }
})()
