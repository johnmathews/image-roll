/* The search panel that / opens (mockup 261213-search), written once. index.html draws its
   stills with SR.panel(state); try.html runs it live with SR.live(host). The data stands in for
   what the server would send: shots from the catalogue, passages from the documentation server's
   semantic search (image-roll's own docs only), and an answer from its chat. The passages are the
   real words of docs/analysis.md and docs/promote-upload.md, as search_docs returned them on
   2026-12-13, with markdown tables flattened to " · ". Needs screen.js (window.IR) first. */
window.SR = (() => {
  'use strict'
  const { glyph, btn, photoSvg } = window.IR

  // ---- The rolls and their shots, as the catalogue would hold them ----
  const ROLL = '2026-12-11_x100vi_01'
  const ROLLS = [
    [ROLL, '48 shots · in review'],
    ['2026-12-09_iphone_01', '112 shots · in review'],
    ['2026-12-02_x100vi_02', '36 shots · closed'],
    ['2026-11-28_x100vi_01', '81 shots · closed'],
  ]
  const CAMERA = { x100vi: 'FUJIFILM X100VI', iphone: 'Apple iPhone 15 Pro' }
  // [no, file, photo, state, score, reasons, group, time, pick]
  const S = (roll, date, cam, list) => list.map(([no, file, photo, state, score, reasons, group, time, pick]) =>
    ({ roll, date, camera: CAMERA[cam], no, file, photo, state, score, reasons: reasons ? reasons.split(' · ') : [], group, time, pick: !!pick }))
  const HERE = S(ROLL, '2026-12-11', 'x100vi', [
    [22, 'DSCF4127', 'p2', 'kept', 91, '', 'Group 7', '14:02', 1],
    [23, 'DSCF4128', 'p1', 'undecided', 88, '', 'Group 7', '14:02'],
    [21, 'DSCF4126', 'p3', 'undecided', 74, 'Soft', 'Group 7', '14:02'],
    [24, 'DSCF4129', 'p4', 'undecided', 12, 'Blurry', 'Group 7', '14:02'],
    [25, 'DSCF4130', 'p5', 'undecided', 31, 'Soft · Highlights clipped', 'Group 7', '14:02'],
    [28, 'DSCF4133', 'c1', 'undecided', 86, '', 'Group 8', '14:10', 1],
    [27, 'DSCF4132', 'c2', 'kept', 79, '', 'Group 8', '14:10'],
    [29, 'DSCF4134', 'c3', 'undecided', 63, 'Shadows crushed', 'Group 8', '14:11'],
    [30, 'DSCF4135', 'c4', 'undecided', 9, 'Blurry', 'Group 8', '14:11'],
    [32, 'DSCF4137', 's1', 'kept', 84, '', 'Group 9', '14:21', 1],
    [33, 'DSCF4138', 's2', 'undecided', 84, 'Exact duplicate', 'Group 9', '14:21'],
    [31, 'DSCF4136', 's3', 'undecided', 4, 'Blurry', 'Group 9', '14:21'],
    [36, 'DSCF4141', 'p3', 'undecided', 3, 'Blurry', 'Group 11', '14:40'],
    [41, 'DSCF4146', 'c2', 'undecided', 11, 'Blurry', 'Group 13', '15:02'],
    [44, 'DSCF4149', 'v1', 'video', null, '', 'Group 14', '15:09'],
  ])
  const ELSEWHERE = [
    ...S('2026-12-09_iphone_01', '2026-12-09', 'iphone', [
      [18, 'IMG_0412', 'c3', 'undecided', 7, 'Blurry', 'Group 4', '10:14'],
      [61, 'IMG_0455', 's1', 'undecided', 10, 'Blurry · Shadows crushed', 'Group 19', '17:48'],
      [62, 'IMG_0456', 's2', 'kept', 82, '', 'Group 19', '17:48', 1],
    ]),
    ...S('2026-12-02_x100vi_02', '2026-12-02', 'x100vi', [
      [9, 'DSCF3988', 'p4', 'rejected', 6, 'Blurry', 'Group 3', '11:31'],
      [14, 'DSCF3993', 'p2', 'kept', 90, '', 'Group 5', '11:52', 1],
    ]),
  ]
  const ALL = [...HERE, ...ELSEWHERE]

  // ---- The words a shot can be found by: what image-roll already knows ----
  // The analysis's reasons (docs/analysis.md §4, §5), the two states, the two suggestions, and
  // "Rejected" on an approved roll.
  const REASONS = ['Blurry', 'Soft', 'Exact duplicate', 'Highlights clipped', 'Shadows crushed']
  const ALIASES = { duplicate: 'Exact duplicate', clipped: 'Highlights clipped', highlights: 'Highlights clipped', crushed: 'Shadows crushed', shadows: 'Shadows crushed' }
  const QUESTION = /^(how|what|why|when|where|which|who|does|do|is|are|can|should|will)\b/i
  const isQuestion = (q) => QUESTION.test(q.trim()) || q.trim().endsWith('?') || q.trim().split(/\s+/).length >= 4

  const signalOf = (q) => {
    const w = q.trim().toLowerCase()
    if (!w) return null
    const reason = REASONS.find((r) => r.toLowerCase() === w) || ALIASES[w]
    if (reason) return { why: reason, test: (s) => s.reasons.includes(reason) }
    if (w === 'kept') return { why: 'Kept', test: (s) => s.state === 'kept' }
    if (w === 'undecided') return { why: 'Undecided', test: (s) => s.state === 'undecided' }
    if (w === 'rejected') return { why: 'Rejected', test: (s) => s.state === 'rejected' }
    if (w === 'pick') return { why: 'Pick', test: (s) => s.pick }
    if (w === 'video' || w === 'videos') return { why: 'Video', test: (s) => s.state === 'video' }
    return null
  }
  const matchShots = (q, scope) => {
    const w = q.trim().toLowerCase().replace(/\s+/g, ' ')
    if (w.length < 2 || isQuestion(q)) return { list: [], why: null, elsewhere: 0 }
    const sig = signalOf(w)
    const test = sig ? sig.test : (s) => s.file.toLowerCase().includes(w) || s.date.startsWith(w) || s.time === w || s.camera.toLowerCase().includes(w) || s.camera.toLowerCase().replace(/\s/g, '').includes(w.replace(/\s/g, ''))
    const here = HERE.filter(test)
    const all = ALL.filter(test)
    return { list: scope === 'all' ? all : here, why: sig && sig.why, elsewhere: all.length - here.length }
  }

  // ---- The documentation server: passages for a query, and the chat's answer ----
  const P = (title, path, snippet, url) => ({ title, path, snippet, url })
  const SHARPNESS = [
    P('Analysis', '4. Signals', 'sharpness · variance of the 4-neighbour Laplacian of the greyscale frame · value / (value + 100) · “Soft” below a score of 0.15, which §5 trims to the band above the blur floor', 'docs/analysis.md#4-signals'),
    P('Analysis', '4. Signals', 'The store keeps each reading per shot (value, score and reasons), so ranking needs no image. Sharpness covers the whole frame. Measuring it inside the subject needs a saliency model, which is a later plan.', 'docs/analysis.md#4-signals'),
    P('Analysis', '5. Scoring and the tuning file › 5.1 Blurry and Soft', 'One sharpness score gives one word. A score exactly at blur_floor is “Soft”. A score exactly at 0.15 has neither.', 'docs/analysis.md#51-blurry-and-soft'),
    P('Analysis', '5. Scoring and the tuning file', 'blur_floor · a sharpness score from 0 to 1 (default 0.05). A frame below it is “Blurry” and a suggested skip · on --rerank and analyse', 'docs/analysis.md#5-scoring-and-the-tuning-file'),
  ]
  const BLURRY = [SHARPNESS[2], SHARPNESS[3]]
  const DELETED = [
    P('Promote and upload', '15. The sweep', 'image-roll sweep is the only code that deletes a photo for good. image-roll-sweep.timer runs it once a day. Run by hand it does the same.', 'docs/promote-upload.md#15-the-sweep'),
    P('Promote and upload', '15. The sweep › 15.1 One run', 'A roll closed in phase 2 has its files set aside at that moment, so they are due 14 days later, never in the same run.', 'docs/promote-upload.md#151-one-run'),
  ]
  const passages = (q) => {
    const w = q.toLowerCase()
    if (/sharp|blur floor|laplacian|soft|score/.test(w)) return SHARPNESS
    if (/blur/.test(w)) return BLURRY
    if (/delet|sweep|14 days|reject|set aside/.test(w)) return DELETED
    return []
  }
  const SOURCES = [SHARPNESS[0], SHARPNESS[3], SHARPNESS[2]]
  // The chat's answer as it streams: paragraphs of [text, citation] pieces.
  const ANSWER = [
    [['Sharpness is measured on each shot’s cached preview, reduced to at most 1024 px and turned to greyscale. The raw value is the variance of the 4-neighbour Laplacian, and the score is ', 0], ['<code>value / (value + 100)</code>', 0], [', so it runs from 0 towards 1.', 1]],
    [['Below the blur floor, 0.05 by default and set in ', 0], ['<code>10_cull/weights.json</code>', 0], [', a shot reads “Blurry” and is a suggested skip.', 2], [' From the floor up to 0.15 it reads “Soft”.', 3]],
    [['Sharpness covers the whole image. Measuring it inside the subject needs a saliency model, which is a later plan.', 1]],
  ]
  const answerWords = ANSWER.flatMap((para) => para.flatMap(([t]) => (t.startsWith('<') ? [t] : t.split(/(?<= )/)))).length
  // The answer's HTML with the first `n` words written.
  const answerHtml = (n = Infinity) => {
    let left = n
    const out = []
    for (const para of ANSWER) {
      if (left <= 0) break
      let html = ''
      for (const [text, cite] of para) {
        if (left <= 0) break
        const words = text.startsWith('<') ? [text] : text.split(/(?<= )/)
        const take = words.slice(0, left)
        left -= take.length
        html += take.join('')
        if (take.length === words.length && cite) html += `\u2060<a class="sr-cite" href="#source-${cite}" title="${SOURCES[cite - 1].title} · ${SOURCES[cite - 1].path}">[${cite}]</a>`
      }
      out.push(`<p class="body">${html}</p>`)
    }
    return out.join('')
  }

  // ---- The rows ----
  const esc = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;')
  const WORDS = { kept: 'Kept', undecided: 'Undecided', video: 'Video', rejected: 'Rejected' }
  const stateWord = (st) => `<span class="state ${st === 'kept' ? 'caption-strong' : 'caption'}" data-state="${st}">${st === 'kept' || st === 'undecided' ? glyph[st] : ''}${WORDS[st]}</span>`
  const shotRow = (s, scope, why) => {
    const where = [scope === 'all' ? `<span class="code">${s.roll}</span>` : null, s.group, s.time].filter(Boolean).join(' · ')
    const reasons = s.reasons.length ? ` · ${s.reasons.map((r) => (r === why ? `<span class="sr-why">${r}</span>` : r)).join(' · ')}` : ''
    const pick = s.pick && s.state !== 'kept' ? ' · Pick' : ''
    const thumb = s.state === 'rejected' ? '<span class="sr-thumb"><span class="sr-thumb-note">Set aside</span></span>' : `<span class="sr-thumb">${photoSvg(s.photo)}</span>`
    return { kind: 'shot', label: `Open ${s.file}`, html: `${thumb}<span class="sr-shot-text"><span class="code"><span class="shot-no">${s.no}</span><span class="shot-file">${s.file}</span></span><span class="caption sr-sub">${where}${reasons}${pick}</span></span>${stateWord(s.state)}` }
  }
  const docRow = (p) => ({ kind: 'doc', html: `<span class="sr-doc-text"><span class="sr-doc-head"><span>${p.title}</span><span class="caption sr-sub">${p.path}</span></span><span class="caption sr-snippet">${p.snippet}</span></span>` })
  const askRow = (q) => ({ kind: 'ask', html: `<span>Ask: ${esc(q.trim())}</span><span class="palette-meta caption">Written answer</span>` })
  const plain = (kind, text, meta = '') => ({ kind, html: `<span>${text}</span>${meta ? `<span class="palette-meta caption">${meta}</span>` : ''}` })
  const heading = (text) => ({ html: `<li class="palette-h caption" role="presentation">${text}</li>` })
  const line = (html) => ({ html })
  const SHOWN = 6

  // ---- What a query finds, by option ----
  // st: { option 'A'|'B'|'C', q, sel, docs 'ok'|'down'|'off', scope 'roll'|'all', showAll, tab,
  //       answer: null | { n (words written), done }, recent (bool), id }
  const parse = (st) => {
    if (st.option !== 'C') return { q: st.q, only: null }
    const m = st.q.match(/^\s*(docs|shots):\s*/i)
    return m ? { q: st.q.slice(m[0].length), only: m[1].toLowerCase() } : { q: st.q, only: null }
  }
  const items = (st) => {
    const { q, only } = parse(st)
    const docsOn = st.docs !== 'off'
    const out = []
    if (!q.trim()) {
      if (st.recent) {
        out.push(heading('Recent'))
        const recent = docsOn ? ['blurry', 'how does the blur floor work', 'DSCF4133'] : ['blurry', 'DSCF4133', '2026-12-09']
        recent.forEach((r) => out.push(plain('recent', esc(r))))
      }
      out.push(line(`<li class="sr-try caption" role="presentation"><p class="sr-sub">Search by</p><ul>
<li>File name: <span class="code">DSCF4127</span></li>
<li>Date: <span class="code">2026-12-11</span></li>
<li>Camera: <span class="code">X100VI</span></li>
<li>Reason or state: <span>Blurry, Soft, Exact duplicate, Kept</span></li>
${docsOn ? '<li>A question about image-roll: <span>how is a shot scored</span></li>' : ''}
</ul></li>`))
      return { out, counts: { shots: 0, docs: 0 } }
    }
    const question = isQuestion(q)
    const shots = matchShots(q, st.scope)
    const docs = docsOn && st.docs === 'ok' ? passages(q) : []
    const canAsk = st.docs === 'ok' && (question || docs.length > 0)
    const wantShots = only !== 'docs'
    const wantDocs = docsOn && only !== 'shots'
    const counts = { shots: shots.list.length, docs: docs.length }

    const shotPart = () => {
      if (!shots.list.length && !(st.scope === 'roll' && shots.elsewhere)) return []
      const part = [heading(st.scope === 'all' ? 'Shots in all rolls' : 'Shots in this roll')]
      const list = st.showAll ? shots.list : shots.list.slice(0, SHOWN)
      list.forEach((s) => part.push(shotRow(s, st.scope, shots.why)))
      if (list.length < shots.list.length) part.push(plain('more', `Show all ${shots.list.length} shots`))
      if (st.scope === 'roll' && shots.elsewhere) part.push(plain('scope', 'Search all rolls', `${shots.elsewhere} more ${shots.elsewhere === 1 ? 'match' : 'matches'}`))
      return part
    }
    const docPart = (withAsk) => {
      if (st.docs === 'down') return [heading('Docs'), line(`<li class="sr-down body" role="presentation">${glyph.error}<span>The documentation server didn’t answer, so no docs are listed.</span></li>`)]
      if (!docs.length && !withAsk) return []
      const part = [heading('Docs')]
      docs.forEach((p) => part.push(docRow(p)))
      if (withAsk) part.push(askRow(q))
      return part
    }

    if (st.option === 'B') {
      const tab = st.tab || (question && wantDocs ? 'docs' : 'shots')
      if (tab === 'docs') {
        if (st.docs === 'down') out.push(...docPart(false).slice(1))
        else {
          if (canAsk) out.push(askRow(q))
          docs.forEach((p) => out.push(docRow(p)))
        }
      } else out.push(...shotPart())
      return { out, counts, tab }
    }

    // A, and C without a prefix: the Ask row on top when the query reads like a question, then
    // Shots, then Docs. A query that is no question can still be asked from the end of Docs.
    const askTop = canAsk && question && wantDocs
    if (askTop) out.push(askRow(q))
    if (wantShots) out.push(...shotPart())
    if (wantDocs) out.push(...docPart(canAsk && !askTop))
    return { out, counts }
  }

  // ---- The panel ----
  const field = (st) => {
    const docsOn = st.docs !== 'off'
    const placeholder = docsOn ? 'how is a shot scored' : 'DSCF4127'
    return `<div class="palette-search">
<label class="caption" for="${st.id}-q">Search</label>
<div class="sr-field-row"><input id="${st.id}-q" class="body${st.live ? '' : ' is-focus'}" type="text" value="${esc(st.q)}" placeholder="${placeholder}" autocomplete="off" spellcheck="false" role="combobox" aria-expanded="true" aria-controls="${st.id}-list">${btn('Close', 'quiet', { cls: 'sr-close' })}</div>
${st.option === 'C' ? `<p class="caption sr-sub sr-hint">Start with <code>shots:</code>${docsOn ? ' or <code>docs:</code>' : ''} to search one kind</p>` : ''}
</div>`
  }
  const tabs = (st, found) => st.option !== 'B' || !parse(st).q.trim() ? '' : `<div class="sr-tabs" role="tablist" aria-label="Kind">
<button class="sr-tab" role="tab" type="button" data-tab="shots" aria-selected="${found.tab === 'shots'}">Shots <span class="code">${found.counts.shots}</span></button>
${st.docs !== 'off' ? `<button class="sr-tab" role="tab" type="button" data-tab="docs" aria-selected="${found.tab === 'docs'}">Docs <span class="code">${st.docs === 'down' ? '–' : found.counts.docs}</span></button>` : ''}
</div>`
  const ACTION = { shot: 'Open shot', doc: 'Open in a new tab', ask: 'Ask', more: 'Show all', scope: 'Search all rolls', recent: 'Search' }
  const key = (keys, label) => `<span class="key caption">${keys.map((k) => `<kbd>${k}</kbd>`).join('')}${label}</span>`
  const foot = (parts) => `<footer class="keys">${parts.join('')}</footer>`

  const list = (st) => {
    const found = items(st)
    const selectable = found.out.filter((r) => r.kind)
    const sel = Math.max(0, Math.min(st.sel || 0, selectable.length - 1))
    let i = 0
    const html = found.out.map((r) => {
      if (!r.kind) return r.html
      const me = i++
      return `<li class="palette-row sr-${r.kind}" role="option" data-i="${me}" aria-selected="${me === sel}">${r.html}</li>`
    }).join('')
    const { q } = parse(st)
    const none = q.trim() && !selectable.length && !found.out.length
      ? `<p class="palette-none">${st.docs === 'off' ? `No shot matches “${esc(q.trim())}”.` : `No shot or doc matches “${esc(q.trim())}”.`}</p>` : ''
    const body = none || `<ul class="palette-list" id="${st.id}-list" role="listbox" aria-label="Results">${html}</ul>`
    const row = selectable[sel]
    const keys = [key(['↑', '↓'], 'Move')]
    if (row) keys.push(key(['⏎'], ACTION[row.kind]))
    if (st.option === 'B' && found.tab) keys.push(key(['Tab'], found.tab === 'shots' ? 'Docs' : 'Shots'))
    keys.push(key(['Esc'], 'Close'))
    return { html: tabs(st, found) + body, foot: foot(keys), rows: selectable, sel, tab: found.tab }
  }

  const answer = (st) => {
    const a = st.answer
    const n = a.done ? Infinity : a.n
    const sources = a.done ? `<ul class="sr-sources" role="listbox" aria-label="Sources">
<li class="palette-h caption" role="presentation">Sources</li>
${SOURCES.map((p, k) => `<li class="palette-row sr-doc" id="source-${k + 1}" role="option" data-i="${k}" aria-selected="${k === (st.sel || 0)}"><span class="sr-doc-text"><span class="sr-doc-head"><span><span class="sr-cite-no">${k + 1}</span>${p.title}</span><span class="caption sr-sub">${p.path}</span></span></span></li>`).join('')}
</ul>` : `<div class="sr-writing"><p class="caption sr-sub" role="status">Writing the answer…</p>${btn('Stop', 'secondary', { small: true })}</div>`
    const html = `<div class="sr-answer" aria-live="polite">
<div class="sr-answer-head"><p class="caption sr-sub">Answer from the documentation server</p><p class="label">${esc(parse(st).q.trim())}</p></div>
<div class="sr-answer-body">${answerHtml(n)}</div>
${sources}
</div>`
    const keys = a.done ? [key(['↑', '↓'], 'Move'), key(['⏎'], 'Open in a new tab'), key(['Esc'], 'Back to results')] : [key(['Esc'], 'Stop')]
    return { html, foot: foot(keys), rows: a.done ? SOURCES.map(() => ({ kind: 'source' })) : [] }
  }

  const DEFAULTS = { option: 'A', q: '', sel: 0, docs: 'ok', scope: 'roll', showAll: false, tab: null, answer: null, recent: true, id: 'sr' }
  const body = (st) => (st.answer ? answer(st) : list(st))
  // A still: the whole panel's HTML, in its layer.
  const panel = (o) => {
    const st = { ...DEFAULTS, ...o }
    const b = body(st)
    return `<div class="sr-layer"><div class="palette" role="dialog" aria-label="Search">${field(st)}<div class="sr-body" style="display:contents">${b.html}</div>${b.foot}</div></div>`
  }

  // ---- Live: / opens it, typing searches, the arrows move, ⏎ acts, Esc closes ----
  const live = (host, o = {}) => {
    const st = { ...DEFAULTS, id: 'live', live: true, ...o }
    let timer = null
    let open = false
    const layer = document.createElement('div')
    layer.className = 'sr-layer'
    layer.hidden = true
    host.append(layer)
    const stopStream = () => { clearInterval(timer); timer = null }
    const draw = () => {
      const b = body(st)
      const pal = layer.querySelector('.palette')
      pal.querySelector('.sr-body').innerHTML = b.html
      pal.querySelector('footer')?.remove()
      pal.insertAdjacentHTML('beforeend', b.foot)
      st.sel = 'sel' in b ? b.sel : st.sel
      st._rows = b.rows
      pal.querySelector('[aria-selected="true"][data-i]')?.scrollIntoView({ block: 'nearest' })
    }
    const build = () => {
      layer.innerHTML = `<div class="palette" role="dialog" aria-label="Search">${field(st)}<div class="sr-body" style="display:contents"></div></div>`
      const input = layer.querySelector('input')
      input.addEventListener('input', () => { st.q = input.value; st.sel = 0; st.showAll = false; st.tab = null; st.answer = null; stopStream(); draw() })
      draw()
    }
    const toast = (text) => {
      host.querySelector('.sr-toast')?.remove()
      host.insertAdjacentHTML('beforeend', '<div class="sheet-toast sr-toast"><div class="toast is-alone" role="status"><span></span></div></div>')
      host.querySelector('.sr-toast span').textContent = text
      setTimeout(() => host.querySelector('.sr-toast')?.remove(), 2600)
    }
    const act = () => {
      const row = (st._rows || [])[st.sel]
      if (!row) return
      if (row.kind === 'ask') {
        st.answer = { n: 0, done: false }; st.sel = 0
        timer = setInterval(() => { st.answer.n += 1; if (st.answer.n >= answerWords) { st.answer.done = true; stopStream() } draw() }, 45)
        return draw()
      }
      if (row.kind === 'more') { st.showAll = true; return draw() }
      if (row.kind === 'scope') { st.scope = 'all'; st.sel = 0; return draw() }
      if (row.kind === 'recent') {
        const text = layer.querySelectorAll('[data-i]')[st.sel].textContent
        st.q = text; layer.querySelector('input').value = text; st.sel = 0; return draw()
      }
      if (row.kind === 'shot') { close(); return toast(`In the app: ${row.label.replace('Open ', '')} opens in the shot view.`) }
      if (row.kind === 'doc' || row.kind === 'source') return toast('In the app: the doc opens in the documentation web app, in a new tab.')
    }
    layer.addEventListener('click', (e) => {
      if (e.target.closest('.sr-close')) return close()
      if (e.target.closest('.sr-writing .btn')) { stopStream(); st.answer = null; return draw() }
      const tab = e.target.closest('[data-tab]')
      if (tab) { st.tab = tab.dataset.tab; st.sel = 0; draw(); return layer.querySelector('input').focus() }
      const row = e.target.closest('[data-i]')
      if (row) { st.sel = Number(row.dataset.i); act(); layer.querySelector('input').focus() }
    })
    const openIt = () => { open = true; layer.hidden = false; build(); layer.querySelector('input').focus() }
    const close = () => { open = false; stopStream(); layer.hidden = true; st.answer = null }
    document.addEventListener('keydown', (e) => {
      const typing = e.target.closest && e.target.closest('input, textarea, select')
      if (!open) {
        if (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); openIt() }
        return
      }
      const n = (st._rows || []).length
      if (e.key === 'Escape') {
        e.preventDefault()
        if (st.answer) { stopStream(); st.answer = null; st.sel = 0; return draw() }
        return close()
      }
      if (e.key === 'ArrowDown' && n) { e.preventDefault(); st.sel = (st.sel + 1) % n; return draw() }
      if (e.key === 'ArrowUp' && n) { e.preventDefault(); st.sel = (st.sel - 1 + n) % n; return draw() }
      if (e.key === 'Enter') { e.preventDefault(); return act() }
      if (e.key === 'Tab' && st.option === 'B' && !st.answer) {
        e.preventDefault()
        const b = body(st)
        st.tab = b.tab === 'docs' ? 'shots' : 'docs'; st.sel = 0
        if (st.docs === 'off') st.tab = 'shots'
        return draw()
      }
    })
    return {
      open: openIt, close,
      set(o2) { Object.assign(st, o2, { sel: 0, tab: null, answer: null, showAll: false }); stopStream(); if (open) build() },
    }
  }

  return { ROLL, ROLLS, HERE, panel, live, answerWords, isQuestion }
})()
