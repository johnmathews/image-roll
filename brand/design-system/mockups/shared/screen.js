/* Draws the app's screens for the 261212 mockups (W7), in the markup of the components' own
   previews (../../project/components/<Name>/preview.html). Each function returns HTML. A page
   builds a screen, changes only what its question is about, and mounts it in a device.
   The photos are the drawn stand-ins in photos.js. No photograph is loaded. */
window.IR = (() => {
  'use strict'

  // ---- The seeded pencil marks: a copy of project/components/bundle.js ----
  const f = (n) => Number(n.toFixed(1))
  const random = (seed) => () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296
  const through = (p) => {
    let d = `M${f(p[0][0])} ${f(p[0][1])}`
    for (let i = 0; i < p.length - 1; i++) {
      const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c
      d += ` C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`
    }
    return d
  }
  const pencilLoop = (seed) => {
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
  const pencilCross = (seed) => {
    const r = random(seed)
    const j = () => (r() - 0.5) * 14
    const stroke = (x1, y1, x2, y2) => through([0, 0.33, 0.66, 1].map((t) => [x1 + (x2 - x1) * t + j() * 0.5, y1 + (y2 - y1) * t + j() * 0.5]))
    return [stroke(30 + j(), 24 + j(), 284 + j(), 190 + j()), stroke(282 + j(), 26 + j(), 34 + j(), 188 + j())]
  }
  const pencil = (state, no) => {
    const paths = (state === 'kept' ? pencilLoop : pencilCross)(no * 97)
    return `<svg class="pencil" data-state="${state}" viewBox="0 0 312 212" preserveAspectRatio="none" aria-hidden="true" focusable="false">${paths.map((d) => `<path class="halo" d="${d}"/>`).join('')}<g filter="url(#wax)">${paths.map((d) => `<path class="lead" d="${d}"/>`).join('')}</g></svg>`
  }

  // ---- Glyphs, as in project/assets/Icons ----
  const glyph = {
    kept: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.4 6.4l2.5 2.5 4.7-5.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    rejected: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    undecided: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>',
    video: '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M3.5 2.4v7.2L9.6 6z" fill="currentColor"/></svg>',
    error: '<svg class="glyph-error" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M7 3.8v3.9" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><circle cx="7" cy="10" r="1" fill="currentColor"/></svg>',
  }
  const WORDS = { kept: 'Kept', rejected: 'Rejected', undecided: 'Undecided', video: 'Video' }

  const photoSvg = (id) => `<svg viewBox="0 0 ${id.startsWith('v') ? '320 180' : '300 200'}" aria-hidden="true" focusable="false"><use href="#ph-${id}"/></svg>`
  const stateWord = (state) =>
    `<span class="state ${state === 'kept' || state === 'rejected' ? 'caption-strong' : 'caption'}" data-state="${state}">${glyph[state] && state !== 'video' ? glyph[state] : ''}${WORDS[state]}</span>`

  // ---- ShotTile ----
  // s: { no, file, photo, state, score, rank, reasons, tag: 'pick' | 'reject', formats, length,
  //      focused, clean (no mark and no dimming), over (HTML over the photo), under (HTML after
  //      the caption's lines), reasonsHtml (replaces the reasons line) }
  const shot = (s) => {
    const state = s.state || 'undecided'
    const video = state === 'video'
    const marked = !s.clean && (state === 'kept' || state === 'rejected')
    const tag = s.tag === 'pick' ? '<span class="tag tag-pick at-top label-small">Pick</span>'
      : s.tag === 'reject' ? '<span class="tag at-top code-small">Suggested reject</span>' : ''
    const reasons = s.reasonsHtml ?? (s.reasons ? `<p class="reasons caption">${s.reasons}</p>` : '')
    return `<article class="shot${s.focused ? ' is-focused' : ''}" data-state="${s.clean && state === 'rejected' ? 'shown' : state}">
  <div class="shot-photo"><div class="photo">${photoSvg(s.photo)}</div>${marked ? pencil(state, s.no) : ''}${tag}<span class="tag at-bottom code-small">${s.formats || 'RAW+JPG'}</span>${video ? `<span class="tag tag-play">${glyph.video}</span><span class="tag at-end code-small">${s.length}</span>` : ''}${s.over || ''}</div>
  <div class="cap">
    <div class="cap-row"><span class="shot-id code"><span class="shot-no">${s.no}</span><span class="shot-file">${s.file}</span></span>${video ? `<span class="score code">${s.length}</span>` : `<span class="score code"><span class="caption">Score</span>${s.score}</span>`}</div>
    <div class="cap-row">${stateWord(state)}<span class="rank caption">${video ? 'Not scored' : s.rank}</span></div>
    ${reasons}${s.under || ''}
  </div>
</article>`
  }

  // ---- ShotGroup ----
  const group = (g) => `<section class="group" style="--n:${g.span || g.shots.length}">
<header class="group-head"><h3 class="title-3">${g.name}</h3><span class="group-meta caption">${g.meta}</span></header>
${g.shots.map(shot).join('\n')}
</section>`

  // ---- The roll every page draws: 2026-12-11_x100vi_01, 48 shots ----
  const ROLL = '2026-12-11_x100vi_01'
  const COUNTS = { shots: 48, kept: 17, rejected: 9, undecided: 22, videos: 2 }
  const groups = () => [
    { name: 'Group 7', meta: 'Burst · 5 shots · 14:02', shots: [
      { no: 22, file: 'DSCF4127', photo: 'p2', state: 'kept', score: 91, rank: '1 of 5', tag: 'pick' },
      { no: 23, file: 'DSCF4128', photo: 'p1', state: 'undecided', score: 88, rank: '2 of 5' },
      { no: 21, file: 'DSCF4126', photo: 'p3', state: 'undecided', score: 74, rank: '3 of 5', reasons: 'Subject soft' },
      { no: 24, file: 'DSCF4129', photo: 'p4', state: 'rejected', score: 41, rank: '4 of 5', reasons: 'Eyes closed' },
      { no: 25, file: 'DSCF4130', photo: 'p5', state: 'rejected', score: 38, rank: '5 of 5', reasons: 'Eyes closed · Subject soft' },
    ] },
    { name: 'Group 8', meta: 'Similar · 4 shots · 14:10', shots: [
      { no: 28, file: 'DSCF4133', photo: 'c1', state: 'undecided', score: 86, rank: '1 of 4', tag: 'pick' },
      { no: 27, file: 'DSCF4132', photo: 'c2', state: 'kept', score: 79, rank: '2 of 4' },
      { no: 29, file: 'DSCF4134', photo: 'c3', state: 'undecided', score: 63, rank: '3 of 4', reasons: 'Flat depth' },
      { no: 30, file: 'DSCF4135', photo: 'c4', state: 'rejected', score: 55, rank: '4 of 4', reasons: 'Subject cut off' },
    ] },
    { name: 'Group 9', meta: 'Similar · 3 shots · 14:21', shots: [
      { no: 32, file: 'DSCF4137', photo: 's1', state: 'kept', score: 84, rank: '1 of 3', tag: 'pick' },
      { no: 33, file: 'DSCF4138', photo: 's2', state: 'undecided', score: 77, rank: '2 of 3', formats: 'RAW' },
      { no: 31, file: 'DSCF4136', photo: 's3', state: 'undecided', score: 58, rank: '3 of 3', reasons: 'Busy background', formats: 'JPG' },
    ] },
  ]
  // Find a shot by its number in a list of groups, to change it.
  const find = (list, no) => list.flatMap((g) => g.shots).find((s) => s.no === no)
  const sheet = (list, before = '') => `<div class="sheet">${before}${list.map(group).join('\n')}</div>`

  // ---- SheetHeader ----
  const counts = (c) => `<ul class="counts caption">
<li><b class="title-3">${c.shots}</b>shots</li>
<li class="is-kept">${glyph.kept}<b class="title-3">${c.kept}</b>kept</li>
<li class="is-rejected">${glyph.rejected}<b class="title-3">${c.rejected}</b>rejected</li>
<li><b class="title-3">${c.undecided}</b>undecided</li>
<li><b class="title-3">${c.videos}</b>videos</li>
</ul>`
  // h: { counts, action (HTML: the button, the confirm buttons or nothing), note, confirm
  //      (the note is in ink), result (HTML: takes the place of the button and its note) }
  const head = (h = {}) => `<header class="head">
<div class="head-title"><span class="crumb caption">${h.crumb || 'Contact sheet'}</span><h1 class="head-name title-1">${h.name || ROLL}</h1></div>
${counts(h.counts || COUNTS)}
${h.result ? `<p class="head-result" role="status"><span>${h.result}</span></p>` : `${h.action ?? btn('Approve roll', 'primary')}
${h.note ? `<p class="head-note${h.confirm ? ' is-confirm' : ''} caption">${h.note}</p>` : ''}`}
</header>`

  // ---- Button, Keycap, ShortcutBar, PhoneActionBar, Toast, InlineError ----
  const btn = (label, kind = 'secondary', o = {}) =>
    `<button class="btn btn-${kind} label${o.focus ? ' is-focus' : ''}${o.small ? ' is-small' : ''}${o.cls ? ' ' + o.cls : ''}" type="button"${o.attrs ? ' ' + o.attrs : ''}>${label}${o.key ? `<kbd>${o.key}</kbd>` : ''}</button>`
  const SHEET_KEYS = [[['J', 'K'], 'Move'], [['P'], 'Keep'], [['X'], 'Reject'], [['⏎'], 'Open'], [['⌘K'], 'Commands']]
  const DETAIL_KEYS = [[['J', 'K'], 'Next and previous'], [['P'], 'Keep'], [['X'], 'Reject'], [['Esc'], 'Back'], [['⌘K'], 'Commands']]
  const READONLY_KEYS = [[['J', 'K'], 'Move'], [['⏎'], 'Open'], [['⌘K'], 'Commands']]
  // An item is [keys, label] or a string of HTML for a hint a page draws itself.
  const keys = (items = SHEET_KEYS) => `<footer class="keys">${items.map((item) =>
    typeof item === 'string' ? item : `<span class="key caption">${item[0].map((k) => `<kbd>${k}</kbd>`).join('')}${item[1]}</span>`).join('')}</footer>`
  const touch = (items = ['Keep shot', 'Reject shot']) =>
    `<div class="touch">${items.map((item) => (item.startsWith('<') ? item : btn(item))).join('')}</div>`
  const toast = (text, undo = true) =>
    `<div class="sheet-toast"><div class="toast${undo ? '' : ' is-alone'}" role="status"><span>${text}</span>${undo ? btn('Undo', 'secondary', { key: 'Z' }) : ''}</div></div>`
  const msg = (m) => `<div class="msg" role="alert">
<p class="msg-error label">${glyph.error}<span>${m.failed}</span></p>
${(m.lines || []).map((line) => `<p>${line}</p>`).join('\n')}
${m.actions ? `<div class="msg-actions">${m.actions}</div>` : ''}
</div>`

  // ---- AppShell, with the RollList ----
  const ROLLS = [
    [ROLL, '48 shots · in review'],
    ['2026-12-09_iphone_01', 'Analysing 64 of 112 shots'],
    ['2026-12-02_x100vi_02', '36 shots · uploaded'],
    ['2026-11-28_x100vi_01', '81 shots · uploaded'],
  ]
  // a: { main (HTML for the main column), status (the current roll's second line), side (HTML
  //      that replaces the roll list) }
  const app = (a) => `<div class="app">
<aside class="side">
<p class="side-name title-2">image-roll</p>
${a.side ?? `<nav aria-label="Rolls">
<p class="rolls-h caption">Rolls</p>
<ul class="rolls">
${ROLLS.map(([name, meta], i) => `<li><a class="roll"${i === 0 ? ' aria-current="page"' : ''}><span class="roll-name code">${name}</span><span class="roll-meta caption">${i === 0 && a.status ? a.status : meta}</span></a></li>`).join('\n')}
</ul>
</nav>
<div class="side-narrow">${btn('Rolls', 'quiet')}${btn('Commands', 'quiet')}</div>
<p class="side-foot caption"><kbd>⌘K</kbd>Search and commands</p>`}
</aside>
<main class="main">${a.main}</main>
</div>`

  // ---- ShotDetail ----
  // d: { no, file, photo, state, tag, score, rank, where, reasons: [..], signals: [[name, n]],
  //      formats, files: [[name, kind]], actions (HTML for the side panel's buttons),
  //      headExtra (HTML after the head's two items), underPhoto (HTML under the photo) }
  const detail = (d) => `<div class="detail">
<header class="detail-head">
${btn('Back to contact sheet', 'quiet', { key: 'Esc' })}
<p class="detail-where caption">${d.where}</p>${d.headExtra || ''}
</header>
<div class="detail-body">
<div class="detail-main"><figure class="detail-photo"><div class="photo">${photoSvg(d.photo)}</div><span class="tag at-bottom code-small">${d.formats || 'RAW+JPG'}</span></figure>${d.underPhoto || ''}</div>
<aside class="detail-side" aria-label="About this shot">
<div class="detail-title">
<h1 class="title-1"><span class="shot-no">${d.no}</span>${d.file}</h1>
<div class="cap-row">${stateWord(d.state || 'undecided')}${d.tag === 'pick' ? '<span class="tag tag-pick label-small">Pick</span>' : d.tag === 'reject' ? '<span class="tag code-small">Suggested reject</span>' : ''}</div>
</div>
<dl class="facts">
<div><dt class="caption">Score</dt><dd class="code">${d.score}</dd></div>
<div><dt class="caption">Rank in its group</dt><dd class="code">${d.rank}</dd></div>
</dl>
<section>
<h2 class="detail-h caption">Reasons</h2>
${d.reasons && d.reasons.length ? `<ul class="reasons-list">${d.reasons.map((r) => `<li>${r}</li>`).join('')}</ul>` : '<p>No problems found.</p>'}
</section>
<section>
<h2 class="detail-h caption">Signals</h2>
<dl class="facts">
${(d.signals || [['Sharpness', 91], ['Subject', 88], ['Depth', 84], ['Aesthetics', 79]]).map(([name, n]) => `<div><dt>${name}</dt><dd class="code">${n}</dd></div>`).join('\n')}
</dl>
</section>
<section>
<h2 class="detail-h caption">Files</h2>
<ul class="files">
${(d.files || [[`${d.file}.RAF`, 'RAW · 37.2 MB'], [`${d.file}.JPG`, 'JPG · 11.8 MB']]).map(([name, kind]) => `<li><span class="code">${name}</span><span class="caption">${kind}</span></li>`).join('\n')}
</ul>
</section>
<div class="detail-actions">${d.actions ?? btn('Keep shot', 'secondary', { key: 'P' }) + btn('Reject shot', 'secondary', { key: 'X' })}</div>
</aside>
</div>
</div>`
  const SHOT_28 = { no: 28, file: 'DSCF4133', photo: 'c1', state: 'undecided', tag: 'pick', score: 86, rank: '1 of 4', where: 'Group 8 · Similar · shot 1 of 4' }

  // ---- The page: a device, a state, and the measures ----
  // kind: 'desktop' (1000px wide inside its border, the narrowest width with the roll list at the side) or 'phone' (390px). o: { h (the screen's height in px) }
  const device = (kind, theme, html, o = {}) => {
    const h = o.h || (kind === 'phone' ? 720 : 620)
    return `<figure class="device device-${kind}">
<figcaption class="caption">${kind === 'phone' ? 'Phone, 390px' : 'Desktop'} · ${theme}</figcaption>
<div class="device-scroll" tabindex="0" role="group" aria-label="${kind === 'phone' ? 'Phone' : 'Desktop'} screen, ${theme} theme"><div class="device-screen" data-theme="${theme}" style="--h:${h}px">${html}</div></div>
</figure>`
  }
  // One state of an option. `screens` is a list of [kind, theme, html, options].
  const stage = (title, note, screens) => `<div class="stage">
<div class="stage-head"><h3 class="label">${title}</h3>${note ? `<p class="caption stage-note">${note}</p>` : ''}</div>
<div class="devices">${screens.map((s) => device(...s)).join('\n')}</div>
</div>`
  // The usual four: desktop and phone, each in dark and light. `draw` returns a screen's HTML
  // and is given the kind, so a screen can differ on a phone.
  const four = (draw, o = {}) => [
    ['desktop', 'dark', draw('desktop'), { h: o.desktop }], ['phone', 'dark', draw('phone'), { h: o.phone }],
    ['desktop', 'light', draw('desktop'), { h: o.desktop }], ['phone', 'light', draw('phone'), { h: o.phone }],
  ]
  // Two: the desktop in dark and the phone in light, for a state that needs less room.
  const two = (draw, o = {}) => [
    ['desktop', 'dark', draw('desktop'), { h: o.desktop }], ['phone', 'light', draw('phone'), { h: o.phone }],
  ]
  const mount = (id, html) => { document.getElementById(id).innerHTML = html }

  // WCAG contrast for each <li data-fg data-bg data-min> in a .measures list, in both themes,
  // resolved inside its option so --candidate-* values apply.
  const measure = () => {
    const rgb = (value, scope, theme) => {
      const probe = document.createElement('span')
      probe.dataset.theme = theme
      probe.style.color = value
      scope.append(probe)
      const computed = getComputedStyle(probe).color
      probe.remove()
      const parts = computed.match(/-?[\d.]+(e-?\d+)?/g).map(Number)
      return computed.startsWith('color(') ? parts.slice(0, 3).map((c) => c * 255) : parts.slice(0, 3)
    }
    const lum = (c3) => c3
      .map((c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4 })
      .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0)
    const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05) }
    for (const li of document.querySelectorAll('.measures li[data-fg]')) {
      const scope = li.closest('.option') || document.body
      const min = Number(li.dataset.min || 0)
      const results = ['dark', 'light'].map((theme) => {
        const r = ratio(rgb(li.dataset.fg, scope, theme), rgb(li.dataset.bg, scope, theme))
        return { theme, r, ok: !min || r >= min }
      })
      li.dataset.pass = results.every((x) => x.ok) ? 'yes' : 'no'
      li.append(`: ${results.map((x) => `${x.theme} ${x.r.toFixed(1)}:1${x.ok ? '' : ' (below ' + min + ':1)'}`).join(', ')}`)
    }
  }

  // The photo stand-ins, once per page.
  if (window.IR_PHOTOS && !document.getElementById('ph-p1')) document.body.insertAdjacentHTML('afterbegin', window.IR_PHOTOS)

  return {
    ROLL, COUNTS, SHEET_KEYS, DETAIL_KEYS, READONLY_KEYS, SHOT_28, glyph,
    shot, group, groups, find, sheet, counts, head, btn, keys, touch, toast, msg, app, detail,
    photoSvg, stateWord, device, stage, four, two, mount, measure,
  }
})()
