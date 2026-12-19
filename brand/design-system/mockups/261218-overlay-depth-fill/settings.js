/* The Settings screen with the depth colours, for round 2 of the 261218-overlay-depth-fill
   mockup. window.ST draws it into every [data-settings] element, in the SettingsScreen preview's
   markup and its real copy, for one of two options:

     a  a row like the theme's: the colours in use, named and shown as chips, and one button
     b  a radio group of the two choices, each with its chips

   Every screen is live: the button or a choice switches the colours on that screen. The page
   keeps nothing; the app would keep the choice in localStorage, as it keeps the theme. */
(() => {
  const COLOURS = {
    B: { name: 'Three hues', use: 'Use three hues' },
    A: { name: 'Pale to deep: far to near', use: 'Use pale-to-deep colours' },
  }
  const WHY = 'Pale to deep is easier to tell apart with red-green colour blindness.'
  const KEPT = 'Kept in this browser only.'
  const chips = (fill) => `<span class="chips fill-${fill}" aria-hidden="true"><i class="chip chip-far"></i><i class="chip chip-middle"></i><i class="chip chip-near"></i></span>`

  function coloursRow(st, n) {
    if (st.opt === 'a') {
      const other = st.depth === 'B' ? 'A' : 'B'
      return `<div class="fact"><dt class="body">Depth colours</dt><dd>
        <span class="colours-now">${chips(st.depth)}<span class="body">${COLOURS[st.depth].name}</span></span>
        <button class="btn btn-secondary label" type="button" data-use="${other}">${COLOURS[other].use}</button>
        <span class="caption fact-where">${KEPT} ${WHY}</span></dd></div>`
    }
    const choice = (fill, why) => `<label class="choice"><input type="radio" name="st-colours-${n}" value="${fill}"${st.depth === fill ? ' checked' : ''}>${chips(fill)}<span class="body">${COLOURS[fill].name}</span>${why ? `<span class="caption choice-why">${why}</span>` : ''}</label>`
    return `<div class="fact"><dt class="body" id="st-colours-h-${n}">Depth colours</dt><dd>
      <div class="choices" role="radiogroup" aria-labelledby="st-colours-h-${n}">${choice('B', '')}${choice('A', WHY)}</div>
      <span class="caption fact-where">${KEPT}</span></dd></div>`
  }

  function screen(st, n) {
    const fact = (name, value, where) => `<div class="fact"><dt class="body">${name}</dt><dd>${value}<span class="caption fact-where">${where}</span></dd></div>`
    return `<header class="head"><div class="head-title"><span class="crumb caption">Settings</span><h1 class="head-name title-1" tabindex="-1">image-roll 0.1.0</h1></div>
<button class="btn btn-quiet label" type="button">Back to contact sheet<kbd>Esc</kbd></button></header>
<div class="page"><section class="sec"><h2 class="sec-h caption">This browser</h2><dl class="facts">
<div class="fact"><dt class="body">Theme</dt><dd><span class="body">${st.theme === 'dark' ? 'Dark' : 'Light'}</span><button class="btn btn-secondary label" type="button">Switch to ${st.theme === 'dark' ? 'light' : 'dark'} theme</button><span class="caption fact-where">Kept in this browser only. The command palette switches it too.</span></dd></div>
${coloursRow(st, n)}
</dl></section><section class="sec"><h2 class="sec-h caption">The server</h2>
<section class="note" aria-label="Where these settings come from"><p class="label">Set on the server, not here</p><ul class="m-items body"><li>image-roll reads them from its settings file, <code>/etc/image-roll/image-roll.env</code>.</li><li>To change one, edit that file on the server, then restart image-roll: <code>sudo systemctl restart image-roll-web.service</code></li></ul></section>
<dl class="facts">
${fact('Photos', '<code>/mnt/photos</code>', 'Change it in the settings file: <code>IMAGE_ROLL_PHOTOS_ROOT</code>')}
${fact('Immich server', '<code>https://photos.example.org</code><span class="caption">Answered at 14:02.</span>', 'Change it in the settings file: <code>IMAGE_ROLL_IMMICH_SERVER</code>')}
${fact('Immich API key', '<span class="body">Set. It is never shown.</span>', 'Change it in the settings file: <code>IMAGE_ROLL_IMMICH_API_KEY</code>')}
</dl></section></div>
<footer class="keys"><span class="key caption"><kbd>Esc</kbd>Back</span><span class="key caption"><kbd>?</kbd>Shortcuts</span><span class="key caption"><kbd>⌘K</kbd>Commands</span></footer>`
  }

  let count = 0
  function mount(host, cfg) {
    const st = { opt: cfg.opt || 'a', depth: cfg.depth || 'B', phone: !!cfg.phone, theme: host.closest('[data-theme]')?.dataset.theme || 'dark' }
    const n = (count += 1)
    const dev = document.createElement('div')
    dev.className = `co-device st${st.phone ? ' is-phone' : ''}`
    dev.setAttribute('role', 'region')
    dev.setAttribute('aria-label', `Settings, option ${st.opt}, ${st.phone ? 'phone' : 'desktop'}, live`)
    dev.style.width = `${cfg.w || (st.phone ? 390 : 1000)}px`
    const draw = (focus) => {
      dev.innerHTML = screen(st, n)
      if (focus) dev.querySelector(focus)?.focus({ preventScroll: true })
      window.DF?.fit()
    }
    dev.addEventListener('click', (e) => {
      const b = e.target.closest('[data-use]')
      if (b) { st.depth = b.dataset.use; draw('[data-use]') }
    })
    dev.addEventListener('change', (e) => {
      if (e.target.name?.startsWith('st-colours')) { st.depth = e.target.value; draw(`input[value="${st.depth}"]`) }
    })
    host.append(dev)
    draw()
    return dev
  }

  function mountAll() {
    for (const host of document.querySelectorAll('[data-settings]')) {
      host.innerHTML = ''
      mount(host, JSON.parse(host.dataset.settings))
    }
  }

  window.ST = { mount, mountAll }
})()
