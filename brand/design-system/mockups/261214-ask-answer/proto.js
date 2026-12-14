// The Ask answer of the / search panel, drawn from one state. Static data only: nothing is read
// from the page's address. Used by index.html for the stills and by try.html to play it live.
(() => {
  // Your question on the guest, 2026-12-14 15:10:51 CET, as the documentation server logged it.
  const QUESTION = 'would my files be backed up if i use this app?'
  const EVENTS = [
    { at: 0.0, step: 'asking' },
    { at: 1.4, step: 'searching', words: 'backup files storage' },
    { at: 13.1, step: 'searching', words: 'backup strategy image-roll photos' },
    { at: 15.0, step: 'reading', path: 'README.md' },
    { at: 17.4, step: 'searching', words: 'is the library backed up? TrueNAS snapshot replication off-site backup deleted rejected files' },
    { at: 19.8, step: 'reading', path: 'README.md' },
    { at: 19.9, step: 'writing' },
  ]
  const DONE_AT = 22.7
  const SOURCES = ['README.md']
  const ANSWER = `<p class="body">Probably not by the app itself. Backups depend on how your server’s NAS is set up, and the docs describe that setup as a plan, not something they confirm is in place.</p>
<p class="body"><strong>What the docs say (image-roll):</strong></p>
<ul class="body" style="list-style: disc; padding-left: var(--space-5); display: grid; gap: var(--space-1)">
<li>Your photos sit on a TrueNAS dataset with ZFS snapshots as the first safety net. The docs describe an offsite copy as an example rather than a confirmed setup. The README states that “a NAS on its own isn’t a backup.”</li>
<li>The catalogue database lives on the app’s VM disk, outside those snapshots, and “has its own backup” (see the runbook, §2).</li>
<li>Kept photos get a second copy in Immich, plus the <code>library/</code> copy on the NAS.</li>
</ul>
<p class="body"><strong>What is not backed up:</strong> shots you don’t keep are deleted 14 days after the roll is closed.</p>`

  const OUT = '<svg class="glyph-out" viewBox="0 0 12 12" aria-hidden="true"><path d="M4 8 8.5 3.5M5 3.5h3.5V7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>'
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])

  /** The step the panel names, in the words the app would use. */
  function stepWords(e, now) {
    const dots = now ? '…' : ''
    switch (e.step) {
      case 'asking': return now ? 'Asking the documentation server…' : 'Asked the documentation server'
      case 'searching': return `${now ? 'Searching the docs for' : 'Searched the docs for'} <q>${esc(e.words)}</q>${dots}`
      case 'reading': return `${now ? 'Reading' : 'Read'} <span class="code">${esc(e.path)}</span>${dots}`
      case 'writing': return 'Writing the answer…'
    }
  }

  function progress(kind, t) {
    const seen = EVENTS.filter((e) => e.at <= t)
    const now = seen.at(-1)
    const stop = '<button class="btn btn-secondary btn-small label" type="button">Stop</button>'
    if (kind === 'B') {
      // Each step once: a doc read again adds no row, and "asking" goes once a step replaces it.
      const shown = seen.filter((e, i) =>
        !(e.step === 'asking' && seen.length > 1) &&
        !(e.step === 'reading' && seen.slice(0, i).some((r) => r.step === 'reading' && r.path === e.path)))
      const items = shown.map((e, i) => `<li${i === shown.length - 1 ? ' data-now' : ''}>${stepWords(e, i === shown.length - 1)}</li>`).join('')
      return `<div class="sa-progress"><ul class="caption sa-steps" role="status">${items}</ul>${stop}</div>`
    }
    const secs = kind === 'C' ? ` <span class="sa-secs">· ${Math.floor(t)} s</span>` : ''
    return `<div class="sa-progress"><p class="caption sa-line" role="status">${stepWords(now, true)}${secs}</p>${stop}</div>`
  }

  function sources(kind, phone) {
    const rows = SOURCES.map((path, i) => {
      const sel = i === 0 ? 'true' : 'false'
      if (kind === 'A') return `<li class="palette-row sr-source" role="option" aria-selected="${sel}"><span><span class="sr-cite-no">${i + 1}</span><span class="code">${esc(path)}</span>${OUT}</span></li>`
      if (kind === 'B') return `<li class="palette-row sr-source" role="option" aria-selected="${sel}"><span><span class="sr-cite-no">${i + 1}</span><span class="code">${esc(path)}</span></span><span class="palette-meta caption"><span class="meta-words">Opens in a new tab</span>${OUT}</span></li>`
      return `<li class="palette-row sr-source" role="option" aria-selected="${sel}"><span><span class="sr-cite-no">${i + 1}</span><span class="code">${esc(path)}</span></span></li>`
    }).join('')
    return `<ul class="sr-sources" role="listbox" aria-label="Sources"><li class="palette-h caption" role="presentation">Sources</li>${rows}</ul>`
  }

  /**
   * One panel. links: 'A' | 'B' | 'now' (as built). progress: 'A' | 'B' | 'C' | 'now'.
   * t: seconds since the question was sent; DONE_AT or more draws the answer.
   */
  function panel({ links = 'now', progress: prog = 'now', t = DONE_AT, phone = false } = {}) {
    const done = t >= DONE_AT
    const body = done
      ? `<div class="sr-answer-body">${ANSWER}</div>${sources(links, phone)}`
      : prog === 'now'
        ? '<div class="sa-progress"><p class="caption sa-line" role="status">Writing the answer…</p><button class="btn btn-secondary btn-small label" type="button">Stop</button></div>'
        : progress(prog, t)
    const foot = done
      ? '<span class="key caption"><kbd>↑</kbd><kbd>↓</kbd>Move</span><span class="key caption"><kbd>⏎</kbd>Open in a new tab</span><span class="key caption"><kbd>Esc</kbd>Back to results</span>'
      : '<span class="key caption"><kbd>Esc</kbd>Stop</span>'
    const cls = ['palette', phone ? 'is-phone' : '', links === 'A' ? 'src-a' : links === 'B' ? 'src-b' : ''].join(' ')
    return `<div class="${cls}" role="dialog" aria-label="Search, the answer"><div class="palette-search"><label class="caption">Search</label><div class="sr-field-row"><input class="body" type="text" value="${esc(QUESTION)}" autocomplete="off" tabindex="-1"><button class="btn btn-quiet label sr-close" type="button">Close</button></div></div><div class="sr-answer" aria-live="polite"><div class="sr-answer-head"><p class="caption sr-sub">Answer from the documentation server</p><p class="label">${esc(QUESTION)}</p></div>${body}</div>${phone ? '' : `<footer class="keys">${foot}</footer>`}</div>`
  }

  window.SA = { panel, DONE_AT, EVENTS }
})()
