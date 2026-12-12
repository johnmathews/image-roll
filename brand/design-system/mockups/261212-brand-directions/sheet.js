// Which brand direction? Round 2. One contact sheet in the chosen direction (Safelight, with the
// grease-pencil loop and cross), drawn into every [data-sheet] element. The open question is the
// voice, so the copy lives in VOICE below and a switch redraws the sheets in each option's words.
// Tokens are in directions.css, styles in sheet.css.
//
// The photos are procedural stand-ins: small SVG scenes defined once as <symbol>s and reused.
// No photograph, stock image or remote file is loaded.
(() => {
  'use strict'

  let serial = 0
  const uid = (prefix) => `${prefix}${++serial}`
  const f = (n) => Number(n.toFixed(1))

  // ---------- Photo stand-ins (viewBox 300 x 200 unless noted) ----------

  // A portrait by a window. The burst varies position, tilt, eyes and subject sharpness.
  const portrait = ({ dx = 0, dy = 0, tilt = 0, closed = false, soft = 1.05, lift = 0 }) => {
    const k = uid('p')
    const eyes = closed
      ? '<path d="M115.5 78.6 q4 2 8 0 M139 78.6 q4 2 8 0" stroke="#2b1812" stroke-width="1.5" fill="none" stroke-linecap="round" opacity=".75"/>'
      : '<ellipse cx="119.5" cy="77.5" rx="3.3" ry="2" fill="#1a100d" opacity=".85"/><ellipse cx="143" cy="77.5" rx="3.2" ry="2" fill="#1a100d" opacity=".9"/>'
    return `<defs>
      <linearGradient id="${k}a" x1="0" y1="0" x2="1" y2=".25"><stop offset="0" stop-color="#191c23"/><stop offset=".5" stop-color="#3a3331"/><stop offset="1" stop-color="#a67b57"/></linearGradient>
      <radialGradient id="${k}b" cx=".8" cy=".38" r=".9"><stop offset="0" stop-color="#f3caa8"/><stop offset=".42" stop-color="#c68d6a"/><stop offset=".8" stop-color="#734636"/><stop offset="1" stop-color="#4a2c22"/></radialGradient>
      <linearGradient id="${k}c" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#10161f"/><stop offset=".65" stop-color="#2b3d53"/><stop offset="1" stop-color="#587490"/></linearGradient>
      <linearGradient id="${k}f" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#120b08"/><stop offset=".75" stop-color="#22160f"/><stop offset="1" stop-color="#6b4630"/></linearGradient>
      <linearGradient id="${k}g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#1e0f0a" stop-opacity=".5"/><stop offset=".62" stop-color="#1e0f0a" stop-opacity="0"/></linearGradient>
      <filter id="${k}d" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="6"/></filter>
      <filter id="${k}e" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="${soft}"/></filter>
    </defs>
    <rect width="300" height="200" fill="url(#${k}a)"/>
    <g filter="url(#${k}d)">
      <rect x="212" y="-20" width="110" height="172" fill="#ffdca8" opacity=".9"/>
      <rect x="252" y="-20" width="7" height="172" fill="#5a3f2c"/>
      <rect x="212" y="62" width="110" height="6" fill="#5a3f2c"/>
      <circle cx="52" cy="46" r="12" fill="#ffc97f" opacity=".55"/>
      <circle cx="24" cy="92" r="8" fill="#ffb26b" opacity=".45"/>
      <circle cx="88" cy="26" r="7" fill="#ffe1ad" opacity=".5"/>
      <circle cx="70" cy="112" r="5" fill="#ff9d6b" opacity=".4"/>
      <rect x="-10" y="160" width="320" height="60" fill="#120e0c" opacity=".75"/>
    </g>
    <g transform="translate(${dx - 14} ${dy + 14}) rotate(${tilt} 130 160) translate(130 200) scale(1.22) translate(-130 -200)" filter="url(#${k}e)">
      <path d="M40 206 C46 152 82 133 111 126 L149 126 C180 133 212 152 220 206 Z" fill="url(#${k}c)"/>
      <path d="M113 98 L112 131 C121 141 140 141 148 131 L148 98 Z" fill="#8e5d45"/>
      <path d="M113 104 C122 116 140 116 148 104 L148 98 L113 98 Z" fill="#3c2219" opacity=".55"/>
      <path d="M116 127 L130 150 L144 127" fill="none" stroke="#ddd5c9" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>
      <path d="M93 76 C88 36 114 19 134 20 C163 21 177 46 172 80 C172 100 168 113 161 124 L100 121 C95 106 93 92 93 76 Z" fill="url(#${k}f)"/>
      <ellipse cx="132" cy="78" rx="27" ry="34.5" fill="url(#${k}b)"/>
      <ellipse cx="132" cy="78" rx="27" ry="34.5" fill="url(#${k}g)"/>
      <path d="M102 70 C102 38 126 27 144 32 C158 36 166 52 163 66 C151 51 130 46 117 54 C110 58 105 64 102 70 Z" fill="url(#${k}f)"/>
      ${eyes}
      <ellipse cx="119.5" cy="74.5" rx="7" ry="3.4" fill="#2a160f" opacity=".22"/><ellipse cx="143" cy="74.5" rx="7" ry="3.4" fill="#2a160f" opacity=".16"/>
      <ellipse cx="134.5" cy="92" rx="4.2" ry="2.2" fill="#5e3527" opacity=".38"/>
      <path d="M125.5 101 q6.5 2.2 13 0" stroke="#6f3732" stroke-width="2.4" fill="none" stroke-linecap="round" opacity=".6"/>
    </g>
    ${lift ? `<rect width="300" height="200" fill="#fff2dc" opacity="${lift}"/>` : ''}`
  }

  // A lighthouse on a headland at dusk. Variants move the subject, flatten the depth, or
  // swap the lighthouse for a boat (a video poster).
  const coast = ({ lx = 96, size = 1, haze = 0, foreground = true, hy = 118, boat = 0, sunX = 214 }) => {
    const k = uid('c')
    return `<defs>
      <linearGradient id="${k}a" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1d2846"/><stop offset=".45" stop-color="#75587a"/><stop offset=".74" stop-color="#e08e60"/><stop offset="1" stop-color="#f7d096"/></linearGradient>
      <linearGradient id="${k}b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6a7391"/><stop offset=".25" stop-color="#3d4864"/><stop offset="1" stop-color="#111827"/></linearGradient>
      <radialGradient id="${k}c"><stop offset="0" stop-color="#fff1cf" stop-opacity=".95"/><stop offset=".35" stop-color="#ffc98a" stop-opacity=".55"/><stop offset="1" stop-color="#ffb070" stop-opacity="0"/></radialGradient>
      <filter id="${k}d" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="3"/></filter>
    </defs>
    <rect width="300" height="${hy + 1}" fill="url(#${k}a)"/>
    <circle cx="${sunX}" cy="${hy - 6}" r="52" fill="url(#${k}c)"/>
    <circle cx="${sunX}" cy="${hy - 5}" r="6.5" fill="#fff5dc"/>
    <g filter="url(#${k}d)" opacity=".6">
      <ellipse cx="78" cy="38" rx="74" ry="6" fill="#39345a"/>
      <ellipse cx="226" cy="60" rx="62" ry="4.5" fill="#b3627c"/>
      <ellipse cx="140" cy="78" rx="46" ry="3.5" fill="#d98a72"/>
    </g>
    <path d="M300 ${hy} L300 ${hy - 9} C272 ${hy - 15} 250 ${hy - 8} 236 ${hy} Z" fill="#6d6583"/>
    <rect y="${hy}" width="300" height="${200 - hy}" fill="url(#${k}b)"/>
    <g fill="#ffd8a4" opacity=".75">
      <ellipse cx="${sunX}" cy="${hy + 5}" rx="27" ry="1.5"/><ellipse cx="${sunX - 2}" cy="${hy + 13}" rx="19" ry="1.6"/>
      <ellipse cx="${sunX + 2}" cy="${hy + 23}" rx="13" ry="1.7"/><ellipse cx="${sunX - 3}" cy="${hy + 36}" rx="8" ry="1.9"/>
    </g>
    <path d="M-2 ${hy + 8} C28 ${hy - 9} 82 ${hy - 13} 122 ${hy - 3} C150 ${hy + 5} 172 ${hy + 14} 192 ${hy + 24} L-2 ${hy + 34} Z" fill="#222a3d"/>
    ${boat ? `<g transform="translate(${boat} ${hy + 20})"><path d="M-17 0 L17 0 L12 6 L-13 6 Z" fill="#161b28"/><path d="M-1 -2 L-1 -34 L-15 -4 Z" fill="#efe6d8"/><path d="M2 -2 L2 -27 L13 -4 Z" fill="#d6c7b3"/><ellipse cx="0" cy="9" rx="20" ry="1.6" fill="#0c111c" opacity=".7"/></g>` : ''}
    <g transform="translate(${lx} ${hy - 8}) scale(${size})">
      <path d="M-7 1 L-4.6 -44 L4.6 -44 L7 1 Z" fill="#f0e9dd"/>
      <rect x="-5.7" y="-27" width="11.4" height="8.5" fill="#b33a2e"/>
      <path d="M0 1 L0 -44 L4.6 -44 L7 1 Z" fill="#000" opacity=".24"/>
      <rect x="-6.2" y="-50.5" width="12.4" height="6.5" fill="#1d1f29"/>
      <path d="M-5.4 -50.5 L0 -58.5 L5.4 -50.5 Z" fill="#1d1f29"/>
      <circle cx="0" cy="-47.2" r="2.3" fill="#fff0b8"/>
      <path d="M8 -4 h14 v5 h-14 Z" fill="#d9d0c2"/><path d="M7 -4 l8 -5 l8 5 Z" fill="#7a3a31"/>
    </g>
    ${foreground ? `<path d="M0 201 L0 166 C38 149 92 160 142 172 C192 184 252 177 300 158 L300 201 Z" fill="#0c0f17"/>
      <g stroke="#0c0f17" stroke-width="1.6" stroke-linecap="round" fill="none"><path d="M22 160 q-3 -11 2 -17 M30 158 q1 -9 6 -13 M61 157 q-4 -9 -1 -16 M250 172 q-2 -10 4 -17 M262 169 q2 -9 7 -12 M281 163 q-3 -8 1 -14"/></g>` : ''}
    ${haze ? `<rect width="300" height="200" fill="#d8c4bb" opacity="${haze}"/>` : ''}`
  }

  // Low sun on a shop front, one person walking through the light.
  const street = ({ px = 104, blur = 0, busy = false }) => {
    const k = uid('s')
    const person = (x, s = 1, o = 1) => `<g transform="translate(${x} 152) scale(${s})" opacity="${o}">
        <path d="M2 0 L-62 26 L-50 29 L9 3 Z" fill="#17120f" opacity=".42"/>
        <g fill="#141216">
          <circle cx="1" cy="-66" r="6.3"/>
          <path d="M-6.5 -58 C-9.5 -46 -8.5 -34 -6.5 -27 L6.5 -27 C9.5 -36 9.5 -50 5.5 -59 Z"/>
          <path d="M-6.5 -28 L-14 -1 L-8.5 0 L0 -21 L7 -1 L12.5 -2 L6.5 -28 Z"/>
          <path d="M5 -56 L14 -40 L11.5 -38 L3 -50 Z"/><path d="M-7 -55 L-14 -39 L-11.5 -37.5 L-5 -50 Z"/>
          <path d="M8 -42 h9 v12 h-9 Z"/>
        </g>
      </g>`
    return `<defs>
      <linearGradient id="${k}a" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#d7bd98"/><stop offset="1" stop-color="#a78760"/></linearGradient>
      <linearGradient id="${k}b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7b7166"/><stop offset="1" stop-color="#3a342e"/></linearGradient>
      <filter id="${k}c" x="-30%" y="-10%" width="160%" height="120%"><feGaussianBlur stdDeviation="${blur} 0"/></filter>
    </defs>
    <rect width="300" height="152" fill="url(#${k}a)"/>
    <path d="M0 0 L176 0 L92 152 L0 152 Z" fill="#2a241e" opacity=".58"/>
    <rect x="22" y="50" width="84" height="62" fill="#1f2b31"/><rect x="26" y="54" width="36" height="54" fill="#2f4148"/><rect x="66" y="54" width="36" height="54" fill="#2a3a41"/>
    <rect x="190" y="48" width="56" height="104" fill="#1c2729"/><rect x="196" y="56" width="20" height="60" fill="#3c5258" opacity=".8"/><rect x="221" y="56" width="20" height="60" fill="#33464b" opacity=".8"/>
    <path d="M178 34 h80 l9 15 h-98 Z" fill="#a8392b"/>
    <g fill="#e8dcc8" opacity=".9"><path d="M190 34 h10 l1.5 15 h-11 Z"/><path d="M212 34 h10 l2.4 15 h-11 Z"/><path d="M234 34 h10 l3.4 15 h-11 Z"/></g>
    <rect x="262" y="70" width="5" height="82" fill="#3a332c"/><rect x="256" y="62" width="17" height="12" fill="#2d4a66"/>
    <rect y="152" width="300" height="48" fill="url(#${k}b)"/>
    <path d="M0 152 h300 v3 h-300 Z" fill="#cdbfae" opacity=".55"/>
    <path d="M92 152 L300 152 L300 200 L40 200 Z" fill="#e9c896" opacity=".2"/>
    ${busy ? `${person(222, 0.86, 0.95)}${person(244, 0.8, 0.9)}<g transform="translate(150 152)" stroke="#16171b" stroke-width="2" fill="none"><circle cx="-13" cy="-11" r="10.5"/><circle cx="15" cy="-11" r="10.5"/><path d="M-13 -11 L-3 -28 L10 -28 L15 -11 M-3 -28 L3 -11 L-13 -11 M10 -28 L12 -34 h5 M-6 -30 h7"/></g>` : ''}
    <g filter="url(#${k}c)">${person(px)}</g>`
  }

  // Video poster (320 x 180): someone and a dog running along the waterline.
  const beach = () => {
    const k = uid('v')
    return `<defs>
      <linearGradient id="${k}a" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8fb7cf"/><stop offset="1" stop-color="#f3dcc2"/></linearGradient>
      <linearGradient id="${k}b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2c6b84"/><stop offset="1" stop-color="#6fb0b8"/></linearGradient>
      <linearGradient id="${k}c" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c9b294"/><stop offset=".3" stop-color="#a48c70"/><stop offset="1" stop-color="#6f5d4b"/></linearGradient>
    </defs>
    <rect width="320" height="72" fill="url(#${k}a)"/>
    <rect y="70" width="320" height="52" fill="url(#${k}b)"/>
    <g fill="none" stroke="#f4f7f5" stroke-linecap="round">
      <path d="M-4 96 q20 -5 40 0 t40 0 t40 0 t40 0 t40 0 t40 0 t40 0 t40 0 t40 0" stroke-width="2" opacity=".7"/>
      <path d="M-10 108 q26 -7 52 0 t52 0 t52 0 t52 0 t52 0 t52 0 t52 0" stroke-width="3.2" opacity=".85"/>
      <path d="M-6 119 q30 -8 60 -1 t60 0 t60 1 t60 -1 t60 0 t60 0" stroke-width="5" opacity=".95"/>
    </g>
    <rect y="120" width="320" height="60" fill="url(#${k}c)"/>
    <path d="M0 122 q80 10 160 4 t160 2 v14 q-90 8 -170 2 t-150 4 Z" fill="#dfe6e2" opacity=".35"/>
    <g fill="#191613">
      <g transform="translate(118 150)">
        <circle cx="2" cy="-40" r="4.6"/><path d="M-4 -34 C-6 -26 -5 -19 -3 -15 L6 -15 C8 -22 8 -29 5 -35 Z"/>
        <path d="M-3 -16 L-13 -3 L-9 0 L1 -11 L9 -4 L16 -8 L5 -16 Z"/><path d="M5 -33 L15 -27 L14 -24 L3 -29 Z"/><path d="M-4 -32 L-13 -27 L-12 -24 L-2 -28 Z"/>
      </g>
      <g transform="translate(176 152)">
        <path d="M-15 -11 C-9 -15 5 -15 11 -12 L18 -17 L21 -12 L17 -8 L15 -1 L12 -1 L11 -6 L-8 -6 L-12 0 L-15 0 L-13 -7 Z"/><path d="M-15 -11 L-24 -17 L-22 -10 Z"/>
      </g>
    </g>
    <g fill="#f4f7f5" opacity=".8"><circle cx="106" cy="148" r="1.6"/><circle cx="100" cy="143" r="1.1"/><circle cx="164" cy="150" r="1.4"/><circle cx="158" cy="146" r="1"/></g>
    <ellipse cx="124" cy="156" rx="20" ry="2.4" fill="#3c3229" opacity=".5"/><ellipse cx="178" cy="156" rx="18" ry="2" fill="#3c3229" opacity=".5"/>`
  }

  // id -> [width, height, scene]. Every scene gets the shared vignette and grain on top.
  const PHOTOS = {
    'ph-p1': [300, 200, portrait({})],
    'ph-p2': [300, 200, portrait({ dx: 5, dy: 1, tilt: -1.5 })],
    'ph-p3': [300, 200, portrait({ dx: -9, dy: 3, tilt: 2.5, soft: 2.6 })],
    'ph-p4': [300, 200, portrait({ dx: 9, dy: 4, tilt: -3, closed: true })],
    'ph-p5': [300, 200, portrait({ dx: 16, dy: 7, tilt: -5, closed: true, soft: 3, lift: 0.08 })],
    'ph-c1': [300, 200, coast({})],
    'ph-c2': [300, 200, coast({ lx: 104, hy: 112, sunX: 222 })],
    'ph-c3': [300, 200, coast({ lx: 150, size: 0.62, haze: 0.3, foreground: false, hy: 126, sunX: 232 })],
    'ph-c4': [300, 200, coast({ lx: 4, hy: 121, sunX: 190 })],
    'ph-s1': [300, 200, street({ px: 104 })],
    'ph-s2': [300, 200, street({ px: 138, blur: 0.5 })],
    'ph-s3': [300, 200, street({ px: 120, busy: true })],
    'ph-v1': [320, 180, beach()],
    'ph-v2': [320, 180, `<g transform="translate(0 -17) scale(1.0667)">${coast({ lx: -60, boat: 128, hy: 110, sunX: 236 })}</g>`],
  }

  const sprite = () => `<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
    <defs>
      <radialGradient id="ph-vignette" cx=".5" cy=".5" r=".72"><stop offset=".6" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".42"/></radialGradient>
      <filter id="ph-grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="4"/><feColorMatrix type="saturate" values="0"/><feComponentTransfer><feFuncA type="linear" slope="0" intercept=".11"/></feComponentTransfer></filter>
      <filter id="cs-wax" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency=".8" numOctaves="2" seed="9" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="2.4" xChannelSelector="R" yChannelSelector="G"/></filter>
    </defs>
    ${Object.entries(PHOTOS).map(([id, [w, h, scene]]) => `<symbol id="${id}" viewBox="0 0 ${w} ${h}">${scene}<rect width="${w}" height="${h}" fill="url(#ph-vignette)"/><rect width="${w}" height="${h}" filter="url(#ph-grain)"/></symbol>`).join('')}
  </svg>`

  const photo = (id) => {
    const [w, h] = PHOTOS[id]
    return `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true" focusable="false"><use href="#${id}"/></svg>`
  }

  // ---------- Small glyphs (currentColor) ----------
  const ICON = {
    kept: '<svg class="cs-ico" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.4 6.4l2.5 2.5 4.7-5.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    rejected: '<svg class="cs-ico" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    undecided: '<svg class="cs-ico" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>',
    video: '<svg class="cs-ico" viewBox="0 0 12 12" aria-hidden="true"><path d="M3.5 2.4v7.2L9.6 6z" fill="currentColor"/></svg>',
    error: '<svg viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M7 3.8v3.9" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><circle cx="7" cy="10" r="1" fill="currentColor"/></svg>',
  }

  // ---------- Grease-pencil marks ----------
  // A loop drawn round the frame for a kept shot, a cross through a rejected one. Seeded, so
  // every mark is a little different and the page is the same on every load.
  const random = (seed) => () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296
  const through = (p) => {
    let d = `M${f(p[0][0])} ${f(p[0][1])}`
    for (let i = 0; i < p.length - 1; i++) {
      const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c
      d += ` C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`
    }
    return d
  }
  const loop = (seed) => {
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
    return [through(points)]
  }
  const cross = (seed) => {
    const r = random(seed)
    const j = () => (r() - 0.5) * 14
    const stroke = (x1, y1, x2, y2) => through([0, 0.33, 0.66, 1].map((t) => [x1 + (x2 - x1) * t + j() * 0.5, y1 + (y2 - y1) * t + j() * 0.5]))
    return [stroke(30 + j(), 24 + j(), 284 + j(), 190 + j()), stroke(282 + j(), 26 + j(), 34 + j(), 188 + j())]
  }
  const pencil = (state, seed) => {
    const paths = state === 'kept' ? loop(seed) : cross(seed)
    const draw = (cls) => paths.map((d) => `<path class="${cls}" d="${d}"/>`).join('')
    return `<svg class="cs-pencil" data-state="${state}" viewBox="0 0 312 212" preserveAspectRatio="none" aria-hidden="true" focusable="false">${draw('halo')}<g filter="url(#cs-wax)">${draw('lead')}</g></svg>`
  }

  // ---------- The roll ----------
  const ROLL = '2026-12-11_x100vi_01'
  const GROUPS = [
    { no: 7, kind: 'Burst', time: '14:02', shots: [
      { id: 'DSCF4127', frame: 22, photo: 'ph-p2', score: 91, pick: true, state: 'kept', shape: 'RAW+JPG' },
      { id: 'DSCF4128', frame: 23, photo: 'ph-p1', score: 88, state: 'undecided', shape: 'RAW+JPG' },
      { id: 'DSCF4126', frame: 21, photo: 'ph-p3', score: 74, state: 'undecided', shape: 'RAW+JPG', reasons: ['Subject soft'] },
      { id: 'DSCF4129', frame: 24, photo: 'ph-p4', score: 41, state: 'rejected', shape: 'RAW+JPG', reasons: ['Eyes closed'] },
      { id: 'DSCF4130', frame: 25, photo: 'ph-p5', score: 38, state: 'rejected', shape: 'RAW+JPG', reasons: ['Eyes closed', 'Subject soft'] },
    ] },
    { no: 8, kind: 'Similar', time: '14:10', shots: [
      { id: 'DSCF4133', frame: 28, photo: 'ph-c1', score: 86, pick: true, state: 'undecided', shape: 'RAW+JPG', focused: true },
      { id: 'DSCF4132', frame: 27, photo: 'ph-c2', score: 79, state: 'kept', shape: 'RAW+JPG' },
      { id: 'DSCF4134', frame: 29, photo: 'ph-c3', score: 63, state: 'undecided', shape: 'RAW+JPG', reasons: ['Flat depth'] },
      { id: 'DSCF4135', frame: 30, photo: 'ph-c4', score: 55, state: 'rejected', shape: 'RAW+JPG', reasons: ['Subject cut off'] },
    ] },
    { no: 9, kind: 'Similar', time: '14:21', shots: [
      { id: 'DSCF4137', frame: 32, photo: 'ph-s1', score: 84, pick: true, state: 'kept', shape: 'RAW+JPG' },
      { id: 'DSCF4138', frame: 33, photo: 'ph-s2', score: 77, state: 'undecided', shape: 'RAW' },
      { id: 'DSCF4136', frame: 31, photo: 'ph-s3', score: 58, state: 'undecided', shape: 'JPG', reasons: ['Busy background'] },
    ] },
    { video: true, shots: [
      { id: 'DSCF4131', frame: 26, photo: 'ph-v1', video: true, duration: '0:42', shape: 'MOV 4K' },
      { id: 'DSCF4139', frame: 34, photo: 'ph-v2', video: true, duration: '1:15', shape: 'MOV 4K' },
    ] },
  ]
  for (const g of GROUPS) g.shots.forEach((s, i) => { s.rank = i + 1; s.of = g.shots.length })
  // Four marks from the sheet, redrawn larger: a loop and a cross, each over a dark and a light photo.
  const find = (id) => ({ ...GROUPS.flatMap((g) => g.shots).find((s) => s.id === id), focused: false })
  const CLOSEUP = { closeup: true, shots: ['DSCF4127', 'DSCF4137', 'DSCF4129', 'DSCF4135'].map(find) }
  const ROLLS = [
    [ROLL, '48 shots · in review', true],
    ['2026-12-09_iphone_01', 'Analysing 64 of 112 shots'],
    ['2026-12-02_x100vi_02', '36 shots · uploaded'],
    ['2026-11-28_x100vi_01', '81 shots · uploaded'],
  ]
  const two = (n) => String(n).padStart(2, '0')

  // ---------- The open question: what the sheet says, in each option's words ----------
  const VOICE = {
    a: {
      name: 'A. Darkroom words',
      group: (g) => [`Strip ${two(g.no)}`, `${g.kind} · ${g.shots.length} frames · ${g.time}`],
      videos: ['Videos', '2 videos · passed through, not scored'],
      edit: 'Darkroom',
      toast: 'Rejected 3 shots: frames 24, 25 and 30.',
      empty: 'No roll loaded. Plug a card into the server. The roll appears here once every file is copied and checked.',
      error: ['The preview for frame 33 didn’t develop.', 'The original is safe in the inbox.', 'Develop preview again'],
    },
    b: {
      name: 'B. Plain words',
      group: (g) => [`Group ${g.no}`, `${g.kind} · ${g.shots.length} shots · ${g.time}`],
      videos: ['Videos', '2 videos · not scored'],
      edit: 'Edit',
      toast: 'Rejected 3 shots.',
      empty: 'No rolls yet. Plug a card into the server and the roll appears here once the copy is verified.',
      error: ['The preview for DSCF4138 didn’t load.', 'The original is safe in the inbox.', 'Retry preview'],
    },
    c: {
      name: 'C. Darkroom names, plain verbs',
      group: (g) => [`Strip ${two(g.no)}`, `${g.kind} · ${g.shots.length} shots · ${g.time}`],
      videos: ['Videos', '2 videos · not scored'],
      edit: 'Edit',
      toast: 'Rejected 3 shots: frames 24, 25 and 30.',
      empty: 'No rolls yet. Plug a card into the server and the roll appears here once the copy is verified.',
      error: ['The preview for frame 33 didn’t load.', 'The original is safe in the inbox.', 'Retry preview'],
    },
  }
  const STATE = { kept: 'Kept', rejected: 'Rejected', undecided: 'Undecided' }

  // ---------- Drawing ----------
  const shot = (s) => {
    const state = s.video ? 'video' : s.state
    const overlay = []
    // The pencil goes on first, so the Pick tag and the format tag stay readable on top of it.
    if (!s.video && s.state !== 'undecided') overlay.push(pencil(s.state, s.frame * 97))
    if (s.pick) overlay.push('<span class="cs-chip cs-pick">Pick</span>')
    overlay.push(`<span class="cs-chip cs-shape">${s.shape}</span>`)
    if (s.video) overlay.push(`<span class="cs-chip cs-play">${ICON.video}</span>`, `<span class="cs-chip cs-dur">${s.duration}</span>`)
    const second = s.video
      ? `<span class="cs-state" data-state="video">Video</span><span class="cs-rank">Not scored</span>`
      : `<span class="cs-state" data-state="${s.state}">${ICON[s.state]}${STATE[s.state]}</span><span class="cs-rank">${s.rank} of ${s.of}</span>`
    return `<article class="cs-shot${s.focused ? ' is-focused' : ''}" data-state="${state}">
      <div class="cs-frame"><div class="cs-photo">${photo(s.photo)}</div>${overlay.join('')}</div>
      <div class="cs-cap">
        <div class="cs-cap-row"><span class="cs-id"><span class="cs-fno">${s.frame}</span><span class="cs-id-file">${s.id}</span></span>${s.video ? `<span class="cs-score">${s.duration}</span>` : `<span class="cs-score"><span>Score</span>${s.score}</span>`}</div>
        <div class="cs-cap-row">${second}</div>
        ${s.reasons ? `<p class="cs-reasons">${s.reasons.join(' · ')}</p>` : ''}
      </div>
    </article>`
  }

  const group = (voice, g) => {
    const v = VOICE[voice]
    const [name, meta] = g.closeup ? ['Close-up', 'Four marks from the sheet, drawn larger'] : g.video ? v.videos : v.group(g)
    return `<section class="cs-group" style="--n:${g.shots.length}">
      <header class="cs-group-head"><h4 class="cs-group-name">${name}</h4><span class="cs-group-meta">${meta}</span></header>
      ${g.shots.map(shot).join('')}
    </section>`
  }

  const key = (keys, label) => `<span class="cs-key">${keys.map((k) => `<kbd>${k}</kbd>`).join('')}${label}</span>`
  const toast = (voice) => `<span>${VOICE[voice].toast}</span><span class="cs-btn cs-btn-quiet">Undo<kbd>Z</kbd></span>`
  const error = (voice) => {
    const [what, safe, button] = VOICE[voice].error
    return `<p class="cs-msg-error">${ICON.error}<span>${what}</span></p><p>${safe}</p><span class="cs-btn cs-btn-quiet">${button}</span>`
  }

  const sheet = (voice) => `<div class="cs-app">
      <aside class="cs-side">
        <p class="cs-brand">image-roll</p>
        <nav aria-label="Rolls">
          <p class="cs-side-h">Rolls</p>
          <ul class="cs-rolls">${ROLLS.map(([name, meta, current]) => `<li class="cs-roll${current ? ' is-current' : ''}"><span class="cs-roll-name">${name}</span><span class="cs-roll-meta">${meta}</span></li>`).join('')}</ul>
        </nav>
        <p class="cs-side-foot"><kbd>⌘K</kbd>Search and commands</p>
      </aside>
      <div class="cs-main">
        <header class="cs-head">
          <div class="cs-title"><span class="cs-crumb">Contact sheet</span><h3 class="cs-name">${ROLL}</h3></div>
          <ul class="cs-counts">
            <li><b>48</b>shots</li>
            <li class="is-kept">${ICON.kept}<b>17</b>kept</li>
            <li class="is-rejected">${ICON.rejected}<b>9</b>rejected</li>
            <li><b>22</b>undecided</li>
            <li><b>2</b>videos</li>
          </ul>
          <span class="cs-btn cs-btn-primary">Approve roll</span>
        </header>
        <div class="cs-body">${GROUPS.map((g) => group(voice, g)).join('')}</div>
        <div class="cs-toast" role="status">${toast(voice)}</div>
        <footer class="cs-keys">
          ${key(['J', 'K'], 'Move')}${key(['P'], 'Keep')}${key(['X'], 'Reject')}${key(['E'], VOICE[voice].edit)}${key(['⏎'], 'Open')}${key(['⌘K'], 'Commands')}
        </footer>
        <div class="cs-touch"><span class="cs-btn cs-btn-quiet">Keep shot</span><span class="cs-btn cs-btn-quiet">Reject shot</span><span class="cs-btn cs-btn-quiet">Edit shot</span></div>
      </div>
    </div>`

  const messages = (voice) => `<div class="cs-msg"><p class="cs-msg-kind">Empty state, before the first roll</p><p>${VOICE[voice].empty}</p></div>
      <div class="cs-msg"><p class="cs-msg-kind">Error, on one shot</p>${error(voice)}</div>`

  // One option's strings, each in the component that shows it on the sheet.
  const strings = (voice) => {
    const v = VOICE[voice]
    const [name, meta] = v.group(GROUPS[0])
    return `<dl class="cs-voice">
      <div><dt>Group header</dt><dd><span class="cs-voice-strip"><span class="cs-group-name">${name}</span><span class="cs-group-meta">${meta}</span></span></dd></div>
      <div><dt>Videos header</dt><dd><span class="cs-voice-strip"><span class="cs-group-name">${v.videos[0]}</span><span class="cs-group-meta">${v.videos[1]}</span></span></dd></div>
      <div><dt>The E shortcut</dt><dd>${key(['E'], v.edit)}</dd></div>
      <div><dt>Toast</dt><dd><span class="cs-toast">${toast(voice)}</span></dd></div>
      <div><dt>Empty state</dt><dd><p>${v.empty}</p></dd></div>
      <div><dt>Error</dt><dd>${error(voice)}</dd></div>
    </dl>`
  }

  const closeup = () => `<div class="cs-app cs-closeup"><div class="cs-main"><div class="cs-body">${group('c', CLOSEUP)}</div></div></div>`

  // ---------- Palette swatches: read from the tokens, so the page can't disagree with itself ----------
  const ROLES = ['canvas', 'panel', 'tile', 'line', 'control-border', 'ink', 'on-ink', 'ink-secondary', 'error-ink', 'focus', 'accent', 'on-accent', 'keep', 'reject']
  const swatches = (el) => {
    const style = getComputedStyle(el)
    return ROLES.map((role) => {
      const value = style.getPropertyValue(`--${role}`).trim()
      return `<li class="swatch"><span class="swatch-chip" style="background:${value}"></span><span class="swatch-role">${role}</span><span class="swatch-value">${value}</span></li>`
    }).join('')
  }

  // ---------- Measures: every pairing the sheet uses, as <li data-fg data-bg data-min> ----------
  const PAIRS = [
    ['Text on the sheet, and tags over photos', 'ink', 'canvas', 4.5],
    ['Text on panels: sidebar, toast, messages', 'ink', 'panel', 4.5],
    ['Text on tiles: film strips, keys, current roll', 'ink', 'tile', 4.5],
    ['Secondary text on the sheet', 'ink-secondary', 'canvas', 4.5],
    ['Secondary text on panels', 'ink-secondary', 'panel', 4.5],
    ['Secondary text on film strips and tiles', 'ink-secondary', 'tile', 4.5],
    ['Pick tag', 'on-ink', 'ink', 4.5],
    ['Approve roll', 'on-accent', 'accent', 4.5],
    ['Control border on the sheet', 'control-border', 'canvas', 3],
    ['Control border on panels', 'control-border', 'panel', 3],
    ['Control border on tiles', 'control-border', 'tile', 3],
    ['Focus ring on the sheet', 'focus', 'canvas', 3],
    ['Focus ring on panels', 'focus', 'panel', 3],
    ['Focus ring on a film strip', 'focus', 'tile', 3],
    ['Current roll marker on its tile', 'accent', 'tile', 3],
    ['Current roll marker beside the panel', 'accent', 'panel', 3],
    ['Kept: the word and the pencil loop on a film strip', 'keep', 'tile', 4.5],
    ['Kept on the sheet', 'keep', 'canvas', 4.5],
    ['Kept on panels', 'keep', 'panel', 4.5],
    ['Rejected: the word and the pencil cross on a film strip', 'reject', 'tile', 4.5],
    ['Rejected on the sheet', 'reject', 'canvas', 4.5],
    ['Rejected on panels', 'reject', 'panel', 4.5],
    ['Error on the sheet', 'error-ink', 'canvas', 4.5],
    ['Error on panels', 'error-ink', 'panel', 4.5],
  ]
  const FRAME_PAIRS = [
    ['Page text', 'ink', 'canvas', 4.5],
    ['Page secondary text', 'ink-secondary', 'canvas', 4.5],
    ['The pressed voice button', 'on-ink', 'ink', 4.5],
    ['Page focus ring', 'focus', 'canvas', 3],
    ['Voice buttons and swatch borders', 'control-border', 'canvas', 3],
    ['A miss in these lists', 'error-ink', 'canvas', 4.5],
  ]
  const measureItems = (list) => list.map(([label, fg, bg, min]) => `<li data-fg="var(--${fg})" data-bg="var(--${bg})" data-min="${min}"><span class="measure-pair">${fg} on ${bg}</span> ${label}</li>`).join('')

  // The mockup template's measure script: the WCAG contrast of the two colours in each theme,
  // resolved inside the option or the [data-scope] section it sits in (the page frame otherwise),
  // written after the label. A miss is marked, never hidden.
  const measure = () => {
    const rgb = (value, scope, theme) => {
      const probe = document.createElement('span')
      probe.dataset.theme = theme
      probe.style.color = value
      scope.append(probe)
      const parts = getComputedStyle(probe).color.match(/[\d.]+/g).map(Number)
      probe.remove()
      return parts.slice(0, 3)
    }
    const lum = ([r, g, b]) => [r, g, b]
      .map((c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4 })
      .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0)
    const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05) }
    for (const li of document.querySelectorAll('.measures li[data-fg]')) {
      const scope = li.closest('.option, [data-scope]') || document.body
      const min = Number(li.dataset.min || 0)
      const results = ['dark', 'light'].map((theme) => {
        const r = ratio(rgb(li.dataset.fg, scope, theme), rgb(li.dataset.bg, scope, theme))
        return { theme, r, ok: !min || r >= min }
      })
      li.dataset.pass = results.every((x) => x.ok) ? 'yes' : 'no'
      const out = document.createElement('span')
      out.className = 'measure-result'
      // Floored, so a ratio just under the line never rounds up to a pass.
      out.textContent = results.map((x) => `${x.theme} ${(Math.floor(x.r * 10) / 10).toFixed(1)}:1${x.ok ? '' : ' (below ' + min + ':1)'}`).join(', ')
      li.append(out)
    }
  }

  // The voice switch: redraw both sheets and their messages in one option's words.
  const show = (voice) => {
    for (const el of document.querySelectorAll('[data-sheet]')) el.innerHTML = sheet(voice)
    for (const el of document.querySelectorAll('[data-messages]')) el.innerHTML = messages(voice)
    for (const button of document.querySelectorAll('[data-show-voice]')) button.setAttribute('aria-pressed', String(button.dataset.showVoice === voice))
    for (const el of document.querySelectorAll('[data-voice-now]')) el.textContent = VOICE[voice].name
  }

  // Every string drawn here is a constant from this file or a value from this page's own CSS.
  document.body.insertAdjacentHTML('afterbegin', sprite())
  for (const el of document.querySelectorAll('[data-strings]')) el.innerHTML = strings(el.dataset.strings)
  for (const el of document.querySelectorAll('[data-closeup]')) el.innerHTML = closeup()
  for (const el of document.querySelectorAll('[data-swatches]')) el.innerHTML = swatches(el)
  for (const el of document.querySelectorAll('[data-measures]')) el.innerHTML = measureItems(el.dataset.measures === 'frame' ? FRAME_PAIRS : PAIRS)
  for (const button of document.querySelectorAll('[data-show-voice]')) button.addEventListener('click', () => show(button.dataset.showVoice))
  show('c')
  measure()
})()
