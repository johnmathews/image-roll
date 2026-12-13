/* The keyboard shortcut sheet, the command palette beside it, and the shortcut bar, for the
   261213-shortcut-sheet mockup. Each function returns HTML in the markup of the components'
   previews (CommandPalette, Keycap, ShortcutBar). index.html draws stills with them, and
   try.html wires them to the keyboard with SS.live().

   An option is 'a', 'b' or 'c':
   a  ? opens the sheet, ⌘K stays the command palette and gains a "Keyboard shortcuts" row.
   b  ⌘K and ? both open the sheet; the palette moves to ⌘J.
   c  one window with two tabs: ⌘K lands on Commands, ? on Shortcuts. */
window.SS = (() => {
  'use strict'

  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

  // ---- The keys ----
  // A row's keys: a list of ways to press it ("or" between them). A way is a list of steps
  // ("then" between them). A step is a keycap, or words when it starts with "~".
  const PALETTE = { a: '⌘K', b: '⌘J', c: '⌘K' }
  const NAMES = {
    '→': 'right arrow', '←': 'left arrow', '↓': 'down arrow', '↑': 'up arrow', '⏎': 'enter return',
    Esc: 'escape', '?': 'question mark', '/': 'slash', '⇧A': 'shift a', '⇧J': 'shift j', '⇧K': 'shift k',
    '⇧T': 'shift t', '⌘K': 'command k ctrl k', '⌘J': 'command j ctrl j',
  }

  // The full map. `now` marks what the app does today; everything else is proposed in this
  // review (README "The full keyboard map").
  const groups = (option = 'a') => {
    const pal = PALETTE[option]
    const app = option === 'a'
      ? [
          { label: 'Keyboard shortcuts', where: 'This list', keys: [['?']] },
          { label: 'Search and commands', where: 'Every command, with a key or without', keys: [['⌘K']], now: true },
        ]
      : option === 'b'
        ? [
            { label: 'Keyboard shortcuts', where: 'This list', keys: [['?'], ['⌘K']] },
            { label: 'Search and commands', where: 'Every command, with a key or without', keys: [['⌘J']] },
          ]
        : [
            { label: 'Keyboard shortcuts', where: 'This tab', keys: [['?']] },
            { label: 'Commands', where: 'Every command, with a key or without', keys: [['⌘K']], now: true },
          ]
    return [
      { id: 'moving', title: 'Moving', rows: [
        { label: 'Next shot', keys: [['J'], ['→']], now: true },
        { label: 'Previous shot', keys: [['K'], ['←']], now: true },
        { label: 'Shot below or above', where: 'Contact sheet', keys: [['↓'], ['↑']], now: true },
      ] },
      { id: 'deciding', title: 'Deciding', rows: [
        { label: 'Keep shot', where: 'Then moves to the next shot', keys: [['P']] },
        { label: 'Clear keep', where: 'Then moves to the next shot', keys: [['U']] },
        { label: 'Undo last decision', keys: [['Z']], now: true },
        { label: 'Approve roll', where: '⏎ approves, Esc cancels', keys: [['⇧A']] },
        { label: 'Edit shot', where: 'Coming', keys: [['D']], soon: true },
      ] },
      { id: 'viewing', title: 'Viewing', rows: [
        { label: 'Open shot', where: 'Contact sheet', keys: [['⏎']], now: true },
        { label: 'Full screen', where: 'E or Esc to leave', keys: [['E']] },
        { label: 'Back to contact sheet', where: 'Shot view', keys: [['Esc']], now: true },
      ] },
      { id: 'going', title: 'Going to', rows: [
        { label: 'Roll list', keys: [['G', 'R']] },
        { label: 'Contact sheet', where: 'The last roll open', keys: [['G', 'C']] },
        { label: 'Settings', keys: [['G', 'S']] },
        { label: 'Profile', where: 'Your password', keys: [['G', 'P']] },
        { label: 'Next roll', where: 'In the roll list’s order', keys: [['⇧J']] },
        { label: 'Previous roll', keys: [['⇧K']] },
        { label: 'Search', where: 'Shots, rolls and the docs', keys: [['/']] },
      ] },
      { id: 'app', title: 'App', rows: [
        ...app,
        { label: 'Switch to light theme', keys: [['⇧T']] },
        { label: 'Log out', keys: [[pal, '~then Log out']] },
      ] },
    ]
  }

  // ---- Matching ----
  const capsOf = (row) => row.keys.flat().filter((k) => !k.startsWith('~'))
  const textOf = (row, group) => [row.label, row.where || '', group.title, ...capsOf(row).map((k) => `${k} ${NAMES[k] || ''}`)].join(' ').toLowerCase()
  // One character finds its key: "g" lists every G sequence, "?" this list. Two or more find
  // words: every word typed is somewhere in the row, its group or its keys' names.
  const matches = (row, group, query) => {
    const q = query.trim().toLowerCase()
    if (!q) return true
    if ([...q].length === 1) return capsOf(row).some((k) => k.toLowerCase() === q || k.toLowerCase() === `⇧${q}`)
    return q.split(/\s+/).every((w) => textOf(row, group).includes(w))
  }
  const filter = (option, query) => groups(option)
    .map((g) => ({ ...g, rows: g.rows.filter((r) => matches(r, g, query)) }))
    .filter((g) => g.rows.length)

  // The words typed, set in weight 500 where they appear in a row's label.
  const hit = (text, query) => {
    const words = query.trim().toLowerCase().split(/\s+/).filter((w) => w.length > 1)
    if (!words.length) return esc(text)
    const re = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi')
    return esc(text).replace(re, '<mark class="ks-hit">$1</mark>')
  }

  // ---- Keycaps ----
  const cap = (k, query = '') => {
    const one = [...query.trim()].length === 1 && (k.toLowerCase() === query.trim().toLowerCase() || k.toLowerCase() === `⇧${query.trim().toLowerCase()}`)
    return `<kbd${one ? ' class="is-hit"' : ''}>${esc(k)}</kbd>`
  }
  const keysHtml = (keys, query = '') => keys.map((way) => way.map((step, i) => {
    if (step.startsWith('~')) return `<span class="ks-then caption">${esc(step.slice(1))}</span>`
    return `${i ? '<span class="ks-then caption">then</span>' : ''}${cap(step, query)}`
  }).join('')).join('<span class="ks-then caption">or</span>')

  // ---- The sheet ----
  const row = (r, query) => `<li class="ks-row"${r.soon ? ' aria-disabled="true"' : ''}><span class="ks-what"><span class="ks-label">${hit(r.label, query)}</span>${r.where ? `<span class="ks-where caption">${hit(r.where, query)}</span>` : ''}</span><span class="ks-keys">${keysHtml(r.keys, query)}</span></li>`
  const group = (g, query) => `<section class="ks-group" aria-labelledby="ks-${g.id}"><h3 class="ks-h caption" id="ks-${g.id}">${g.title}</h3><ul>${g.rows.map((r) => row(r, query)).join('')}</ul></section>`
  const none = (option, query) => {
    const where = option === 'c' ? 'Every command, with a key or without, is on the Commands tab.' : `Every command, with a key or without, is in Search and commands: ${PALETTE[option]}.`
    return `<div class="ks-none"><p class="body">No shortcut matches “${esc(query)}”.</p><p class="caption ks-where">${where}</p></div>`
  }
  const field = (o) => `<div class="ks-search">
<label class="caption" for="${o.id || 'ks-q'}">${o.label}</label>
<input id="${o.id || 'ks-q'}" class="body" type="text" placeholder="${o.placeholder}" value="${esc(o.query || '')}" autocomplete="off" spellcheck="false"${o.focus ? ' data-focus' : ''}>
</div>`
  const foot = (items) => `<footer class="keys ks-foot">${items.map(([k, label]) => `<span class="key caption">${k.map((x) => `<kbd>${x}</kbd>`).join('')}${label}</span>`).join('')}</footer>`
  const tabs = (on) => `<div class="ks-tabs" role="tablist" aria-label="Search and commands, or keyboard shortcuts">
<button class="ks-tab label" type="button" role="tab" aria-selected="${on === 'commands'}" data-tab="commands">Commands<kbd>⌘K</kbd></button>
<button class="ks-tab label" type="button" role="tab" aria-selected="${on === 'shortcuts'}" data-tab="shortcuts">Shortcuts<kbd>?</kbd></button>
</div>`

  // o: { option, query }
  const sheet = (o = {}) => {
    const option = o.option || 'a', query = o.query || ''
    const found = filter(option, query)
    const body = found.length ? `<div class="ks-body" data-count="${found.length}">${found.map((g) => group(g, query)).join('')}</div>` : none(option, query)
    const head = option === 'c'
      ? `<div class="ks-head">${tabs('shortcuts')}<button class="btn btn-quiet label is-small ks-close" type="button">Close<kbd>Esc</kbd></button></div>`
      : `<div class="ks-head"><h2 class="label" id="ks-title">Keyboard shortcuts</h2><button class="btn btn-quiet label is-small ks-close" type="button">Close<kbd>Esc</kbd></button></div>`
    // The foot says where the commands are. C needs none: its tabs say it.
    const hints = option === 'c' ? null : [[[PALETTE[option]], 'Search and commands']]
    return `<div class="ks-layer"><div class="ks" role="dialog" aria-modal="true" ${option === 'c' ? 'aria-label="Keyboard shortcuts"' : 'aria-labelledby="ks-title"'} data-option="${option}">
${head}
${field({ label: 'Find a shortcut', placeholder: 'full screen', query, id: o.id, focus: true })}
${body}
${hints ? foot(hints) : ''}
</div></div>`
  }

  // ---- The command palette ----
  // The palette as built (CommandPalette), with the keys this review proposes on its rows, and
  // in A a "Keyboard shortcuts" row under a last heading, Help.
  const paletteSections = (option) => [
    { title: 'Shot', rows: [
      { label: 'Keep shot', keys: [['P']] },
      { label: 'Edit shot', keys: [['D']], soon: true },
      { label: 'Open shot', keys: [['⏎']] },
      { label: 'Full screen', keys: [['E']] },
    ] },
    { title: 'Roll', rows: [
      { label: 'Undo last decision', keys: [['Z']] },
      { label: 'Keep picks', keys: [] },
      { label: 'Approve roll', keys: [['⇧A']] },
    ] },
    { title: 'Go to', rows: [
      { label: 'Roll list', keys: [['G', 'R']] },
      { label: 'Settings', keys: [['G', 'S']] },
      { label: 'Profile', keys: [['G', 'P']] },
      { label: '2026-12-09_iphone_01', roll: true, meta: 'Analysing 64 of 112 shots' },
      { label: '2026-12-02_x100vi_02', roll: true, meta: '36 shots · uploaded' },
    ] },
    { title: 'Theme', rows: [{ label: 'Switch to light theme', keys: [['⇧T']] }] },
    { title: 'Login', rows: [{ label: 'Log out', keys: [] }] },
    ...(option === 'a' ? [{ title: 'Help', rows: [{ label: 'Keyboard shortcuts', keys: [['?']], words: 'keys help' }] }] : []),
  ]
  const paletteMatch = (r, s, q) => {
    q = q.trim().toLowerCase()
    if (!q) return true
    return q.split(/\s+/).every((w) => `${r.label} ${r.words || ''} ${s.title} ${capsOf({ keys: r.keys || [] }).join(' ')}`.toLowerCase().includes(w))
  }
  // o: { option, query, sel (the highlighted row's label; the first row when absent) }
  const paletteList = (o) => {
    const query = o.query || ''
    const found = paletteSections(o.option).map((s) => ({ ...s, rows: s.rows.filter((r) => paletteMatch(r, s, query)) })).filter((s) => s.rows.length)
    if (!found.length) return { html: `<p class="palette-none">No command or roll matches “${esc(query)}”.</p>`, count: 0 }
    const first = found[0].rows[0].label
    const sel = o.sel || first
    const html = `<ul class="palette-list" role="listbox" aria-label="Commands">${found.map((s) => `<li class="palette-h caption" role="presentation">${s.title}</li>${s.rows.map((r) => `<li class="palette-row" role="option" aria-selected="${r.label === sel}"${r.soon ? ' aria-disabled="true"' : ''} data-label="${esc(r.label)}"><span>${r.roll ? `<span class="code">${r.label}</span>` : hit(r.label, query)}</span><span class="palette-keys">${r.meta ? `<span class="palette-meta caption">${r.meta}</span>` : keysHtml(r.keys || [])}</span></li>`).join('')}`).join('')}</ul>`
    return { html, count: found.reduce((n, s) => n + s.rows.length, 0) }
  }
  const palette = (o = {}) => {
    const option = o.option || 'a'
    const list = paletteList(o)
    if (option === 'c') {
      return `<div class="ks-layer"><div class="ks is-commands" role="dialog" aria-modal="true" aria-label="Search and commands" data-option="c">
<div class="ks-head">${tabs('commands')}<button class="btn btn-quiet label is-small ks-close" type="button">Close<kbd>Esc</kbd></button></div>
${field({ label: 'Search and commands', placeholder: 'approve roll', query: o.query, id: o.id, focus: true })}
<div class="ks-commands">${list.html}</div>
${foot([[['↑', '↓'], 'Move'], [['⏎'], 'Run']])}
</div></div>`
    }
    return `<div class="palette-layer"><div class="palette" role="dialog" aria-label="Search and commands">
<div class="palette-search">
<label class="caption" for="${o.id || 'pq'}">Search and commands</label>
<input id="${o.id || 'pq'}" class="body" type="text" placeholder="approve roll" value="${esc(o.query || '')}" autocomplete="off" data-focus>
</div>
${list.html}
<footer class="keys">
<span class="key caption"><kbd>↑</kbd><kbd>↓</kbd>Move</span><span class="key caption"><kbd>⏎</kbd>Run</span><span class="key caption"><kbd>Esc</kbd>Close</span>
</footer>
</div></div>`
  }

  // ---- The shortcut bar ----
  // state: 'sheet' (the contact sheet) or 'g' (G was pressed: the bar lists where G goes).
  const bar = (option = 'a', state = 'sheet') => {
    const item = ([k, label, soon]) => `<span class="key caption"${soon ? ' aria-disabled="true"' : ''}>${k.map((x) => (x.startsWith('~') ? `<span class="ks-then">${x.slice(1)}</span>` : `<kbd>${x}</kbd>`)).join('')}${label}</span>`
    if (state === 'g') {
      return `<footer class="keys ks-gbar" aria-live="polite"><span class="key caption ks-gnow"><kbd>G</kbd><span class="ks-then">then</span></span>${[[['R'], 'Roll list'], [['C'], 'Contact sheet'], [['S'], 'Settings'], [['P'], 'Profile']].map(item).join('')}<span class="key caption"><kbd>Esc</kbd>Cancel</span></footer>`
    }
    return `<footer class="keys">${[[['J', 'K'], 'Move'], [['P'], 'Keep'], [['U'], 'Clear'], [['E'], 'Full screen'], [['D'], 'Edit', true], [['⏎'], 'Open'], [['?'], 'Shortcuts'], [[PALETTE[option]], 'Commands']].map(item).join('')}</footer>`
  }

  // ---- The live version, for try.html ----
  // root: an element holding a drawn screen whose .app takes the layers. get(): { option }.
  const live = (root, get) => {
    let layer = null, kind = null, query = '', sel = null, gTimer = null, toastTimer = null
    const app = () => root.querySelector('.app')
    const main = () => root.querySelector('.main')
    const close = () => {
      if (layer) layer.remove()
      layer = null; kind = null; query = ''; sel = null
      root.querySelector('.shot.is-focused')?.focus?.()
    }
    const toast = (text) => {
      root.querySelector('.ks-toast')?.remove()
      main().insertAdjacentHTML('beforeend', `<div class="sheet-toast ks-toast"><div class="toast is-alone" role="status"><span>${text}</span></div></div>`)
      clearTimeout(toastTimer)
      toastTimer = setTimeout(() => root.querySelector('.ks-toast')?.remove(), 2600)
    }
    const draw = () => {
      const option = get().option
      const html = kind === 'sheet' ? sheet({ option, query }) : palette({ option, query, sel })
      const input = layer && layer.querySelector('input')
      const caret = input ? input.selectionStart : null
      if (layer) layer.remove()
      app().insertAdjacentHTML('beforeend', html)
      layer = app().lastElementChild
      const next = layer.querySelector('input')
      next.focus()
      if (caret !== null) next.setSelectionRange(caret, caret)
      next.addEventListener('input', () => { query = next.value; sel = null; draw() })
      layer.querySelectorAll('.ks-tab').forEach((t) => t.addEventListener('click', () => open(t.dataset.tab === 'commands' ? 'palette' : 'sheet')))
      layer.querySelector('.ks-close')?.addEventListener('click', close)
      layer.querySelectorAll('.palette-row').forEach((r) => r.addEventListener('click', () => run(r.dataset.label)))
      layer.addEventListener('mousedown', (e) => { if (e.target === layer) close() })
      layer.querySelector('[aria-selected="true"].palette-row')?.scrollIntoView({ block: 'nearest' })
    }
    const open = (k) => {
      const keep = kind && (kind === 'sheet') !== (k === 'sheet') && get().option === 'c'
      kind = k
      if (!keep) { query = ''; sel = null }
      draw()
    }
    const run = (label) => {
      if (label === 'Keyboard shortcuts') { open('sheet'); return }
      close()
      toast(`${label}: not wired in this mockup.`)
    }
    const step = (d) => {
      const rows = [...layer.querySelectorAll('.palette-row')]
      if (!rows.length) return
      const i = Math.max(0, rows.findIndex((r) => r.getAttribute('aria-selected') === 'true'))
      sel = rows[(i + d + rows.length) % rows.length].dataset.label
      draw()
    }
    const resetBar = () => {
      clearTimeout(gTimer); gTimer = null
      const b = root.querySelector('footer.keys:not(.ks-foot)')
      if (b) b.outerHTML = bar(get().option)
    }
    const all = () => groups(get().option).flatMap((g) => g.rows)
    const onKey = (e) => {
      const option = get().option
      const k = e.key
      const mod = e.metaKey || e.ctrlKey
      if (mod && (k === 'k' || k === 'K')) {
        e.preventDefault()
        if (option === 'b') open('sheet')
        else if (kind === 'palette') close()
        else open('palette')
        return
      }
      if (mod && (k === 'j' || k === 'J') && option === 'b') { e.preventDefault(); kind === 'palette' ? close() : open('palette'); return }
      if (layer) {
        if (k === 'Escape') { e.preventDefault(); close(); return }
        if (kind === 'palette') {
          if (k === 'ArrowDown') { e.preventDefault(); step(1) }
          else if (k === 'ArrowUp') { e.preventDefault(); step(-1) }
          else if (k === 'Enter') { e.preventDefault(); const r = layer.querySelector('.palette-row[aria-selected="true"]'); if (r) run(r.dataset.label) }
          else if (k === '?' && option === 'c' && !query) { e.preventDefault(); open('sheet') }
        }
        return
      }
      if (mod || e.altKey) return
      if (e.target.closest && e.target.closest('input, textarea, select') ) return
      if (gTimer) {
        e.preventDefault()
        const target = { r: 'Roll list', c: 'Contact sheet', s: 'Settings', p: 'Profile' }[k.toLowerCase()]
        resetBar()
        if (target) toast(`Go to ${target}: not wired in this mockup.`)
        return
      }
      if (k === '?') { e.preventDefault(); open('sheet'); return }
      if (k === 'g' || k === 'G') {
        e.preventDefault()
        const b = root.querySelector('footer.keys')
        if (b) b.outerHTML = bar(option, 'g')
        gTimer = setTimeout(resetBar, 1500)
        return
      }
      const name = e.shiftKey && k.length === 1 ? `⇧${k.toUpperCase()}` : { ArrowRight: '→', ArrowLeft: '←', ArrowDown: '↓', ArrowUp: '↑', Enter: '⏎', Escape: 'Esc' }[k] || k.toUpperCase()
      const found = all().find((r) => r.keys.some((w) => w.length === 1 && w[0] === name))
      if (found) { e.preventDefault(); toast(`${found.label} (${name}): not wired in this mockup. Press ? for every key.`) }
    }
    document.addEventListener('keydown', onKey)
    return { open, close, redraw: () => { if (layer) draw(); resetBar() } }
  }

  return { PALETTE, groups, filter, matches, sheet, palette, bar, keysHtml, live }
})()
