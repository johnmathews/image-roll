/* The live prototype for 261213-keyboard-review-flow: the contact sheet, the shot detail and the
   large view of a drawn roll of 12 shots in 3 groups, where P, U, J, K, Z, E, Esc, Enter and
   Shift+E work. It draws in the markup of the components' previews, through ../shared/screen.js
   (window.IR), and its own pieces are in proto.css.

   Proto.mount(root, options) draws into `root` (a .device-screen) and returns a controller:
     options.advance   'a' next shot in order | 'b' next undecided shot | 'c' next in its group
     options.view      'a' the photo filling the app's window | 'b' the browser's full screen
                       (drawn, or real with options.realFullscreen) | 'c' the shot detail with
                       its side panel folded away
     options.end       'stay' | 'wrap': what P or U does on the last shot (options a and b)
     options.undo      'back' | 'stay': whether Z puts focus back on the shot it undid
     options.edit      'shift' | 'none': Edit's key once E is taken
     options.focus     the shot number focused at the start
     options.script    keys or actions run at the start, through the same code a press runs
     options.onEcho    called with a sentence that says what the last press did
   controller.key(event) takes a keydown from outside (try.html listens on the document). */
window.Proto = (() => {
  'use strict'
  const { glyph, btn, photoSvg } = window.IR

  const ROLL = '2026-12-11_x100vi_01'
  const GROUPS = [
    { name: 'Group 7', kind: 'Burst', time: '14:02', shots: [
      { no: 22, file: 'DSCF4127', photo: 'p2', score: 91, tag: 'pick' },
      { no: 23, file: 'DSCF4128', photo: 'p1', score: 88 },
      { no: 21, file: 'DSCF4126', photo: 'p3', score: 74, reasons: 'Soft' },
      { no: 24, file: 'DSCF4129', photo: 'p4', score: 41, reasons: 'Eyes closed' },
      { no: 25, file: 'DSCF4130', photo: 'p5', score: 38, reasons: 'Eyes closed · Soft' },
    ] },
    { name: 'Group 8', kind: 'Similar', time: '14:10', shots: [
      { no: 28, file: 'DSCF4133', photo: 'c1', score: 86, tag: 'pick' },
      { no: 27, file: 'DSCF4132', photo: 'c2', score: 79 },
      { no: 29, file: 'DSCF4134', photo: 'c3', score: 63, reasons: 'Flat depth' },
      { no: 30, file: 'DSCF4135', photo: 'c4', score: 55, reasons: 'Subject cut off' },
    ] },
    { name: 'Group 9', kind: 'Similar', time: '14:21', shots: [
      { no: 32, file: 'DSCF4137', photo: 's1', score: 84, tag: 'pick' },
      { no: 33, file: 'DSCF4138', photo: 's2', score: 77, formats: 'RAW' },
      { no: 31, file: 'DSCF4136', photo: 's3', score: 58, reasons: 'Busy background', formats: 'JPG' },
    ] },
  ]
  // The sheet's order: group by group, each group by rank, as the sheet draws it.
  const ORDER = GROUPS.flatMap((g, gi) => g.shots.map((s, i) => ({
    ...s, group: gi, rank: `${i + 1} of ${g.shots.length}`,
    where: `${g.name} · ${g.kind} · shot ${i + 1} of ${g.shots.length}`,
    place: `${g.name} · ${i + 1} of ${g.shots.length}`,
  })))
  const KEPT_AT_START = [22, 32]
  const TOAST_MS = 8000
  const NOTE_MS = 3000

  // ---- Small pieces ----
  const kbd = (k) => `<kbd>${k}</kbd>`
  const hint = (keys, label, off = false) =>
    `<span class="key caption"${off ? ' aria-disabled="true" title="Edit is coming."' : ''}>${keys.map(kbd).join('')}${label}</span>`
  const stateWord = (kept) => kept
    ? `<span class="state caption-strong" data-state="kept">${glyph.kept}Kept</span>`
    : `<span class="state caption" data-state="undecided">${glyph.undecided}Undecided</span>`
  const shotId = (s) => `<span class="shot-id code"><span class="shot-no">${s.no}</span><span class="shot-file">${s.file}</span></span>`
  const act = (html, name) => html.replace('type="button"', `type="button" data-act="${name}"`)
  const files = (s) => {
    const raw = [`${s.file}.RAF`, 'RAW · 37.2 MB'], jpg = [`${s.file}.JPG`, 'JPG · 11.8 MB']
    return s.formats === 'RAW' ? [raw] : s.formats === 'JPG' ? [jpg] : [raw, jpg]
  }
  const signals = (s) => [['Sharpness', 3], ['Subject', -2], ['Depth', -5], ['Aesthetics', -8]]
    .map(([name, d]) => [name, Math.max(0, Math.min(100, s.score + d))])

  function mount(root, options = {}) {
    const o = { advance: 'a', view: 'a', end: 'stay', undo: 'back', edit: 'shift', focus: 22, script: [], ...options }
    const st = {
      kept: new Set(KEPT_AT_START),
      focus: Math.max(0, ORDER.findIndex((s) => s.no === o.focus)),
      screen: 'sheet', // 'sheet' | 'detail' | 'large'
      folded: false, // option c: the shot detail with its side panel folded away
      from: null, // where E was pressed: { screen, folded }
      toast: null, // { text, undo }
      undo: [], // { no, was }
      noteUntil: 0, // option b, drawn: until when the browser's own message shows
    }
    let toastTimer = 0, noteTimer = 0
    const echo = (text) => o.onEcho && o.onEcho(text)
    const isPhone = () => root.clientWidth < 640
    const shot = () => ORDER[st.focus]
    const large = () => st.screen === 'large' || (st.screen === 'detail' && st.folded)

    // ---- Where focus goes after P or U (question 1) ----
    const firstUndecided = (from, to) => {
      for (let i = from; i < to; i++) if (!st.kept.has(ORDER[i].no)) return i
      return -1
    }
    function next(i) {
      const last = ORDER.length - 1
      if (o.advance === 'c') return i < last && ORDER[i + 1].group === ORDER[i].group ? i + 1 : i
      if (o.advance === 'b') {
        const after = firstUndecided(i + 1, ORDER.length)
        if (after >= 0) return after
        const before = o.end === 'wrap' ? firstUndecided(0, i) : -1
        return before >= 0 ? before : i
      }
      if (i < last) return i + 1
      const top = o.end === 'wrap' ? firstUndecided(0, i) : -1
      return top >= 0 ? top : i
    }
    const why = (from, to) => {
      if (to !== from) return `focus moved to ${ORDER[to].file}`
      if (o.advance === 'c' && from < ORDER.length - 1) return `focus stayed on ${ORDER[from].file}, the last shot of ${GROUPS[ORDER[from].group].name}`
      if (o.advance === 'b' && from < ORDER.length - 1) return `focus stayed on ${ORDER[from].file}: no undecided shot after it`
      return `focus stayed on ${ORDER[from].file}, the last shot`
    }

    // ---- Actions: every key and button goes through these ----
    function showToast(text, undo) {
      st.toast = { text, undo }
      clearTimeout(toastTimer)
      toastTimer = setTimeout(() => { st.toast = null; draw() }, TOAST_MS)
    }
    function decide(keep, key) {
      const s = shot(), was = st.kept.has(s.no), from = st.focus
      let what
      if (was === keep) {
        what = keep ? `${s.file} was kept already` : `${s.file} was undecided already, nothing changed`
      } else {
        if (keep) st.kept.add(s.no)
        else st.kept.delete(s.no)
        st.undo.push({ no: s.no, was })
        showToast(keep ? `Kept ${s.file}.` : `Cleared the keep on ${s.file}.`, true)
        what = keep ? `kept ${s.file}` : `cleared the keep on ${s.file}`
      }
      st.focus = next(from)
      echo(`${key}: ${what}; ${why(from, st.focus)}.`)
    }
    function undo() {
      const last = st.undo.pop()
      if (!last) { showToast('Nothing to undo.', false); echo('Z: nothing to undo.'); return }
      const s = ORDER.find((x) => x.no === last.no)
      if (last.was) st.kept.add(s.no)
      else st.kept.delete(s.no)
      showToast(`Undone. ${s.file} is ${last.was ? 'kept' : 'undecided'} again.`, false)
      if (o.undo === 'back') st.focus = ORDER.indexOf(s)
      echo(`Z: ${s.file} is ${last.was ? 'kept' : 'undecided'} again; ${o.undo === 'back' ? `focus went back to ${s.file}` : `focus stayed on ${shot().file}`}.`)
    }
    function move(d, key) {
      const to = Math.max(0, Math.min(ORDER.length - 1, st.focus + d))
      st.focus = to
      echo(`${key}: ${shot().file}.`)
    }
    function enterLarge() {
      st.from = { screen: st.screen, folded: st.folded }
      if (o.view === 'c') { st.screen = 'detail'; st.folded = true } else st.screen = 'large'
      if (o.view === 'b') {
        if (o.realFullscreen && root.requestFullscreen && !document.fullscreenElement) {
          root.requestFullscreen().catch(() => drawnNote())
        } else drawnNote()
      }
      echo(`E: ${shot().file} ${o.view === 'c' ? 'in the shot detail, its panel folded away' : 'full screen'}.`)
    }
    function drawnNote() {
      st.noteUntil = Date.now() + NOTE_MS
      clearTimeout(noteTimer)
      noteTimer = setTimeout(draw, NOTE_MS + 20)
      draw()
    }
    function leaveLarge(key) {
      const back = st.from || { screen: 'sheet', folded: false }
      st.screen = back.screen
      st.folded = back.folded
      st.from = null
      st.noteUntil = 0
      if (document.fullscreenElement === root) document.exitFullscreen().catch(() => {})
      echo(`${key}: back to the ${st.screen === 'sheet' ? 'contact sheet' : 'shot detail'}, ${shot().file} focused.`)
    }
    function edit(key) {
      showToast('Edit is coming. Nothing changed.', false)
      echo(`${key}: Edit is coming. Nothing changed.`)
    }

    const KEYS = {
      j: () => move(1, 'J'), arrowright: () => move(1, '→'),
      k: () => move(-1, 'K'), arrowleft: () => move(-1, '←'),
      p: () => decide(true, 'P'),
      u: () => decide(false, 'U'),
      z: () => undo(),
      enter: () => {
        if (st.screen !== 'sheet') return false
        st.screen = 'detail'; st.folded = false
        echo(`⏎: ${shot().file} opened in the shot detail.`)
      },
      escape: () => {
        if (large()) return leaveLarge('Esc')
        if (st.screen !== 'detail') return false
        st.screen = 'sheet'
        echo(`Esc: back to the contact sheet, ${shot().file} focused.`)
      },
      e: () => (large() ? leaveLarge('E') : enterLarge()),
      'shift+e': () => (o.edit === 'shift' ? edit('⇧E') : false),
    }
    const REPEATS = new Set(['j', 'k', 'arrowright', 'arrowleft'])

    function key(event) {
      if (event.metaKey || event.ctrlKey || event.altKey) return
      const name = (event.shiftKey && event.key.toLowerCase() === 'e' ? 'shift+e' : event.key.toLowerCase())
      const run = KEYS[name]
      if (!run) return
      event.preventDefault()
      if (event.repeat && !REPEATS.has(name)) return
      if (run() !== false) draw()
    }
    function press(name) {
      const run = {
        keep: () => decide(true, 'Keep shot'),
        clear: () => decide(false, 'Clear keep'),
        open: () => KEYS.enter(),
        back: () => KEYS.escape(),
        next: () => move(1, 'Next shot'),
        prev: () => move(-1, 'Previous shot'),
        undo: () => undo(),
        edit: () => edit('Edit shot'),
        large: () => enterLarge(),
        unlarge: () => leaveLarge('A click on the photo'),
      }[name]
      if (run && run() !== false) draw()
    }

    // ---- Drawing ----
    const keepBtn = (cls = 'secondary', o2 = {}) => st.kept.has(shot().no)
      ? act(btn('Clear keep', cls, o2), 'clear') : act(btn('Keep shot', cls, o2), 'keep')
    const toastHtml = (where) => {
      if (!st.toast) return ''
      const t = window.IR.toast(st.toast.text, st.toast.undo).replace('class="sheet-toast"', `class="${where}"`)
      return st.toast.undo ? act(t, 'undo') : t
    }
    const editHint = () => (o.edit === 'shift' ? hint(['⇧E'], 'Edit', true) : '')
    const sheetKeys = () => `<footer class="keys">${hint(['J', 'K'], 'Move')}${hint(['P'], 'Keep')}${hint(['U'], 'Clear')}${hint(['E'], 'Full screen')}${hint(['⏎'], 'Open')}${editHint()}${hint(['⌘K'], 'Commands')}</footer>`
    const detailKeys = () => st.folded
      ? `<footer class="keys">${hint(['J', 'K'], 'Next and previous')}${hint(['P'], 'Keep')}${hint(['U'], 'Clear')}${hint(['E', 'Esc'], 'Back')}${editHint()}${hint(['⌘K'], 'Commands')}</footer>`
      : `<footer class="keys">${hint(['J', 'K'], 'Next and previous')}${hint(['P'], 'Keep')}${hint(['U'], 'Clear')}${hint(['E'], 'Full screen')}${hint(['Esc'], 'Back')}${editHint()}${hint(['⌘K'], 'Commands')}</footer>`

    function tile(s) {
      const html = window.IR.shot({
        ...s, state: st.kept.has(s.no) ? 'kept' : 'undecided', focused: s === shot(),
      })
      return html.replace('<article class="shot', `<article data-no="${s.no}" class="shot`)
    }
    function sheet() {
      const kept = st.kept.size
      const head = `<header class="head">
<div class="head-title"><span class="crumb caption">Contact sheet</span><h1 class="head-name title-1">${ROLL}</h1></div>
<ul class="counts caption"><li><b class="title-3">${ORDER.length}</b>shots</li><li class="is-kept">${glyph.kept}<b class="title-3">${kept}</b>kept</li><li><b class="title-3">${ORDER.length - kept}</b>undecided</li></ul>
${btn('Approve roll', 'primary')}
</header>`
      const groups = GROUPS.map((g, gi) => {
        const shots = ORDER.filter((s) => s.group === gi)
        return `<section class="group" style="--n:${shots.length}"><header class="group-head"><h3 class="title-3">${g.name}</h3><span class="group-meta caption">${g.kind} · ${shots.length} shots · ${g.time}</span></header>${shots.map(tile).join('')}</section>`
      }).join('')
      const touch = `<div class="touch">${keepBtn()}${act(btn('Open shot'), 'open')}${act(btn('Edit shot', 'secondary', { attrs: 'aria-disabled="true"' }), 'edit')}</div>`
      return `${head}<div class="sheet" data-part="sheet">${groups}</div>${sheetKeys()}${touch}${toastHtml('sheet-toast')}`
    }
    function detail() {
      const s = shot(), kept = st.kept.has(s.no), i = st.focus
      const nav = `<div class="shot-nav">${act(btn('Previous shot', 'secondary', { attrs: i === 0 ? 'disabled' : '' }), 'prev')}<span class="shot-nav-where caption">${s.rank}</span>${act(btn('Next shot', 'secondary', { attrs: i === ORDER.length - 1 ? 'disabled' : '' }), 'next')}</div>`
      const reasons = s.reasons ? `<ul class="reasons-list">${s.reasons.split(' · ').map((r) => `<li>${r}</li>`).join('')}</ul>` : '<p>No problems found.</p>'
      const editKey = o.edit === 'shift' ? '⇧E' : null
      const folded = st.folded
      return `<div class="detail${folded ? ' is-folded' : ''}">
<header class="detail-head">
${act(btn('Back to contact sheet', 'quiet', { key: 'Esc' }), 'back')}
${folded ? `<span class="folded-id">${shotId(s)}${stateWord(kept)}</span>` : ''}
<p class="detail-where caption">${s.where}</p>
</header>
<div class="detail-body">
<div class="detail-main"><figure class="detail-photo" data-act="${folded ? 'unlarge' : 'large'}"><div class="photo">${photoSvg(s.photo)}</div><span class="tag at-bottom code-small">${s.formats || 'RAW+JPG'}</span></figure>${nav}</div>
<aside class="detail-side" aria-label="About this shot">
<div class="detail-title"><h1 class="title-1"><span class="shot-no">${s.no}</span>${s.file}</h1>
<div class="cap-row">${stateWord(kept)}${s.tag === 'pick' ? '<span class="tag tag-pick label-small">Pick</span>' : ''}</div></div>
<dl class="facts"><div><dt class="caption">Score</dt><dd class="code">${s.score}</dd></div><div><dt class="caption">Rank in its group</dt><dd class="code">${s.rank}</dd></div></dl>
<section><h2 class="detail-h caption">Reasons</h2>${reasons}</section>
<section><h2 class="detail-h caption">Signals</h2><dl class="facts">${signals(s).map(([n, v]) => `<div><dt>${n}</dt><dd class="code">${v}</dd></div>`).join('')}</dl></section>
<section><h2 class="detail-h caption">Files</h2><ul class="files">${files(s).map(([n, k]) => `<li><span class="code">${n}</span><span class="caption">${k}</span></li>`).join('')}</ul></section>
<div class="detail-actions">${act(btn('Keep shot', 'secondary', { key: 'P' }), 'keep')}${act(btn('Clear keep', 'secondary', { key: 'U', attrs: kept ? '' : 'disabled' }), 'clear')}${act(btn('Edit shot', 'secondary', { key: editKey, attrs: 'aria-disabled="true"' }), 'edit')}</div>
</aside>
</div>
${detailKeys()}
<div class="touch">${keepBtn()}${act(btn('Edit shot', 'secondary', { attrs: 'aria-disabled="true"' }), 'edit')}</div>
${toastHtml('sheet-toast')}
</div>`
    }
    function largeView() {
      const s = shot(), kept = st.kept.has(s.no)
      const note = o.view === 'b' && Date.now() < st.noteUntil
        ? '<div class="browser-note" aria-hidden="true">Press <kbd>Esc</kbd> to exit full screen</div>' : ''
      return `<div class="large" role="dialog" aria-label="${s.file}, full screen">
${note}
<div class="large-stage"><div class="large-photo" data-act="unlarge"><div class="photo">${photoSvg(s.photo)}</div></div></div>
<footer class="large-bar">
<span class="large-id">${shotId(s)}${stateWord(kept)}<span class="caption large-where">${s.place}</span></span>
<span class="large-keys">${hint(['J', 'K'], 'Next and previous')}${hint(['P'], 'Keep')}${hint(['U'], 'Clear')}${hint(['E', 'Esc'], 'Back')}</span>
</footer>
${toastHtml('large-toast')}
</div>`
    }

    function draw() {
      const old = root.querySelector('[data-part="sheet"]')
      const top = old ? old.scrollTop : 0
      const main = st.screen === 'sheet' || (st.screen === 'large' && (st.from?.screen ?? 'sheet') === 'sheet')
        ? sheet() : detail()
      root.innerHTML = window.IR.app({ main, status: `${ORDER.length} shots · in review` }) + (st.screen === 'large' ? largeView() : '')
      root.dataset.screen = st.screen
      const list = root.querySelector('[data-part="sheet"]')
      if (list) { list.scrollTop = top; reveal(list) }
    }
    // Scroll the sheet just enough to show the focused shot, as the app does. The screen may be
    // drawn scaled, so the distances are measured in the sheet's own pixels.
    function reveal(list) {
      const el = list.querySelector('.shot.is-focused')
      if (!el) return
      const box = list.getBoundingClientRect(), r = el.getBoundingClientRect()
      const scale = box.height / list.offsetHeight || 1
      const pad = 12
      // The toast sits over the bottom of the sheet: the focused shot scrolls clear of it.
      const toast = root.querySelector('.sheet-toast')
      const floor = toast ? Math.min(list.clientHeight, (toast.getBoundingClientRect().top - box.top) / scale) : list.clientHeight
      const top = (r.top - box.top) / scale, bottom = (r.bottom - box.top) / scale
      if (top < pad) list.scrollTop += top - pad
      else if (bottom > floor - pad) list.scrollTop += Math.min(top - pad, bottom - floor + pad)
    }

    root.addEventListener('click', (event) => {
      const target = event.target.closest('[data-act]')
      // A redraw replaces the pressed button, so the screen takes focus back to keep the keys.
      root.focus({ preventScroll: true })
      if (target && root.contains(target)) {
        if (target.disabled) return
        press(target.dataset.act)
        return
      }
      const t = event.target.closest('[data-no]')
      if (!t) return
      const i = ORDER.findIndex((s) => s.no === Number(t.dataset.no))
      if (i === st.focus) { KEYS.enter(); draw(); return }
      st.focus = i
      echo(`${isPhone() ? 'A tap' : 'A click'}: focus on ${shot().file}. ${isPhone() ? 'A second tap' : 'A second click'} opens it.`)
      draw()
    })
    root.addEventListener('keydown', key)
    document.addEventListener('fullscreenchange', () => {
      if (!document.fullscreenElement && st.screen === 'large' && o.view === 'b') { leaveLarge('Esc'); draw() }
    })

    draw()
    for (const step of o.script) {
      if (typeof step === 'string' && step.startsWith('press:')) press(step.slice(6))
      else key(new KeyboardEvent('keydown', { key: step === 'E' ? 'e' : step, shiftKey: step === 'E' }))
    }
    return { key, press, draw }
  }

  return { mount, ORDER, GROUPS }
})()
