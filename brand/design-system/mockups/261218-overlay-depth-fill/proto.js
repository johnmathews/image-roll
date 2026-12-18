/* The shot view with the composition overlay, for the 261218-overlay-depth-fill mockup. Adapted
   from ../261218-composition-overlay/proto.js: the screen is option A as built (a row under the
   photo, one layer at a time, a legend), and two things change.

     Depth (D34 b)    the bands are shaded areas, one hue per band. fill: 'A', 'B' or 'C' picks the
                      option's hues, opacity and edge line (proto.css, .fill-A to .fill-C).
     Objects (D33 a)  a box's tag names only its role: Subject, Supports, Competes. tags: 'a' draws
                      overlapping boxes of one role as one outline with one tag; 'b' draws every box
                      as found, with a tag each; 'today' is the built placement with the class names
                      dropped, for comparison.

   Round 2: John picked B as the default with A as a setting (D36), and 2b (D37); those are the
   defaults here.

   Every screen is live: click it, then O, S and D switch the layers, H and L move to the other
   shot. The two photos are drawn here. No photograph is loaded. The numbers are made up, in the
   shapes GET /api/shots/{id}/overlay returns. */
(() => {
  // ---- Shapes ------------------------------------------------------------------------------
  const PERSON = [[0, 0], [0.09, 0.01], [0.13, 0.06], [0.12, 0.12], [0.07, 0.15], [0.2, 0.19], [0.27, 0.24], [0.3, 0.45], [0.25, 0.47], [0.22, 0.3], [0.2, 0.55], [0.16, 0.99], [0.06, 1], [0.03, 0.6], [-0.03, 0.6], [-0.06, 1], [-0.16, 0.99], [-0.2, 0.55], [-0.22, 0.3], [-0.25, 0.47], [-0.3, 0.45], [-0.27, 0.24], [-0.2, 0.19], [-0.07, 0.15], [-0.12, 0.12], [-0.13, 0.06], [-0.09, 0.01]]
  const DOG = [[0, 0.25], [0.12, 0.08], [0.2, 0.12], [0.24, 0.3], [0.3, 0.35], [0.85, 0.32], [0.95, 0.2], [1, 0.25], [0.93, 0.42], [0.92, 1], [0.82, 1], [0.8, 0.62], [0.4, 0.62], [0.36, 1], [0.26, 1], [0.25, 0.55], [0.14, 0.45], [0.03, 0.42]]
  const n = (v) => +v.toFixed(1)
  const P = (pts) => 'M' + pts.map(([x, y]) => `${n(x)} ${n(y)}`).join(' L') + 'Z'
  const person = (cx, top, h) => P(PERSON.map(([u, v]) => [cx + u * h, top + v * h]))
  const dog = (x, y, w, h) => P(DOG.map(([u, v]) => [x + u * w, y + v * h]))
  const line = (pts) => 'M' + pts.map(([x, y]) => `${x} ${y}`).join(' L')
  // The three bands' areas between the two band lines: far above the first, near below the second.
  const regions = (b1, b2) => ({
    far: `M0 0 L300 0 L${[...b1].reverse().map(([x, y]) => `${x} ${y}`).join(' L')} Z`,
    middle: `${line(b1)} L${[...b2].reverse().map(([x, y]) => `${x} ${y}`).join(' L')} Z`,
    near: `${line(b2)} L300 200 L0 200 Z`,
  })

  // ---- The night street: a dark photo ----------------------------------------------------------
  const nightSubject = person(180, 72, 88)
  const nightBands = [[[0, 92], [50, 90], [100, 95], [150, 92], [200, 89], [250, 93], [300, 91]], [[0, 168], [60, 165], [120, 166], [180, 163], [240, 166], [300, 164]]]

  // ---- The kitchen: a bright photo, the case John met on a real roll -------------------------
  // Three boxes on the subject that overlap (a person, a food processor the detector called a
  // toaster, a bowl), a tea towel cut by the bottom-right corner that supports it (called a chair),
  // and a big bread board the detector does not know, with no box at all.
  const kitchenPerson = 'M128 14 C140 13 147 22 146 32 C146 38 143 42 140 44 L158 50 C166 54 170 62 170 74 L172 96 L158 100 L104 100 L106 74 C106 62 110 53 118 50 L124 44 C120 41 118 36 118 30 C118 21 121 15 128 14 Z'
  const kitchenProcessor = 'M154 70 H184 L182 104 H188 V127 H150 V104 H156 Z'
  const kitchenBowl = 'M163 110 H216 C214 124 204 132 190 132 C176 132 166 124 163 110 Z'
  const kitchenBands = [[[0, 86], [50, 85], [100, 88], [150, 86], [200, 85], [250, 87], [300, 86]], [[0, 149], [75, 148], [150, 150], [225, 148], [300, 149]]]

  const SCENES = {
    night: {
      id: 'df-night', no: 31, file: 'DSCF4136', where: 'Group 8 · Similar · shot 2 of 4', place: '2 of 4',
      score: 71, rank: '2 of 4', formats: 'RAW+JPG', reasons: ['Cluttered'],
      signals: [['Sharpness', 82], ['Exposure', 64], ['Subject sharpness', 77], ['Placement', 74], ['Clutter', 38], ['Depth', 69], ['Aesthetics', 66]],
      files: [['DSCF4136.RAF', 'RAW · 36.9 MB'], ['DSCF4136.JPG', 'JPG · 12.1 MB']],
      subject: [nightSubject],
      objects: [
        { role: 'subject', box: [153, 72, 207, 160] },
        { role: 'supports', box: [197, 138, 233, 162] },
        { role: 'competes', box: [14, 94, 80, 161] },
        { role: 'competes', box: [228, 108, 296, 152] },
      ],
      bands: nightBands,
      depth: [{ band: 'far', name: 'Background', share: 46, top: 0 }, { band: 'middle', name: 'Middle', share: 37, top: 91, subject: true }, { band: 'near', name: 'Foreground', share: 17, top: 164 }],
      objectsNote: '2 objects compete with the subject.',
      depthNote: 'The subject is in the middle band.',
    },
    kitchen: {
      id: 'df-kitchen', no: 52, file: 'DSCF4211', where: 'Group 14 · Similar · shot 1 of 3', place: '1 of 3',
      score: 64, rank: '1 of 3', formats: 'RAW+JPG', reasons: ['Subject in a softer layer'],
      signals: [['Sharpness', 79], ['Exposure', 81], ['Subject sharpness', 58], ['Placement', 66], ['Clutter', 61], ['Depth', 44], ['Aesthetics', 59]],
      files: [['DSCF4211.RAF', 'RAW · 35.2 MB'], ['DSCF4211.JPG', 'JPG · 11.4 MB']],
      subject: [kitchenPerson, kitchenProcessor, kitchenBowl],
      objects: [
        { role: 'subject', box: [104, 13, 172, 101] },
        { role: 'subject', box: [149, 68, 189, 128] },
        { role: 'subject', box: [162, 106, 217, 133] },
        { role: 'supports', box: [249, 146, 300, 200] },
      ],
      bands: kitchenBands,
      depth: [{ band: 'far', name: 'Background', share: 38, top: 0 }, { band: 'middle', name: 'Middle', share: 36, top: 86, subject: true }, { band: 'near', name: 'Foreground', share: 26, top: 149 }],
      objectsNote: 'Nothing competes with the subject.',
      depthNote: 'The subject is in the middle band, softer than the foreground.',
    },
  }
  const ORDER = ['night', 'kitchen']

  const tiles = (() => {
    let d = ''
    for (let y = 40; y < 96; y += 7) d += `M0 ${y}H300`
    for (let r = 0, y = 40; y < 96; y += 7, r += 1) for (let x = (r % 2) * 9; x < 300; x += 18) d += `M${x} ${y}v7`
    return d
  })()

  const PHOTOS = `<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>
<linearGradient id="dn-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#06080e"/><stop offset="1" stop-color="#1a2030"/></linearGradient>
<linearGradient id="dn-ground" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1d1b20"/><stop offset="1" stop-color="#2e2824"/></linearGradient>
<radialGradient id="dn-glow"><stop offset="0" stop-color="#ffd9a0" stop-opacity=".95"/><stop offset=".25" stop-color="#f2b866" stop-opacity=".45"/><stop offset="1" stop-color="#f2b866" stop-opacity="0"/></radialGradient>
<linearGradient id="dn-coat" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#46392f"/><stop offset="1" stop-color="#9c7b5c"/></linearGradient>
<linearGradient id="dk-wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f4f4f1"/><stop offset="1" stop-color="#e6e7e3"/></linearGradient>
<linearGradient id="dk-glass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#e3eef4"/></linearGradient>
<linearGradient id="dk-counter" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#dcd9d2"/><stop offset="1" stop-color="#c9c4ba"/></linearGradient>
<linearGradient id="dk-steel" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#9aa1a6"/><stop offset=".45" stop-color="#d9dde0"/><stop offset="1" stop-color="#8e959a"/></linearGradient>
<linearGradient id="dk-wood" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#c99863"/><stop offset="1" stop-color="#a8774a"/></linearGradient>
<filter id="dk-soft" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation=".7"/></filter>
</defs>
<symbol id="df-night" viewBox="0 0 300 200">
<rect width="300" height="200" fill="url(#dn-sky)"/>
<path d="M0 93V44h22v-10h26v22h18V30h34v16h20V22h30v28h24V38h40v18h30V28h36v65Z" fill="#0f121a"/>
<g fill="#e0a95c" opacity=".7"><rect x="8" y="52" width="3" height="4"/><rect x="30" y="42" width="3" height="4"/><rect x="36" y="60" width="3" height="4"/><rect x="74" y="38" width="3" height="4"/><rect x="88" y="50" width="3" height="4"/><rect x="146" y="30" width="3" height="4"/><rect x="160" y="44" width="3" height="4"/><rect x="204" y="46" width="3" height="4"/><rect x="218" y="62" width="3" height="4"/><rect x="246" y="36" width="3" height="4"/><rect x="280" y="40" width="3" height="4"/><rect x="288" y="58" width="3" height="4"/></g>
<rect y="91" width="300" height="109" fill="url(#dn-ground)"/>
<path d="M0 152 L122 108 M300 162 L200 110" stroke="#3b342e" stroke-width="1.2" fill="none"/>
<path d="M150 200 L162 112" stroke="#4d4239" stroke-width="2" stroke-dasharray="9 8" fill="none"/>
<ellipse cx="122" cy="178" rx="9" ry="20" fill="#f2b866" opacity=".12"/>
<path d="M122 120V40" stroke="#2c2b30" stroke-width="2"/><circle cx="122" cy="40" r="28" fill="url(#dn-glow)"/><circle cx="122" cy="40" r="2.6" fill="#fff1d6"/>
<path d="M262 104V62" stroke="#25242a" stroke-width="1.4"/><circle cx="262" cy="62" r="16" fill="url(#dn-glow)"/><circle cx="262" cy="62" r="1.6" fill="#fff1d6"/>
<g stroke="#6a625c" stroke-width="2.2" fill="none"><circle cx="30" cy="147" r="13"/><circle cx="64" cy="147" r="13"/><path d="M30 147 L44 124 L64 147 M44 124 L58 122 L64 147 M40 118 H48 M56 116 L58 122"/></g>
<circle cx="48" cy="101" r="5.5" fill="#4f4640"/><path d="M43 107 L56 109 L54 124 L44 124Z" fill="#4f4640"/><path d="M54 111 L59 119 M46 124 L42 140 M52 124 L56 138" stroke="#4f4640" stroke-width="3" stroke-linecap="round"/>
<circle cx="233" cy="133" r="14" fill="url(#dn-glow)" opacity=".7"/>
<path d="M230 144v-14q2-8 10-10l10-8h26l10 8q8 2 8 10v14Z" fill="#2a2d35"/><path d="M252 114h22l7 7h-36Z" fill="#14161b"/>
<circle cx="242" cy="146" r="6" fill="#0c0d10"/><circle cx="284" cy="146" r="6" fill="#0c0d10"/><circle cx="233" cy="133" r="2.4" fill="#fff4d6"/>
<path d="${nightSubject}" fill="url(#dn-coat)"/><circle cx="181" cy="79" r="7.5" fill="#c99a76"/>
<path d="${dog(197, 138, 36, 24)}" fill="#7c5f43"/>
</symbol>
<symbol id="df-kitchen" viewBox="0 0 300 200">
<rect width="300" height="100" fill="url(#dk-wall)"/>
<path d="${tiles}" stroke="#d9dbd6" stroke-width=".6" fill="none"/>
<rect x="206" y="6" width="82" height="66" rx="1" fill="#d6d6cf"/><rect x="209" y="9" width="76" height="60" fill="url(#dk-glass)"/><path d="M247 9V69M209 39H285" stroke="#d6d6cf" stroke-width="2.4"/>
<path d="M214 60 q10 -14 22 -6 q10 -12 26 -4 q10 -6 20 2 V69 H214Z" fill="#cfe0d6" opacity=".55"/>
<rect x="8" y="32" width="84" height="3" fill="#b98f63"/><rect x="14" y="18" width="12" height="14" rx="2" fill="#d8d2c4"/><rect x="30" y="22" width="10" height="10" rx="2" fill="#b8c5cb"/><rect x="44" y="16" width="14" height="16" rx="2" fill="#e2ddd0"/><rect x="62" y="20" width="10" height="12" rx="2" fill="#c7b9a3"/>
<path d="M0 96 H300 V150 H0Z" fill="url(#dk-counter)"/><path d="M0 96 H300" stroke="#bdb8ae" stroke-width="1.2"/>
<rect y="147" width="300" height="5" fill="#bab4a8"/>
<rect y="152" width="300" height="48" fill="#f1efea"/><path d="M75 152V200M150 152V200M225 152V200" stroke="#dcd7ce" stroke-width="1.2"/>
<g fill="#9a958d"><rect x="64" y="160" width="6" height="2" rx="1"/><rect x="80" y="160" width="6" height="2" rx="1"/><rect x="139" y="160" width="6" height="2" rx="1"/><rect x="155" y="160" width="6" height="2" rx="1"/><rect x="214" y="160" width="6" height="2" rx="1"/></g>
<rect x="12" y="104" width="94" height="42" rx="4" fill="url(#dk-wood)"/><rect x="12" y="104" width="94" height="42" rx="4" fill="none" stroke="#94653c" stroke-width="1"/>
<ellipse cx="54" cy="122" rx="28" ry="12" fill="#b0682f"/><path d="M38 116 l6 10 M50 112 l6 12 M62 112 l6 12" stroke="#8a4c20" stroke-width="1.4" stroke-linecap="round"/><path d="M84 132 L102 112" stroke="#8d9296" stroke-width="2.4" stroke-linecap="round"/>
<g filter="url(#dk-soft)">
<path d="${kitchenPerson}" fill="#2f3b52"/><circle cx="132" cy="29" r="11" fill="#d9b08f"/><path d="M121 26 q1 -13 12 -13 q11 0 11 12 q-4 -6 -11 -6 q-7 0 -12 7Z" fill="#3a2a20"/>
<path d="M164 94 l6 -2 l3 6 l-6 3Z M104 98 l-4 -4 l6 -4Z" fill="#d9b08f"/>
<path d="${kitchenProcessor}" fill="#eceeec"/><path d="M156 72 H182 L180 102 H158Z" fill="#c9d6dc" opacity=".9"/><rect x="171" y="62" width="7" height="10" fill="#dfe6e9"/><circle cx="169" cy="116" r="3" fill="#9aa1a6"/>
<path d="${kitchenBowl}" fill="url(#dk-steel)"/><ellipse cx="189.5" cy="110" rx="26.5" ry="3" fill="#e6e9eb"/>
</g>
<path d="M249 146 H300 V200 H251 Z" fill="#ece6d8"/><path d="M249 146 H300 V151 H249Z" fill="#dcd4c2"/><path d="M250 160 H300 M250 166 H300 M251 186 H300" stroke="#6f86a3" stroke-width="2.2"/>
</symbol>
<filter id="df-deutan" color-interpolation-filters="linearRGB"><feColorMatrix type="matrix" values="0.367322 0.860646 -0.227968 0 0 0.280085 0.672501 0.047413 0 0 -0.011820 0.042940 0.968881 0 0 0 0 0 1 0"/></filter>
<filter id="df-protan" color-interpolation-filters="linearRGB"><feColorMatrix type="matrix" values="0.152286 1.052583 -0.204868 0 0 0.114503 0.786281 0.099216 0 0 -0.003882 -0.048116 1.051998 0 0 0 0 0 1 0"/></filter>
</svg>`

  // ---- Words ---------------------------------------------------------------------------------
  const LAYERS = {
    objects: { key: 'O', name: 'Objects' },
    mask: { key: 'S', name: 'Subject mask' },
    depth: { key: 'D', name: 'Depth' },
  }
  const KEY_LAYER = { o: 'objects', s: 'mask', d: 'depth' }
  const LAYER_OF = { 'Cluttered': 'objects', 'Subject cut off': 'mask', 'Flat depth': 'depth', 'Subject in a softer layer': 'depth' }
  const ROLE_WORD = { subject: 'Subject', supports: 'Supports', competes: 'Competes' }
  const NO_VERDICT = 'The overlay explains the score. It keeps and skips nothing.'
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')

  // ---- Objects: clusters and outlines --------------------------------------------------------
  const overlaps = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]
  /* Boxes of one role that overlap, directly or through another, as one cluster. */
  function clusters(objects) {
    const out = []
    for (const o of objects) {
      const hit = out.filter((c) => c.role === o.role && c.boxes.some((b) => overlaps(b, o.box)))
      const merged = { role: o.role, boxes: [o.box, ...hit.flatMap((c) => c.boxes)] }
      for (const c of hit) out.splice(out.indexOf(c), 1)
      out.push(merged)
    }
    return out.map((c) => ({ ...c, box: [Math.min(...c.boxes.map((b) => b[0])), Math.min(...c.boxes.map((b) => b[1])), Math.max(...c.boxes.map((b) => b[2])), Math.max(...c.boxes.map((b) => b[3]))] }))
  }
  /* The outline of a union of boxes: every cell edge with the union on one side only. */
  function unionPath(boxes) {
    const xs = [...new Set(boxes.flatMap((b) => [b[0], b[2]]))].sort((a, b) => a - b)
    const ys = [...new Set(boxes.flatMap((b) => [b[1], b[3]]))].sort((a, b) => a - b)
    const inside = (x, y) => boxes.some((b) => x > b[0] && x < b[2] && y > b[1] && y < b[3])
    let d = ''
    for (let i = 0; i < xs.length; i += 1) {
      for (let j = 0; j < ys.length - 1; j += 1) {
        const y = (ys[j] + ys[j + 1]) / 2
        if (inside(xs[i] - 0.01, y) !== inside(xs[i] + 0.01, y)) d += `M${xs[i]} ${ys[j]}V${ys[j + 1]}`
      }
    }
    for (let j = 0; j < ys.length; j += 1) {
      for (let i = 0; i < xs.length - 1; i += 1) {
        const x = (xs[i] + xs[i + 1]) / 2
        if (inside(x, ys[j] - 0.01) !== inside(x, ys[j] + 0.01)) d += `M${xs[i]} ${ys[j]}H${xs[i + 1]}`
      }
    }
    return d
  }
  const rect = ([x1, y1, x2, y2]) => `M${x1} ${y1} H${x2} V${y2} H${x1} Z`

  // ---- The overlay ---------------------------------------------------------------------------
  let uid = 0
  const twoTone = (d, cls = '') => `<path class="halo ${cls}" d="${d}"/><path class="ink ${cls}" d="${d}"/>`

  function overlay(scene, layer, st) {
    const id = `df${(uid += 1)}`
    const parts = []
    const defs = []
    const tags = []
    const said = []
    if (layer === 'depth') {
      const reg = regions(...scene.bands)
      // Each place takes one hue: the subject's outline joins its band, as the depth map does.
      const subjectBand = scene.depth.find((b) => b.subject).band
      parts.push(`<g class="bands"><path class="band-far" d="${reg.far}"/><path class="band-middle" d="${reg.middle}"/><path class="band-near" d="${reg.near}"/>${scene.subject.map((d) => `<path class="band-${subjectBand}" d="${d}"/>`).join('')}</g>`)
      // The edge between bands: the two band lines, cut where the subject stands, and the
      // subject's outline where it rises into the background.
      defs.push(`<clipPath id="${id}-far"><path d="${reg.far}"/></clipPath>`)
      defs.push(`<mask id="${id}-ns" maskUnits="userSpaceOnUse" x="-20" y="-20" width="340" height="240"><rect x="-20" y="-20" width="340" height="240" fill="#fff"/><path d="${scene.subject.join(' ')}" class="cut"/></mask>`)
      parts.push(`<g mask="url(#${id}-ns)">${scene.bands.map((b) => twoTone(line(b), 'is-band')).join('')}</g>`)
      // Drawn twice as wide and cut by the subject, so only the outer half shows: one outline
      // round shapes that overlap.
      parts.push(`<g clip-path="url(#${id}-far)"><g mask="url(#${id}-ns)">${twoTone(scene.subject.join(' '), 'is-band is-outer')}</g></g>`)
      for (const b of scene.depth) {
        tags.push({ text: `${b.name} ${b.share}%${b.subject ? ' · subject' : ''}`, chip: b.band, place: 'band', top: b.top })
        said.push(`${b.name}: ${b.share}% of the photo${b.subject ? ', with the subject' : ''}.`)
      }
    }
    if (layer === 'mask') {
      const shapes = scene.subject.join(' ')
      defs.push(`<mask id="${id}-m" maskUnits="userSpaceOnUse" x="-20" y="-20" width="340" height="240"><rect x="-20" y="-20" width="340" height="240" fill="#fff"/><path d="${shapes}" class="cut"/></mask>`)
      parts.push(`<g mask="url(#${id}-m)">${twoTone(shapes, 'is-mask')}</g>`)
      const box = clusters(scene.objects.filter((o) => o.role === 'subject'))[0].box
      tags.push({ text: 'Subject', place: 'object', box })
      said.push('The subject mask. It meets no edge.')
    }
    if (layer === 'objects') {
      const mode = st.tags
      const groups = mode === 'a' ? clusters(scene.objects) : scene.objects.map((o) => ({ role: o.role, box: o.box, boxes: [o.box] }))
      for (const g of groups) {
        // As built, a supporting box was solid like the subject's.
        const cls = mode === 'today' && g.role === 'supports' ? 'is-subject' : `is-${g.role}`
        parts.push(twoTone(g.boxes.length > 1 ? unionPath(g.boxes) : rect(g.box), cls))
        tags.push({ text: ROLE_WORD[g.role], place: mode === 'today' ? `today-${g.role}` : 'object', box: g.box })
      }
      const counts = {}
      for (const o of scene.objects) counts[o.role] = (counts[o.role] || 0) + 1
      for (const [role, k] of Object.entries(counts)) said.push(`${ROLE_WORD[role]}: ${k} ${k > 1 ? 'boxes' : 'box'}.`)
    }
    const svg = `<svg class="ov" viewBox="0 0 300 200" preserveAspectRatio="none" aria-hidden="true" focusable="false"><defs>${defs.join('')}</defs>${parts.join('')}</svg>`
    const tagHtml = tags.map((t) => `<span class="tag code-small" data-place="${t.place}"${t.box ? ` data-box="${t.box.join(',')}"` : ''}${t.top !== undefined ? ` data-top="${t.top}"` : ''}>${t.chip ? `<i class="chip chip-${t.chip}"></i>` : ''}${esc(t.text)}</span>`).join('')
    const sr = said.length ? `<ul class="sr-only">${said.map((s) => `<li>${esc(s)}</li>`).join('')}</ul>` : ''
    return `${svg}<div class="ov-tags" aria-hidden="true">${tagHtml}</div>${sr}`
  }

  /* Tags are placed once the figure is laid out, in its own pixels. A tag never leaves the photo
     and never covers another tag or the formats tag: it tries its places in order and takes the
     first that is free. 'today-*' is the built rule, which does neither. */
  function placeTags(fig) {
    const W = fig.clientWidth
    const H = fig.clientHeight
    const G = 4
    const taken = []
    const fmt = fig.querySelector(':scope > .tag')
    if (fmt) taken.push({ x: fmt.offsetLeft, y: fmt.offsetTop, w: fmt.offsetWidth, h: fmt.offsetHeight })
    const hits = (r) => taken.some((t) => r.x < t.x + t.w + 2 && t.x < r.x + r.w + 2 && r.y < t.y + t.h + 2 && t.y < r.y + r.h + 2)
    const inPhoto = (r) => r.x >= G - 0.5 && r.y >= G - 0.5 && r.x + r.w <= W - G + 0.5 && r.y + r.h <= H - G + 0.5
    const clampX = (x, w) => Math.min(Math.max(x, G), W - G - w)
    for (const t of fig.querySelectorAll('.ov-tags .tag')) {
      const w = t.offsetWidth
      const h = t.offsetHeight
      let pos
      if (t.dataset.place === 'band') {
        const top = (Number(t.dataset.top) / 200) * H
        const x = W - G - 2 - w
        let y = Math.min(top + G, H - G - h)
        while (hits({ x, y, w, h }) && y + h < H - G) y += h + 2
        pos = { x, y }
      } else {
        const [x1, y1, x2, y2] = t.dataset.box.split(',').map(Number)
        const bx1 = (x1 / 300) * W; const bx2 = (x2 / 300) * W
        const by1 = (y1 / 200) * H; const by2 = (y2 / 200) * H
        if (t.dataset.place.startsWith('today')) {
          // As built: from the left at the box's left, or from the right once it starts past the
          // middle; above the box, a supporting object's below it; nothing moves for another tag.
          const x = x1 / 300 > 0.5 ? bx2 - w : bx1
          const y = t.dataset.place === 'today-supports' ? Math.min(by2 + G, H - h - G) : (y1 / 200 < 0.08 ? by1 + G : by1 - h - G)
          pos = { x, y }
        } else {
          // Across: from the box's left edge, or ending at its right edge when it would run off.
          const outside = bx1 + w > W - G ? bx2 - w : bx1
          const inside = bx1 + G + w > W - G ? bx2 - G - w : bx1 + G
          const tries = [
            { x: clampX(outside, w), y: by1 - h - G },      // above the box
            { x: clampX(inside, w), y: by1 + G },           // inside, at its top
            { x: clampX(outside, w), y: by2 + G },          // below the box
            { x: clampX(inside, w), y: by2 - h - G },       // inside, at its bottom
          ]
          pos = tries.find((p) => inPhoto({ ...p, w, h }) && !hits({ ...p, w, h }))
          if (!pos) {
            pos = { x: clampX(inside, w), y: Math.max(G, by1 + G) }
            while (hits({ ...pos, w, h }) && pos.y + h < H - G) pos.y += h + 2
          }
        }
      }
      t.style.transform = `translate(${Math.round(pos.x)}px, ${Math.round(pos.y)}px)`
      taken.push({ x: pos.x, y: pos.y, w, h })
    }
  }

  const sample = (cls) => `<svg class="sample" viewBox="0 0 28 10" aria-hidden="true"><path class="halo ${cls}" d="M2 5 H26"/><path class="ink ${cls}" d="M2 5 H26"/></svg>`

  function legend(scene, layer, st) {
    const item = (mark, words) => `<li>${mark}<span>${words}</span></li>`
    let body = ''
    let notes = []
    if (layer === 'objects') {
      const has = new Set(scene.objects.map((o) => o.role))
      body = item(sample('is-subject'), 'Subject') +
        (has.has('supports') ? item(sample(st.tags === 'today' ? 'is-subject' : 'is-supports'), 'Supports the subject') : '') +
        (has.has('competes') ? item(sample('is-competes'), 'Competes with the subject') : '')
      const subjects = scene.objects.filter((o) => o.role === 'subject').length
      if (subjects > 1) notes.push(st.tags === 'a' ? `${subjects} boxes overlap on the subject, drawn as one outline.` : `${subjects} boxes mark the subject.`)
      notes.push(scene.objectsNote)
      notes.push('Only what the detector knows has a box.')
    } else if (layer === 'mask') {
      body = item(sample(''), 'The subject, as the analysis sees it')
      notes.push('The subject meets no edge.')
    } else {
      body = scene.depth.map((b) => item(`<i class="chip chip-${b.band}"></i>`, `${b.name} <span class="code">${b.share}%</span>${b.subject ? ', with the subject' : ''}`)).join('')
      notes.push(scene.depthNote)
      // Round 2 (D36): the colours are a setting of this browser, so the legend names them.
      notes.push(`Colours: ${st.fill === 'A' ? 'pale to deep' : 'three hues'}. Change them in Settings.`)
    }
    return `<div class="legend caption"><p class="legend-h">${LAYERS[layer].name}</p><ul class="${layer === 'depth' ? 'bands-list' : ''}">${body}</ul>${notes.map((t) => `<p class="note">${esc(t)}</p>`).join('')}</div>`
  }

  // ---- The screen ----------------------------------------------------------------------------
  const STAR = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true" focusable="false"><path d="M6 0.8L7.4 4.5 11.4 4.7 8.3 7.2 9.4 11.1 6 8.9 2.6 11.1 3.7 7.2 0.6 4.7 4.6 4.5Z" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/></svg>'
  const UNDECIDED = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>'

  function figure(st, scene) {
    const on = st.layer ? overlay(scene, st.layer, st) : ''
    const vision = st.cvd ? ` style="filter:url(#df-${st.cvd})"` : ''
    return `<figure class="detail-photo"${vision}><div class="photo"><svg viewBox="0 0 300 200" preserveAspectRatio="none" role="img" aria-label="Shot ${scene.no}, ${scene.file}"><use href="#${scene.id}"/></svg></div>${on}<span class="tag code-small">${scene.formats}</span></figure>`
  }

  function screen(st) {
    const scene = SCENES[st.photo]
    if (st.photoOnly) return figure(st, scene)
    const bar = `<div class="ov-bar" role="group" aria-label="Overlay"><span class="ov-bar-h caption">Overlay</span>${['objects', 'mask', 'depth'].map((l) => `<button class="btn btn-quiet label" type="button" aria-pressed="${st.layer === l}" data-layer="${l}">${LAYERS[l].name}<kbd class="kbd-desk">${LAYERS[l].key}</kbd></button>`).join('')}</div>
      ${st.layer ? `<div class="ov-legend">${legend(scene, st.layer, st)}<p class="caption ov-why" style="margin-top:var(--space-1)">${NO_VERDICT}</p></div>` : '<div style="height:var(--space-8)"></div>'}`
    const reasons = scene.reasons.map((r) => {
      const layer = LAYER_OF[r]
      if (!layer) return `<li class="reason-plain">${esc(r)}</li>`
      const on = st.layer === layer
      return `<li><button class="btn btn-quiet reason-btn" type="button" aria-pressed="${on}" data-layer="${layer}">${esc(r)}<span class="then caption">${on ? 'Hide' : 'Show'}</span><kbd class="kbd-desk">${LAYERS[layer].key}</kbd></button></li>`
    })
    const stars = [1, 2, 3, 4, 5].map((k) => `<button class="btn btn-quiet" type="button" style="width:28px;padding:0" aria-label="${k} star${k > 1 ? 's' : ''}">${STAR}</button>`).join('')
    return `
<header class="detail-head"><button class="btn btn-quiet label" type="button">Back to contact sheet<kbd class="kbd-desk">Esc</kbd></button><p class="detail-where caption">${scene.where}</p></header>
<div class="detail-body">
  <div class="detail-main">
    ${figure(st, scene)}
    ${bar}
    <div class="shot-nav"><button class="btn btn-secondary label" type="button" data-move="-1">Previous shot</button><span class="shot-nav-where caption">${scene.place}</span><button class="btn btn-secondary label" type="button" data-move="1">Next shot</button></div>
  </div>
  <aside class="detail-side" aria-label="About this shot">
    <div class="detail-title"><h1 class="title-1"><span class="shot-no">${scene.no}</span>${scene.file}</h1><div class="cap-row"><span class="state caption">${UNDECIDED}Undecided</span></div></div>
    ${st.phone ? '' : `<section><h2 class="detail-h caption">Stars</h2><div class="cap-row" style="color:var(--ink-secondary)">${stars}<kbd>1</kbd><span class="caption">to</span><kbd>5</kbd></div></section>`}
    <dl class="facts"><div><dt class="caption">Score</dt><dd class="code">${scene.score}</dd></div><div><dt class="caption">Rank in its group</dt><dd class="code">${scene.rank}</dd></div></dl>
    <section><h2 class="detail-h caption">Reasons</h2><ul class="reasons-list">${reasons.join('')}</ul></section>
    <section><h2 class="detail-h caption">Signals</h2><dl class="facts">${scene.signals.map(([k, v]) => `<div><dt>${k}</dt><dd class="code">${v}</dd></div>`).join('')}</dl></section>
    <section><h2 class="detail-h caption">Files</h2><ul class="files">${scene.files.map(([f, k]) => `<li><span class="code">${f}</span><span class="caption">${k}</span></li>`).join('')}</ul></section>
    <div class="detail-actions"><button class="btn btn-secondary label" type="button">Keep shot<kbd>P</kbd></button><button class="btn btn-secondary label" type="button" disabled>Clear keep<kbd>U</kbd></button><button class="btn btn-secondary label" type="button" disabled>Clear stars<kbd>0</kbd></button><button class="btn btn-secondary label" type="button" aria-disabled="true">Edit shot<kbd>⇧E</kbd></button></div>
  </aside>
</div>
<div class="touch"><button class="btn btn-secondary label" type="button">Keep shot</button><button class="btn btn-secondary label" type="button" aria-disabled="true">Edit shot</button></div>`
  }

  // ---- Behaviour -----------------------------------------------------------------------------
  /* O, S or D shows its layer from any other; the same key again hides it (built rule, W17 keys). */
  function press(st, layer) { st.layer = st.layer === layer ? null : layer }
  function move(st, by) {
    const i = ORDER.indexOf(st.photo)
    st.photo = ORDER[(i + by + ORDER.length) % ORDER.length]
  }

  function mount(host, cfg) {
    const st = {
      fill: cfg.fill || 'B', tags: cfg.tags || 'b', photo: cfg.photo || 'night', phone: !!cfg.phone,
      layer: cfg.layer === undefined ? 'depth' : cfg.layer, cvd: cfg.cvd || null, photoOnly: !!cfg.photoOnly,
    }
    const dev = document.createElement('div')
    dev.className = `co-device fill-${st.fill}${st.phone ? ' is-phone' : ''}${st.photoOnly ? ' is-photo-only' : ''}`
    dev.tabIndex = 0
    dev.setAttribute('role', 'region')
    dev.setAttribute('aria-label', `Depth option ${st.fill}, tags ${st.tags}, ${st.phone ? 'phone' : 'desktop'}, live: O, S and D switch the layers, H and L the shot`)
    dev.style.width = `${cfg.w || (st.phone ? 390 : 1000)}px`
    if (cfg.h) dev.style.height = `${cfg.h}px`
    const draw = () => {
      const top = dev.scrollTop
      dev.innerHTML = screen(st)
      dev.scrollTop = top
      const fig = dev.querySelector('.detail-photo')
      if (fig) placeTags(fig)
    }
    dev.redraw = draw
    host.append(dev)
    draw()
    dev.addEventListener('keydown', (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return
      const k = e.key.toLowerCase()
      const layer = KEY_LAYER[k]
      if (layer) { press(st, layer); draw(); e.preventDefault(); return }
      if (k === 'l' || k === 'arrowright') { move(st, 1); draw(); e.preventDefault() }
      if (k === 'h' || k === 'arrowleft') { move(st, -1); draw(); e.preventDefault() }
    })
    dev.addEventListener('click', (e) => {
      const b = e.target.closest('[data-layer], [data-move]')
      if (!b) return
      if (b.dataset.layer) press(st, b.dataset.layer)
      else move(st, Number(b.dataset.move))
      draw()
      dev.querySelector(b.dataset.layer ? `.ov-bar [data-layer="${b.dataset.layer}"]` : `[data-move="${b.dataset.move}"]`)?.focus({ preventScroll: true })
    })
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

  function addPhotos() {
    if (document.getElementById('df-photos')) return
    const holder = document.createElement('div')
    holder.id = 'df-photos'
    holder.innerHTML = PHOTOS
    document.body.prepend(holder)
  }

  function mountAll() {
    addPhotos()
    for (const host of document.querySelectorAll('[data-screen]')) {
      host.innerHTML = ''
      mount(host, JSON.parse(host.dataset.screen))
    }
    fit()
    new ResizeObserver(fit).observe(document.body)
    // Tag widths change when the fonts arrive: place them again.
    document.fonts?.ready.then(() => { for (const d of document.querySelectorAll('.co-device')) d.redraw?.(); fit() })
  }

  window.DF = { mount, mountAll, fit, addPhotos, SCENES }
})()
