/* The shot view with the composition overlay, for the 261218-composition-overlay mockup.
   window.CO draws the ShotDetail screen (and, for the first step of each flow, a ShotGroup of two
   ShotTiles) into any element, in the components' preview markup, for one of the three options:

     A  traced lines on the photo, one layer at a time, each composition reason a button to its layer
     B  shaded layers on the photo that stack, on at opening for the shot's own reasons
     C  a map beside the photo, in the side panel, the large photo left clean

   Every screen is live: click it, then O, M and D switch the layers, H and L move to the other shot.
   The two photos are drawn here. No photograph is loaded. The analysis's numbers are made up, in the
   shapes the plan's units W5 to W7 name: boxes with a class and a role, a subject mask, three depth
   bands with their share of the photo. */
(() => {
  // ---- Shapes ------------------------------------------------------------------------------
  // A standing figure and a dog, as outlines, so the photo and the subject mask share one path.
  const PERSON = [[0, 0], [0.09, 0.01], [0.13, 0.06], [0.12, 0.12], [0.07, 0.15], [0.2, 0.19], [0.27, 0.24], [0.3, 0.45], [0.25, 0.47], [0.22, 0.3], [0.2, 0.55], [0.16, 0.99], [0.06, 1], [0.03, 0.6], [-0.03, 0.6], [-0.06, 1], [-0.16, 0.99], [-0.2, 0.55], [-0.22, 0.3], [-0.25, 0.47], [-0.3, 0.45], [-0.27, 0.24], [-0.2, 0.19], [-0.07, 0.15], [-0.12, 0.12], [-0.13, 0.06], [-0.09, 0.01]]
  const DOG = [[0, 0.25], [0.12, 0.08], [0.2, 0.12], [0.24, 0.3], [0.3, 0.35], [0.85, 0.32], [0.95, 0.2], [1, 0.25], [0.93, 0.42], [0.92, 1], [0.82, 1], [0.8, 0.62], [0.4, 0.62], [0.36, 1], [0.26, 1], [0.25, 0.55], [0.14, 0.45], [0.03, 0.42]]
  const n = (v) => +v.toFixed(1)
  const P = (pts) => 'M' + pts.map(([x, y]) => `${n(x)} ${n(y)}`).join(' L') + 'Z'
  const person = (cx, top, h) => P(PERSON.map(([u, v]) => [cx + u * h, top + v * h]))
  const dog = (x, y, w, h) => P(DOG.map(([u, v]) => [x + u * w, y + v * h]))
  const line = (pts) => 'M' + pts.map(([x, y]) => `${x} ${y}`).join(' L')
  const regions = (b1, b2) => ({
    background: `M0 0 L300 0 L${[...b1].reverse().map(([x, y]) => `${x} ${y}`).join(' L')} Z`,
    middle: `${line(b1)} L${[...b2].reverse().map(([x, y]) => `${x} ${y}`).join(' L')} Z`,
    foreground: `${line(b2)} L300 200 L0 200 Z`,
  })

  // ---- The two shots -------------------------------------------------------------------------
  const nightSubject = person(180, 72, 88)
  const snowSubject = person(292, 60, 104)
  const nightBands = [[[0, 92], [50, 90], [100, 95], [150, 92], [200, 89], [250, 93], [300, 91]], [[0, 168], [60, 165], [120, 166], [180, 163], [240, 166], [300, 164]]]
  const snowBands = [[[0, 34], [60, 33], [120, 35], [180, 32], [240, 34], [300, 33]], [[0, 190], [75, 189], [150, 191], [225, 189], [300, 190]]]
  const treeLine = (() => {
    let d = 'M-60 34 V29'; let x = -60; let k = 0
    while (x < 360) { x += 5 + (k % 3) * 2; d += ` L${x} ${26 + ((k * 7) % 5)} L${x + 2} ${29 + (k % 2)}`; k += 1 }
    return d + ' V34 Z'
  })()

  const SCENES = {
    night: {
      id: 'co-night', no: 31, file: 'DSCF4136', where: 'Group 8 · Similar · shot 2 of 4', place: '2 of 4',
      score: 71, rank: '2 of 4', formats: 'RAW+JPG', reasons: ['Cluttered'],
      signals: [['Sharpness', 82], ['Exposure', 64], ['Subject sharpness', 77], ['Placement', 74], ['Clutter', 38], ['Depth', 69], ['Aesthetics', 66]],
      files: [['DSCF4136.RAF', 'RAW · 36.9 MB'], ['DSCF4136.JPG', 'JPG · 12.1 MB']],
      subject: nightSubject,
      objects: [
        { cls: 'Person', role: 'subject', box: [153, 72, 207, 160] },
        { cls: 'Dog', role: 'supports', box: [197, 138, 233, 162] },
        { cls: 'Bicycle', role: 'competes', box: [14, 94, 80, 161] },
        { cls: 'Car', role: 'competes', box: [228, 108, 296, 152] },
      ],
      bands: nightBands,
      depth: [{ name: 'Background', share: 46, top: 0 }, { name: 'Middle', share: 37, top: 91, subject: true }, { name: 'Foreground', share: 17, top: 164 }],
      objectsNote: 'Two objects compete with the subject.',
      depthNote: 'The subject is in the middle band, the sharpest of the three.',
    },
    snow: {
      id: 'co-snow', no: 34, file: 'DSCF4139', where: 'Group 9 · Burst · shot 3 of 5', place: '3 of 5',
      score: 58, rank: '3 of 5', formats: 'RAW+JPG', reasons: ['Subject cut off', 'Flat depth'],
      signals: [['Sharpness', 88], ['Exposure', 71], ['Subject sharpness', 84], ['Placement', 41], ['Clutter', 92], ['Depth', 22], ['Aesthetics', 63]],
      files: [['DSCF4139.RAF', 'RAW · 37.4 MB'], ['DSCF4139.JPG', 'JPG · 10.6 MB']],
      subject: snowSubject,
      edge: { x: 300, y1: 61, y2: 163, words: 'Cut off at the right edge' },
      objects: [
        { cls: 'Person', role: 'subject', box: [261, 60, 300, 164] },
        { cls: 'Dog', role: 'supports', box: [190, 146, 226, 170] },
      ],
      bands: snowBands,
      depth: [{ name: 'Background', share: 17, top: 0 }, { name: 'Middle', share: 78, top: 33, subject: true }, { name: 'Foreground', share: 5, top: 189 }],
      objectsNote: 'Nothing competes with the subject.',
      depthNote: '78% of the photo is in one band, and no band is sharper than the others.',
    },
  }
  const ORDER = ['night', 'snow']

  const PHOTOS = `<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>
<linearGradient id="cn-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#06080e"/><stop offset="1" stop-color="#1a2030"/></linearGradient>
<linearGradient id="cn-ground" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1d1b20"/><stop offset="1" stop-color="#2e2824"/></linearGradient>
<radialGradient id="cn-glow"><stop offset="0" stop-color="#ffd9a0" stop-opacity=".95"/><stop offset=".25" stop-color="#f2b866" stop-opacity=".45"/><stop offset="1" stop-color="#f2b866" stop-opacity="0"/></radialGradient>
<linearGradient id="cn-coat" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#46392f"/><stop offset="1" stop-color="#9c7b5c"/></linearGradient>
<linearGradient id="cs-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d4dbe1"/><stop offset="1" stop-color="#eceff1"/></linearGradient>
<linearGradient id="cs-field" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e6e9e7"/><stop offset=".5" stop-color="#f3f4f2"/><stop offset="1" stop-color="#e9ebe8"/></linearGradient>
</defs>
<symbol id="co-night" viewBox="0 0 300 200">
<rect width="300" height="200" fill="url(#cn-sky)"/>
<path d="M0 93V44h22v-10h26v22h18V30h34v16h20V22h30v28h24V38h40v18h30V28h36v65Z" fill="#0f121a"/>
<g fill="#e0a95c" opacity=".7"><rect x="8" y="52" width="3" height="4"/><rect x="30" y="42" width="3" height="4"/><rect x="36" y="60" width="3" height="4"/><rect x="74" y="38" width="3" height="4"/><rect x="88" y="50" width="3" height="4"/><rect x="146" y="30" width="3" height="4"/><rect x="160" y="44" width="3" height="4"/><rect x="204" y="46" width="3" height="4"/><rect x="218" y="62" width="3" height="4"/><rect x="246" y="36" width="3" height="4"/><rect x="280" y="40" width="3" height="4"/><rect x="288" y="58" width="3" height="4"/></g>
<rect y="91" width="300" height="109" fill="url(#cn-ground)"/>
<path d="M0 152 L122 108 M300 162 L200 110" stroke="#3b342e" stroke-width="1.2" fill="none"/>
<path d="M150 200 L162 112" stroke="#4d4239" stroke-width="2" stroke-dasharray="9 8" fill="none"/>
<ellipse cx="122" cy="178" rx="9" ry="20" fill="#f2b866" opacity=".12"/>
<path d="M122 120V40" stroke="#2c2b30" stroke-width="2"/><circle cx="122" cy="40" r="28" fill="url(#cn-glow)"/><circle cx="122" cy="40" r="2.6" fill="#fff1d6"/>
<path d="M262 104V62" stroke="#25242a" stroke-width="1.4"/><circle cx="262" cy="62" r="16" fill="url(#cn-glow)"/><circle cx="262" cy="62" r="1.6" fill="#fff1d6"/>
<g stroke="#6a625c" stroke-width="2.2" fill="none"><circle cx="30" cy="147" r="13"/><circle cx="64" cy="147" r="13"/><path d="M30 147 L44 124 L64 147 M44 124 L58 122 L64 147 M40 118 H48 M56 116 L58 122"/></g>
<circle cx="48" cy="101" r="5.5" fill="#4f4640"/><path d="M43 107 L56 109 L54 124 L44 124Z" fill="#4f4640"/><path d="M54 111 L59 119 M46 124 L42 140 M52 124 L56 138" stroke="#4f4640" stroke-width="3" stroke-linecap="round"/>
<circle cx="233" cy="133" r="14" fill="url(#cn-glow)" opacity=".7"/>
<path d="M230 144v-14q2-8 10-10l10-8h26l10 8q8 2 8 10v14Z" fill="#2a2d35"/><path d="M252 114h22l7 7h-36Z" fill="#14161b"/>
<circle cx="242" cy="146" r="6" fill="#0c0d10"/><circle cx="284" cy="146" r="6" fill="#0c0d10"/><circle cx="233" cy="133" r="2.4" fill="#fff4d6"/>
<path d="${nightSubject}" fill="url(#cn-coat)"/><circle cx="181" cy="79" r="7.5" fill="#c99a76"/>
<path d="${dog(197, 138, 36, 24)}" fill="#7c5f43"/>
</symbol>
<symbol id="co-snow" viewBox="0 0 300 200" overflow="visible">
<rect x="-60" width="420" height="34" fill="url(#cs-sky)"/>
<path d="${treeLine}" fill="#aeb6ba" opacity=".75"/>
<rect x="-60" y="33" width="420" height="167" fill="url(#cs-field)"/>
<path d="M-60 120 Q40 112 120 122 T300 118 T360 120 M-60 168 Q60 160 150 170 T360 166" stroke="#d6dbd8" stroke-width="2" fill="none"/>
<g fill="#cfd5d2"><ellipse cx="40" cy="192" rx="3" ry="1.6"/><ellipse cx="70" cy="187" rx="3" ry="1.6"/><ellipse cx="100" cy="183" rx="3" ry="1.6"/><ellipse cx="130" cy="179" rx="3" ry="1.6"/><ellipse cx="160" cy="176" rx="3" ry="1.6"/><ellipse cx="190" cy="173" rx="3" ry="1.6"/><ellipse cx="220" cy="170" rx="3" ry="1.6"/><ellipse cx="250" cy="167" rx="3" ry="1.6"/></g>
<path d="${dog(190, 146, 36, 24)}" fill="#4b3b2f"/>
<path d="${snowSubject}" fill="#30353d"/><path d="M285 76 h16 v5 h-16Z" fill="#a1402f"/><circle cx="293" cy="68" r="8" fill="#d9b79c"/>
</symbol></svg>`

  // ---- Words ---------------------------------------------------------------------------------
  const LAYERS = {
    objects: { key: 'O', name: 'Objects', short: 'Objects' },
    mask: { key: 'M', name: 'Subject mask', short: 'Mask' },
    depth: { key: 'D', name: 'Depth', short: 'Depth' },
  }
  const LAYER_OF = { 'Cluttered': 'objects', 'Subject cut off': 'mask', 'Flat depth': 'depth' }
  const ROLE = { subject: 'subject', supports: 'supports', competes: 'competes' }
  const NO_VERDICT = 'The overlay explains the score. It keeps and skips nothing.'
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
  const pct = (v, of) => `${n((v / of) * 100)}%`

  // ---- The overlay ---------------------------------------------------------------------------
  let uid = 0
  const twoTone = (d, cls = '') => `<path class="halo ${cls}" d="${d}"/><path class="ink ${cls}" d="${d}"/>`
  const rect = ([x1, y1, x2, y2]) => `M${x1} ${y1} H${x2} V${y2} H${x1} Z`

  /* mode: 'line' (A), 'shade' (B) or 'map' (C). layers: a Set of objects, mask, depth. */
  function overlay(scene, layers, mode) {
    const id = `co${(uid += 1)}`
    const parts = []
    const defs = []
    const reg = regions(...scene.bands)
    if (layers.has('depth')) {
      if (mode === 'shade') {
        defs.push(`<pattern id="${id}-near" patternUnits="userSpaceOnUse" width="4" height="4" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="4" class="hatch-halo"/><line x1="0" y1="0" x2="0" y2="4" class="hatch-ink"/></pattern>`)
        defs.push(`<pattern id="${id}-far" patternUnits="userSpaceOnUse" width="8" height="8" patternTransform="rotate(-45)"><line x1="0" y1="0" x2="0" y2="8" class="hatch-halo"/><line x1="0" y1="0" x2="0" y2="8" class="hatch-ink"/></pattern>`)
        for (const band of scene.depth) {
          if (band.subject) continue
          const key = band.name.toLowerCase()
          parts.push(`<path d="${reg[key]}" style="fill:url(#${id}-${key === 'foreground' ? 'near' : 'far'});stroke:none;vector-effect:none"/>`)
        }
      }
      if (mode === 'map') {
        parts.push(`<path class="band" d="${reg.foreground}" style="opacity:.34"/><path class="band" d="${reg.middle}" style="opacity:.16"/>`)
        for (const b of scene.bands) parts.push(`<path class="ink is-band" d="${line(b)}"/>`)
      } else {
        for (const b of scene.bands) parts.push(twoTone(line(b), 'is-band'))
      }
    }
    if (layers.has('mask')) {
      if (mode === 'shade') parts.push(`<path class="veil" fill-rule="evenodd" d="M0 0 H300 V200 H0 Z ${scene.subject}"/>`)
      if (mode === 'map') parts.push(`<path class="subject-fill" d="${scene.subject}"/><path class="ink" d="${scene.subject}"/>`)
      else parts.push(twoTone(scene.subject))
      if (scene.edge) {
        const e = scene.edge
        const d = `M${e.x - 1} ${e.y1} V${e.y2}`
        parts.push(mode === 'map' ? `<path class="ink is-edge" d="${d}"/>` : twoTone(d, 'is-edge'))
      }
    }
    if (layers.has('objects')) {
      if (mode === 'shade') {
        defs.push(`<pattern id="${id}-comp" patternUnits="userSpaceOnUse" width="5" height="5" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="5" class="hatch-halo"/><line x1="0" y1="0" x2="0" y2="5" class="hatch-ink"/></pattern>`)
      }
      for (const o of scene.objects) {
        const d = rect(o.box)
        const cls = o.role === 'competes' ? 'is-competes' : ''
        if (mode === 'shade' && o.role === 'competes') parts.push(`<path d="${d}" style="fill:url(#${id}-comp);stroke:none;vector-effect:none"/>`)
        parts.push(mode === 'map' ? `<path class="ink ${cls}" d="${d}"/>` : twoTone(d, cls))
      }
    }
    return `<svg class="ov" viewBox="0 0 300 200" preserveAspectRatio="none" aria-hidden="true" focusable="false"><defs>${defs.join('')}</defs>${parts.join('')}</svg>`
  }

  function tags(scene, layers, mode) {
    const short = mode === 'map'
    const out = []
    const at = (text, style, label) => out.push(`<span class="tag code-small" style="${style}">${label ? `<b>${esc(label)}</b>` : ''}${esc(text)}</span>`)
    if (layers.has('objects')) {
      for (const o of scene.objects) {
        const [x1, y1, x2, y2] = o.box
        const h = (x1 + x2) / 2 > 200 ? `right:calc(${pct(300 - x2, 300)} + 2px)` : `left:${pct(x1, 300)}`
        const v = o.role === 'supports' ? `top:calc(${pct(y2, 200)} + 4px)` : `top:calc(${pct(y1, 200)} - 22px)`
        at(short ? o.cls : `${o.cls} · ${ROLE[o.role]}`, `${h};${v}`)
      }
    }
    if (layers.has('mask')) {
      if (!layers.has('objects')) {
        const [x1, y1, x2] = scene.objects[0].box
        const h = (x1 + x2) / 2 > 200 ? `right:calc(${pct(300 - x2, 300)} + 2px)` : `left:${pct(x1, 300)}`
        at('Subject', `${h};top:calc(${pct(y1, 200)} - 22px)`)
      }
      if (scene.edge) {
        const e = scene.edge
        at(short ? 'Cut off' : e.words, `right:4px;top:calc(${pct(e.y2, 200)} + 5px)`)
      }
    }
    if (layers.has('depth')) {
      for (const b of scene.depth) {
        const words = short ? `${b.name}` : `${b.name} ${b.share}%${b.subject ? ' · subject' : ''}`
        at(words, `right:6px;top:min(calc(${pct(b.top, 200)} + 4px), calc(100% - 22px))`)
      }
    }
    return out.length ? `<div class="ov-tags" aria-hidden="true">${out.join('')}</div>` : ''
  }

  /* What the overlay drew, for a screen reader: the same facts as the tags, as one list. */
  function described(scene, layers) {
    const items = []
    if (layers.has('objects')) for (const o of scene.objects) items.push(`${o.cls}: ${ROLE[o.role]}.`)
    if (layers.has('mask')) items.push(scene.edge ? `The subject mask. ${scene.edge.words}.` : 'The subject mask. It meets no edge.')
    if (layers.has('depth')) for (const b of scene.depth) items.push(`${b.name}: ${b.share}% of the photo${b.subject ? ', with the subject' : ''}.`)
    return items.length ? `<ul class="sr-only">${items.map((i) => `<li>${esc(i)}</li>`).join('')}</ul>` : ''
  }

  const sample = (cls) => `<svg class="sample" viewBox="0 0 28 10" aria-hidden="true"><path class="halo ${cls}" d="M2 5 H26"/><path class="ink ${cls}" d="M2 5 H26"/></svg>`
  const hatch = (spacing, angle) => `<span class="sample-fill" aria-hidden="true" style="background: repeating-linear-gradient(${angle}deg, var(--ink) 0 1px, transparent 1px ${spacing}px), var(--canvas); border: 1px solid var(--control-border)"></span>`
  const veilSample = `<span class="sample-fill" aria-hidden="true" style="background: var(--ink-secondary); border: 1px solid var(--control-border)"></span>`

  function legend(scene, layer, mode) {
    const item = (mark, words) => `<li>${mark}<span>${esc(words)}</span></li>`
    let body = ''
    let note = ''
    if (layer === 'objects') {
      body = item(sample(''), 'The subject, and what supports it') +
        item(mode === 'shade' ? hatch(5, 45) : sample('is-competes'), 'Competes with the subject')
      note = scene.objectsNote
    } else if (layer === 'mask') {
      body = item(mode === 'shade' ? veilSample : sample(''), mode === 'shade' ? 'Veiled: everything that is not the subject' : 'The subject, as the analysis sees it') +
        (scene.edge ? item(sample('is-edge'), 'Where it meets the edge of the photo') : '')
      note = scene.edge ? 'The subject is cut off.' : 'The subject meets no edge.'
    } else {
      body = (mode === 'shade'
        ? item(hatch(4, 45), 'Foreground') + item(hatch(8, -45), 'Background')
        : item(sample('is-band'), 'Where one band meets the next')) +
        `<li class="code">${scene.depth.map((b) => `${b.name} ${b.share}%`).join(' · ')}</li>`
      note = scene.depthNote
    }
    return `<div class="legend caption"><p class="legend-h">${LAYERS[layer].name}</p><ul>${body}</ul><p class="note">${esc(note)}</p></div>`
  }

  // ---- The screen ----------------------------------------------------------------------------
  const STAR = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true" focusable="false"><path d="M6 0.8L7.4 4.5 11.4 4.7 8.3 7.2 9.4 11.1 6 8.9 2.6 11.1 3.7 7.2 0.6 4.7 4.6 4.5Z" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/></svg>'
  const UNDECIDED = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>'

  function layerButton(layer, on, extra = '') {
    const L = LAYERS[layer]
    return `<button class="btn btn-quiet label" type="button" aria-pressed="${on}" data-layer="${layer}"${extra}>${L.name}<kbd class="kbd-desk">${L.key}</kbd></button>`
  }

  function reasonsSection(st, scene) {
    const asButtons = st.opt === 'A' || st.opt === 'C'
    const items = scene.reasons.map((r) => {
      const layer = LAYER_OF[r]
      if (!asButtons || !layer) return `<li class="reason-plain">${esc(r)}</li>`
      const on = st.opt === 'A' ? st.layers.has(layer) : st.map === layer
      const focus = st.focusReason === r ? ' is-focus' : ''
      const then = st.opt === 'A' ? (on ? 'Hide' : 'Show') : (on ? 'On the map' : 'Show on the map')
      return `<li><button class="btn btn-quiet reason-btn${focus}" type="button" aria-pressed="${on}" data-layer="${layer}">${esc(r)}<span class="then caption">${then}</span><kbd class="kbd-desk">${LAYERS[layer].key}</kbd></button></li>`
    })
    return `<section><h2 class="detail-h caption">Reasons</h2><ul class="reasons-list">${items.join('')}</ul></section>`
  }

  function sectionB(st, scene) {
    const on = [...st.layers]
    const why = st.auto && on.length
      ? `<p class="ov-why caption">On for this shot’s reasons: ${scene.reasons.filter((r) => LAYER_OF[r]).join(', ')}.</p>` : ''
    return `<section class="ov-section"><h2 class="detail-h caption">Overlay</h2>
      <div class="ov-toggles" role="group" aria-label="Overlay">${['objects', 'mask', 'depth'].map((l) => `<button class="btn btn-quiet label" type="button" aria-pressed="${st.layers.has(l)}" data-layer="${l}"><span class="box" aria-hidden="true"></span>${LAYERS[l].name}<kbd class="kbd-desk">${LAYERS[l].key}</kbd></button>`).join('')}</div>
      ${why}${['objects', 'mask', 'depth'].filter((l) => st.layers.has(l)).map((l) => legend(scene, l, 'shade')).join('')}
      ${on.length ? `<p class="caption ov-why">${NO_VERDICT}</p>` : ''}</section>`
  }

  function sectionC(st, scene) {
    const layer = new Set([st.map])
    return `<section class="map-section"><h2 class="detail-h caption">Composition</h2>
      <div class="map-tabs" role="group" aria-label="Map">${['objects', 'mask', 'depth'].map((l) => `<button class="btn btn-quiet label" type="button" aria-pressed="${st.map === l}" data-layer="${l}">${LAYERS[l].short}<kbd class="kbd-desk">${LAYERS[l].key}</kbd></button>`).join('')}</div>
      <figure class="map" aria-label="Map of the photo: ${LAYERS[st.map].name}"><svg class="map-photo" viewBox="0 0 300 200" preserveAspectRatio="none" aria-hidden="true" focusable="false"><use href="#${scene.id}"/></svg><div class="map-veil"></div>${overlay(scene, layer, 'map')}${tags(scene, layer, 'map')}${described(scene, layer)}</figure>
      ${legend(scene, st.map, 'map')}<p class="caption ov-why">${NO_VERDICT}</p></section>`
  }

  function screen(st) {
    const scene = SCENES[st.photo]
    const onPhoto = st.opt === 'C' ? '' : overlay(scene, st.layers, st.opt === 'A' ? 'line' : 'shade') + tags(scene, st.layers, st.opt === 'A' ? 'line' : 'shade') + described(scene, st.layers)
    const aBar = st.opt !== 'A' ? '' : `<div class="ov-bar" role="group" aria-label="Overlay"><span class="ov-bar-h caption">Overlay</span>${['objects', 'mask', 'depth'].map((l) => layerButton(l, st.layers.has(l))).join('')}</div>
      ${st.layers.size ? `<div class="ov-legend">${legend(scene, [...st.layers][0], 'line')}<p class="caption ov-why" style="margin-top:var(--space-1)">${NO_VERDICT}</p></div>` : '<div style="height:var(--space-8)"></div>'}`
    const bOnPhone = st.opt === 'B' && st.phone ? `<div class="ov-section-phone">${sectionB(st, scene)}</div>` : ''
    const stars = [1, 2, 3, 4, 5].map((k) => `<button class="btn btn-quiet" type="button" style="width:28px;padding:0" aria-label="${k} star${k > 1 ? 's' : ''}">${STAR}</button>`).join('')
    return `
<header class="detail-head"><button class="btn btn-quiet label" type="button">Back to contact sheet<kbd class="kbd-desk">Esc</kbd></button><p class="detail-where caption">${scene.where}</p></header>
<div class="detail-body">
  <div class="detail-main">
    <figure class="detail-photo"><div class="photo"><svg viewBox="0 0 300 200" preserveAspectRatio="none" role="img" aria-label="Shot ${scene.no}, ${scene.file}"><use href="#${scene.id}"/></svg></div>${onPhoto}<span class="tag code-small">${scene.formats}</span></figure>
    ${st.opt === 'B' || st.opt === 'C' ? (st.phone ? '' : '<div style="height:var(--space-8)"></div>') : ''}
    ${aBar}${bOnPhone}
    <div class="shot-nav"><button class="btn btn-secondary label" type="button" data-move="-1">Previous shot</button><span class="shot-nav-where caption">${scene.place}</span><button class="btn btn-secondary label" type="button" data-move="1">Next shot</button></div>
  </div>
  <aside class="detail-side" aria-label="About this shot">
    <div class="detail-title"><h1 class="title-1"><span class="shot-no">${scene.no}</span>${scene.file}</h1><div class="cap-row"><span class="state caption">${UNDECIDED}Undecided</span></div></div>
    ${st.phone ? '' : `<section><h2 class="detail-h caption">Stars</h2><div class="cap-row" style="color:var(--ink-secondary)">${stars}<kbd>1</kbd><span class="caption">to</span><kbd>5</kbd></div></section>`}
    <dl class="facts"><div><dt class="caption">Score</dt><dd class="code">${scene.score}</dd></div><div><dt class="caption">Rank in its group</dt><dd class="code">${scene.rank}</dd></div></dl>
    ${reasonsSection(st, scene)}
    ${st.opt === 'B' && !st.phone ? sectionB(st, scene) : ''}
    ${st.opt === 'C' ? sectionC(st, scene) : ''}
    <section><h2 class="detail-h caption">Signals</h2><dl class="facts">${scene.signals.map(([k, v]) => `<div><dt>${k}</dt><dd class="code">${v}</dd></div>`).join('')}</dl></section>
    <section><h2 class="detail-h caption">Files</h2><ul class="files">${scene.files.map(([f, k]) => `<li><span class="code">${f}</span><span class="caption">${k}</span></li>`).join('')}</ul></section>
    <div class="detail-actions"><button class="btn btn-secondary label" type="button">Keep shot<kbd>P</kbd></button><button class="btn btn-secondary label" type="button" disabled>Clear keep<kbd>U</kbd></button><button class="btn btn-secondary label" type="button" disabled>Clear stars<kbd>0</kbd></button><button class="btn btn-secondary label" type="button" aria-disabled="true">Edit shot<kbd>⇧E</kbd></button></div>
  </aside>
</div>
<div class="touch"><button class="btn btn-secondary label" type="button">Keep shot</button><button class="btn btn-secondary label" type="button" aria-disabled="true">Edit shot</button></div>`
  }

  /* The first step of a flow: the sheet, with the shot that has the reasons focused. */
  function sheet() {
    const tile = (no, file, score, rank, reasons, shift, focused, pick) => `
      <article class="shot${focused ? ' is-focused' : ''}"><div class="shot-photo"><div class="photo"><svg viewBox="0 0 300 200" preserveAspectRatio="none" aria-hidden="true"><use href="#co-snow" transform="translate(${shift} 0)"/></svg></div>${pick ? '<span class="tag tag-pick label-small" style="top:8px;bottom:auto">Pick</span>' : ''}<span class="tag code-small">RAW+JPG</span></div>
      <div class="cap"><div class="cap-row"><span class="shot-id code"><span>${no}</span><span class="shot-file">${file}</span></span><span class="score code"><span class="caption">Score</span>${score}</span></div>
      <div class="cap-row"><span class="state caption">${UNDECIDED}Undecided</span><span class="rank caption">${rank}</span></div>${reasons ? `<p class="reasons caption">${reasons}</p>` : ''}</div></article>`
    return `<div class="co-sheet"><div class="group"><div class="group-head"><h3 class="title-3">Group 9</h3><span class="group-meta caption">Burst · 5 shots · 16:41</span></div>
      ${tile(33, 'DSCF4138', 74, '1 of 5', '', -38, false, true)}${tile(34, 'DSCF4139', 58, '3 of 5', 'Subject cut off · Flat depth', 0, true, false)}</div></div>`
  }

  // ---- Behaviour -----------------------------------------------------------------------------
  const autoLayers = (photo) => new Set(SCENES[photo].reasons.map((r) => LAYER_OF[r]).filter(Boolean))

  function press(st, layer) {
    if (st.opt === 'A') { const on = st.layers.has(layer); st.layers = on ? new Set() : new Set([layer]) }
    if (st.opt === 'B') { const s = new Set(st.layers); s.has(layer) ? s.delete(layer) : s.add(layer); st.layers = s; st.auto = false }
    if (st.opt === 'C') st.map = layer
    st.focusReason = null
  }
  function move(st, by) {
    const i = ORDER.indexOf(st.photo)
    st.photo = ORDER[(i + by + ORDER.length) % ORDER.length]
    // A keeps the layer on from shot to shot. B opens each shot with its own reasons' layers.
    if (st.opt === 'B') { st.layers = autoLayers(st.photo); st.auto = true }
  }

  function mount(host, cfg) {
    const st = {
      opt: cfg.opt, photo: cfg.photo || 'night', phone: !!cfg.phone, focusReason: cfg.focusReason || null,
      layers: new Set(cfg.layers || []), map: cfg.map || 'objects', auto: !!cfg.auto, step: cfg.step || 'detail',
    }
    if (st.opt === 'B' && cfg.auto) st.layers = autoLayers(st.photo)
    const dev = document.createElement('div')
    dev.className = `co-device${st.phone ? ' is-phone' : ''}`
    dev.tabIndex = 0
    dev.setAttribute('role', 'region')
    dev.setAttribute('aria-label', `Option ${st.opt}, ${st.phone ? 'phone' : 'desktop'}, live: O, M and D switch the layers, H and L the shot`)
    dev.style.width = `${cfg.w || (st.phone ? 390 : 1000)}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    const draw = () => {
      const top = dev.scrollTop
      dev.innerHTML = st.step === 'sheet' ? sheet() : screen(st)
      dev.scrollTop = top
    }
    draw()
    dev.addEventListener('keydown', (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey || st.step === 'sheet') return
      const k = e.key.toLowerCase()
      const layer = { o: 'objects', m: 'mask', d: 'depth' }[k]
      if (layer && !e.shiftKey) { press(st, layer); draw(); e.preventDefault(); return }
      if (k === 'l' || k === 'arrowright') { move(st, 1); draw(); e.preventDefault() }
      if (k === 'h' || k === 'arrowleft') { move(st, -1); draw(); e.preventDefault() }
    })
    dev.addEventListener('click', (e) => {
      const b = e.target.closest('[data-layer], [data-move]')
      if (!b) return
      if (b.dataset.layer) press(st, b.dataset.layer)
      else move(st, Number(b.dataset.move))
      draw()
      dev.querySelector(b.dataset.layer ? `[data-layer="${b.dataset.layer}"]` : `[data-move="${b.dataset.move}"]`)?.focus({ preventScroll: true })
    })
    host.append(dev)
    if (cfg.scrollTo) requestAnimationFrame(() => { const t = dev.querySelector(cfg.scrollTo); if (t) dev.scrollTop = t.offsetTop - 12 })
    return dev
  }

  /* Scale each .co-fit's device to the fit's width; the device stays live inside. */
  function fit() {
    for (const f of document.querySelectorAll('.co-fit')) {
      const dev = f.querySelector('.co-device')
      if (!dev) continue
      const w = parseFloat(dev.style.width)
      const s = Math.min(1, f.clientWidth / w)
      dev.style.transformOrigin = '0 0'
      dev.style.transform = `scale(${s})`
      f.style.height = `${dev.offsetHeight * s}px`
    }
  }

  function mountAll() {
    if (!document.getElementById('co-photos')) {
      const holder = document.createElement('div')
      holder.id = 'co-photos'
      holder.innerHTML = PHOTOS
      document.body.prepend(holder)
    }
    for (const host of document.querySelectorAll('[data-screen]')) {
      host.innerHTML = ''
      mount(host, JSON.parse(host.dataset.screen))
    }
    fit()
    new ResizeObserver(fit).observe(document.body)
  }

  window.CO = { mount, mountAll, fit, SCENES, PHOTOS }
})()
