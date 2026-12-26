// Draws the SheetHeader of ApproveRoll's card into every stage, with the words that each option changes.
(() => {
  const check = '<svg class="glyph" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.4 6.4l2.5 2.5 4.7-5.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
  const error = '<svg class="glyph-error" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M7 3.8v3.9" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><circle cx="7" cy="10.1" r="1" fill="currentColor"/></svg>'
  const list = (items) => `<ul class="m-items">${items.map((i) => `<li>${i}</li>`).join('')}</ul>`
  const head = (rest, left) => `<header class="head">
    <div class="head-title"><span class="crumb caption">Contact sheet</span><p class="head-name title-1">2026-12-11_x100vi_01</p></div>
    <ul class="counts caption"><li><b class="title-3">48</b>shots</li><li class="is-kept">${check}<b class="title-3">17</b>kept</li><li><b class="title-3">31</b>${left}</li><li><b class="title-3">2</b>videos</li></ul>${rest}</header>`
  const note = (heading, items, todo, sure) =>
    `<div class="head-note caption${sure ? ' is-confirm' : ''}"><div class="m"><p class="caption-strong">${heading}</p>${list(items)}${todo ? `<p class="m-todo">${todo}</p>` : ''}</div></div>`
  const result = (heading, items, todo) =>
    `<div class="head-result"><div class="m body"><p class="label">${heading}</p>${list(items)}${todo ? `<p class="m-todo">${todo}</p>` : ''}</div></div>`
  const kept = '17 kept shots go to Immich and the library.'
  const deleted = '31 discarded shots are deleted 14 days after the upload finishes.'
  const edited = (n) => `${n} of them are edited. Each gets a finished photo on top of its originals.`
  const closed = (line) => head(result('Closed.', [
    '17 shots are in Immich.', ...(line ? [line] : []), '31 shots are rejected.',
    'Their 52 files are in <code>_rejected/2026-12-11_x100vi_01/</code> on the server.', 'They are deleted on 2026-12-26.',
  ], 'To rescue one, copy it out of that folder before then.'), 'rejected')
  const files = (rows) => `<ul class="files">${rows.map(([name, why]) => `<li><code>${name}</code><span class="why caption">${why}</span></li>`).join('')}</ul>`
  const failed = (end) => `<div class="under"><div class="msg" role="group"><p class="msg-error label">${error}<span>1 finished photo couldn’t be made.</span></p>
    <div class="m body">${list(['Its originals are in Immich and in the library.', 'Its edits are kept.', '3 other finished photos are in Immich.'])}</div>
    ${files([['DSCF4127', 'The disk on the server had no room.']])}${end}</div></div>`

  const stages = {
    before: head('<button class="btn btn-primary label" type="button">Approve roll</button>' +
      note('Approving this roll', [kept, edited(4), deleted]), 'undecided'),
    goneA: head('<div class="head-confirm"><button class="btn btn-primary label" type="button">Approve 17 shots</button><button class="btn btn-secondary label" type="button">Show discarded</button><button class="btn btn-secondary label" type="button">Cancel</button></div>' +
      note('This can’t be undone.', [kept, edited(3), 'DSCF4127 goes without its edits: its preset, Warm evening, is gone.', deleted],
        'To give DSCF4127 another preset, cancel and open Edit.', true), 'undecided'),
    goneB: head('<button class="btn btn-primary label" type="button" disabled>Approve roll</button>' +
      note('Approve roll is off', ['The preset of DSCF4127, Warm evening, is gone.', 'Its edits can’t be made into a photo.'],
        'Choose another preset for DSCF4127 or reset its edits, first.', true), 'undecided'),
    makingA: closed('3 of 4 finished photos are in Immich. The last one is being made.'),
    makingB: closed('') + `<div class="under"><div class="msg"><p class="label">4 finished photos</p>${files([
      ['DSCF4101', 'In Immich'], ['DSCF4112', 'In Immich'], ['DSCF4127', 'Being made'], ['DSCF4130', 'Waiting'],
    ])}</div></div>`,
    failedA: closed('') + failed('<button class="btn btn-secondary label" type="button">Try again</button>'),
    failedB: closed('') + failed('<p class="body">On the server, run <code>image-roll finish 2026-12-11_x100vi_01 --retry</code></p>'),
  }
  for (const stage of document.querySelectorAll('[data-stage]')) stage.innerHTML = stages[stage.dataset.stage]
})()
