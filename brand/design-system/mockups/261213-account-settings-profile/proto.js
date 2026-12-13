/* The account mockup's screens, drawn once for index.html (still states) and try.html (the live
   prototype). Every function returns HTML in the markup of the components' previews, styled by
   ../shared/screen.css and proto.css. It needs ../shared/screen.js (window.IR) first.

   ACC.screen(s) draws the whole app. s holds:
     side    'A' three rows, 'B' one account row and its menu, 'C' glyph buttons (question 1)
     pages   'A' Profile and Settings apart, 'B' one Account page (question 2)
     page    'sheet' | 'rolls' (the roll list as a screen, below 1000px) | 'profile' | 'settings'
             | 'account' | 'login'
     menu    true: the account menu is open (side B)
     hl      the highlighted menu item or the hovered row: 'profile', 'settings', 'account', 'logout'
     tip     side C: the glyph button that shows its name
     form    { state: 'idle' | 'wrong' | 'short' | 'mismatch' | 'empty' | 'busy' | 'success',
               shortBy (the length typed), changed (the date of the last change, or null) }
     immich  'ok' | 'down'
     theme   'dark' | 'light': the theme the Settings page says is in use
     live    true in try.html: the fields take typing, nothing is read-only */
window.ACC = (() => {
  'use strict'
  const { btn, glyph } = IR

  const USER = 'demo'
  const ROLL = '2026-12-11_x100vi_01'
  const ROLLS = [
    [ROLL, '48 shots · in review'],
    ['2026-12-09_iphone_01', 'Analysing 64 of 112 shots'],
    ['2026-12-02_x100vi_02', '36 shots · closed'],
    ['2026-11-28_x100vi_01', '81 shots · closed'],
  ]
  const MIN = 15
  const submit = (label, attrs = '') => btn(label, 'primary', { attrs }).replace('type="button"', 'type="submit"')

  // Three glyphs for option C, drawn at the system's 14px box in one stroke, as the error glyph is.
  const svg = (d) => `<svg viewBox="0 0 14 14" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`
  const ICON = {
    profile: svg('<circle cx="7" cy="4.6" r="2.4"/><path d="M2.4 12.4c.6-2.5 2.4-3.8 4.6-3.8s4 1.3 4.6 3.8"/>'),
    settings: svg('<circle cx="7" cy="7" r="2.1"/><path d="M7 1.4v1.9M7 10.7v1.9M1.4 7h1.9M10.7 7h1.9M3 3l1.4 1.4M9.6 9.6L11 11M3 11l1.4-1.4M9.6 4.4L11 3"/>'),
    logout: svg('<path d="M5.6 1.9H3a1 1 0 0 0-1 1v8.2a1 1 0 0 0 1 1h2.6M8.6 4.4L11.2 7 8.6 9.6M11.2 7H5.4"/>'),
  }

  // ---- What each option puts in the account: the items, in order ----
  const items = (s) => (s.pages === 'B'
    ? [['account', 'Account'], ['logout', 'Log out']]
    : [['profile', 'Profile'], ['settings', 'Settings'], ['logout', 'Log out']])
  const onAccountPage = (s) => ['profile', 'settings', 'account'].includes(s.page)

  // ---- The roll list in the side column ----
  const rollNav = (s) => `<nav aria-label="Rolls">
<p class="rolls-h caption">Rolls</p>
<ul class="rolls">${ROLLS.map(([name, meta], i) => `<li><a class="roll" href="#" data-go="sheet"${i === 0 && s.page === 'sheet' ? ' aria-current="page"' : ''}><span class="roll-name code">${name}</span><span class="roll-meta caption">${meta}</span></a></li>`).join('')}</ul>
</nav>`

  // ---- A: three rows above the hint ----
  const rowsA = (s, where = 'side') => `<nav class="side-acct" aria-label="Account"><ul>${items(s).map(([id, label]) => {
    const cls = `acct-row body${s.hl === id ? ' is-hover' : ''}${s.focus === id ? ' is-focus' : ''}`
    return id === 'logout'
      ? `<li><button class="${cls}" type="button" data-act="logout">${label}</button></li>`
      : `<li><a class="${cls}" href="#" data-go="${id}"${s.page === id ? ' aria-current="page"' : ''}>${label}</a></li>`
  }).join('')}</ul></nav>`.replace('class="side-acct"', `class="side-acct${where === 'screen' ? ' is-screen' : ''}"`)

  // ---- B: one row, and the menu it opens ----
  const menu = (s, where) => `<div class="menu menu-${where}" role="menu" aria-label="Account" id="acct-menu-${where}">
<p class="menu-who caption" role="presentation">Logged in as <span class="code">${USER}</span></p>
${items(s).map(([id, label]) => `${id === 'logout' ? '<div class="menu-sep" role="separator"></div>' : ''}<button class="menu-item body" type="button" role="menuitem" tabindex="-1" ${id === 'logout' ? 'data-act="logout"' : `data-go="${id}"`}${s.hl === id ? ' data-highlighted' : ''}>${label}</button>`).join('')}
</div>`
  const rowB = (s) => `<div class="side-acct">${s.menu ? menu(s, 'side') : ''}<button class="acct-me${onAccountPage(s) ? ' is-current' : ''}${s.hl === 'me' ? ' is-hover' : ''}${s.focus === 'me' ? ' is-focus' : ''}" type="button" data-act="menu" data-where="side" aria-haspopup="menu" aria-expanded="${!!s.menu}" aria-controls="acct-menu-side"><span class="code">${USER}</span><span class="caption acct-sub">${s.pages === 'B' ? 'Account, log out' : 'Profile, settings, log out'}</span></button></div>`

  // ---- C: glyph buttons ----
  const iconsC = (s, where = 'side') => {
    const list = items(s).map(([id, label]) => [id, label, id === 'account' ? ICON.profile : ICON[id]])
    const html = list.map(([id, label, icon]) => `<button class="icon-btn${s.hl === id ? ' is-hover' : ''}${s.tip === id ? ' is-focus' : ''}" type="button" aria-label="${label}" ${id === 'logout' ? 'data-act="logout"' : `data-go="${id}"`}${s.page === id ? ' aria-current="page"' : ''}>${icon}${s.tip === id ? `<span class="icon-tip caption" aria-hidden="true">${label}</span>` : ''}</button>`).join('')
    return where === 'side' ? `<div class="side-acct"><div class="acct-icons" role="group" aria-label="Account">${html}</div></div>` : `<span class="acct-icons" role="group" aria-label="Account">${html}</span>`
  }

  // ---- The top bar's buttons below 1000px ----
  const narrow = (s) => {
    const rolls = `<button class="btn btn-quiet label" type="button" data-go="rolls"${s.page === 'rolls' ? ' aria-current="page"' : ''}>Rolls</button>`
    const cmd = btn('Commands', 'quiet')
    if (s.side === 'B') {
      return `<div class="side-narrow">${rolls}${cmd}<span class="bar-acct"><button class="btn btn-quiet label${s.menu ? ' is-hover' : ''}" type="button" data-act="menu" data-where="bar" aria-haspopup="menu" aria-expanded="${!!s.menu}" aria-controls="acct-menu-bar">Account</button>${s.menu ? menu(s, 'bar') : ''}</span></div>`
    }
    if (s.side === 'C') return `<div class="side-narrow">${rolls}${cmd}${iconsC(s, 'bar')}</div>`
    return `<div class="side-narrow">${rolls}${cmd}</div>`
  }

  const side = (s) => `<aside class="side">
<p class="side-name title-2">image-roll</p>
${rollNav(s)}
${narrow(s)}
${s.side === 'A' ? rowsA(s) : s.side === 'B' ? rowB(s) : iconsC(s)}
<p class="side-foot caption"><kbd>⌘K</kbd>Search and commands</p>
</aside>`

  // ---- The contact sheet, as the app draws it today, with no reject ----
  const tile = (shot) => IR.shot({ ...shot, state: shot.state === 'kept' ? 'kept' : 'undecided', reasons: shot.reasons && shot.reasons.replaceAll('Subject soft', 'Soft'), tag: shot.tag === 'pick' ? 'pick' : undefined })
  const sheetMain = () => `<header class="head">
<div class="head-title"><span class="crumb caption">Contact sheet</span><h1 class="head-name title-1">${ROLL}</h1></div>
<ul class="counts caption">
<li><b class="title-3">48</b>shots</li>
<li class="is-kept">${glyph.kept}<b class="title-3">17</b>kept</li>
<li><b class="title-3">31</b>undecided</li>
<li><b class="title-3">2</b>videos</li>
</ul>
${btn('Approve roll', 'primary')}
<p class="head-note caption">Approving sends 17 kept shots to Immich and the library. 31 shots are discarded: they are rejected and deleted 14 days after the upload finishes.</p>
</header>
<div class="sheet">${IR.groups().map((g) => `<section class="group" style="--n:${g.shots.length}">
<header class="group-head"><h3 class="title-3">${g.name}</h3><span class="group-meta caption">${g.meta}</span></header>
${g.shots.map(tile).join('\n')}
</section>`).join('')}</div>
<footer class="keys">${[[['J', 'K'], 'Move'], [['P'], 'Keep'], [['U'], 'Clear'], [['E'], 'Edit', true], [['⏎'], 'Open'], [['⌘K'], 'Commands']].map(([k, label, off]) => `<span class="key caption"${off ? ' aria-disabled="true"' : ''}>${k.map((x) => `<kbd>${x}</kbd>`).join('')}${label}</span>`).join('')}</footer>
<div class="touch">${btn('Keep shot')}${btn('Open shot')}${btn('Edit shot', 'secondary', { attrs: 'aria-disabled="true" style="opacity:.4"' })}</div>`

  // ---- The roll list as a screen of its own, below 1000px ----
  const rollsMain = (s) => `<div class="rolls-screen">
<nav aria-label="Rolls"><p class="rolls-h caption">Rolls</p><ul class="rolls">${ROLLS.map(([name, meta]) => `<li><a class="roll" href="#" data-go="sheet"><span class="roll-name code">${name}</span><span class="roll-meta caption">${meta}</span></a></li>`).join('')}</ul></nav>
${s.side === 'A' ? rowsA(s, 'screen') : ''}
</div>`

  // ---- The pages ----
  const pageKeys = () => `<footer class="keys">${[[['Esc'], 'Back'], [['⌘K'], 'Commands']].map(([k, label]) => `<span class="key caption">${k.map((x) => `<kbd>${x}</kbd>`).join('')}${label}</span>`).join('')}</footer>`
  const pageHead = (crumb, title) => `<header class="head">
<div class="head-title"><span class="crumb caption">${crumb}</span><h1 class="head-name title-1">${title}</h1></div>
${btn('Back to contact sheet', 'quiet', { key: 'Esc', attrs: 'data-go="sheet"' })}
</header>`
  const fact = (name, value, where) => `<div class="fact"><dt class="body">${name}</dt><dd>${value}${where ? `<span class="caption fact-where">${where}</span>` : ''}</dd></div>`
  const inFile = (name) => `Change it in the settings file: <code>${name}</code>`

  // The password: its facts, its message, and the form.
  const ERR = {
    wrong: ['The password wasn’t changed.', ['The current password is wrong. Type it again, then change the password.']],
    short: (n) => ['The password wasn’t changed.', [`The new password has ${n} characters. It needs at least ${MIN}.`]],
    mismatch: ['The password wasn’t changed.', ['The two new passwords aren’t the same. Type the new password in both fields again.']],
    empty: ['The password wasn’t changed.', ['A field is empty. Fill in all three, then change the password.']],
  }
  const message = (f) => {
    if (f.state === 'success') {
      return `<section class="note" role="status" aria-label="Password changed"><p class="label">Password changed.</p><ul class="note-list body"><li>This browser stays logged in.</li><li>Every other browser and device is logged out.</li><li>Each of them logs in again with the new password.</li></ul></section>`
    }
    const e = f.state === 'short' ? ERR.short(f.shortBy || 9) : ERR[f.state]
    if (!e) return ''
    return `<div class="msg" role="alert"><p class="msg-error label">${glyph.error}<span>${e[0]}</span></p>${e[1].map((l) => `<p class="body">${l}</p>`).join('')}</div>`
  }
  // Which fields hold dots and which has focus, in each state.
  const FIELDS = {
    idle: { filled: [], focus: null },
    wrong: { filled: ['new', 'again'], focus: 'current' },
    short: { filled: ['current'], focus: 'new' },
    mismatch: { filled: ['current'], focus: 'new' },
    empty: { filled: ['current', 'new'], focus: 'again' },
    busy: { filled: ['current', 'new', 'again'], focus: null },
    success: { filled: [], focus: null },
  }
  const field = (s, id, label, auto, hint) => {
    const f = FIELDS[s.form.state] || FIELDS.idle
    const value = s.live ? (s.values?.[id] ?? '') : (f.filled.includes(id) ? '•••••••••••••••' : '')
    return `<label class="field"><span class="caption">${label}</span><input class="body${!s.live && f.focus === id ? ' is-focus' : ''}" type="password" name="${id}" autocomplete="${auto}" value="${value}"${s.live ? '' : ' readonly tabindex="-1"'}${hint ? ` aria-describedby="hint-${id}"` : ''}>${hint ? `<span class="caption field-hint" id="hint-${id}">${hint}</span>` : ''}</label>`
  }
  const passwordForm = (s) => `<section class="page-sec" aria-labelledby="pw-h">
<h2 class="detail-h caption" id="pw-h">Change password</h2>
${message(s.form)}
<form class="pw-form" data-form="password" novalidate>
${field(s, 'current', 'Current password', 'current-password')}
${field(s, 'new', 'New password', 'new-password', `At least ${MIN} characters.`)}
${field(s, 'again', 'New password again', 'new-password')}
${s.form.state === 'busy' ? submit('Changing…', 'aria-busy="true"') : submit('Change password')}
</form>
</section>`
  const loginFacts = (s) => `<section class="page-sec" aria-labelledby="login-h">
<h2 class="detail-h caption" id="login-h">Login</h2>
<dl class="facts-list">
${fact('User name', `<span class="code">${USER}</span>`, inFile('IMAGE_ROLL_LOGIN_USER'))}
${fact('Password', s.form.changed ? `<span class="body">Changed here on ${s.form.changed}</span>` : '<span class="body">The one set in the settings file</span>', s.form.changed ? 'The catalogue holds it now. The settings file’s password no longer logs in.' : 'Change it below. The catalogue then holds it.')}
</dl>
</section>`

  // The facts the server reads from its settings file, and the theme.
  const themeFacts = (s) => `<section class="page-sec" aria-labelledby="theme-h">
<h2 class="detail-h caption" id="theme-h">This browser</h2>
<dl class="facts-list">
${fact('Theme', `<span class="body">${s.theme === 'light' ? 'Light' : 'Dark'}</span>${btn(s.theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme', 'secondary', { attrs: 'data-act="theme"' })}`, 'Kept in this browser only. The command palette switches it too.')}
</dl>
</section>`
  const serverFacts = (s) => `<section class="page-sec" aria-labelledby="server-h">
<h2 class="detail-h caption" id="server-h">The server</h2>
<section class="note" aria-label="Where these settings come from"><p class="label">Set on the server, not here</p><ul class="note-list body"><li>image-roll reads them from its settings file, <code>/etc/image-roll/image-roll.env</code>.</li><li>To change one, edit that file on the server, then restart image-roll: <code>sudo systemctl restart image-roll-web.service</code></li></ul></section>
<dl class="facts-list">
${fact('Photos', '<code>/mnt/photos</code>', inFile('IMAGE_ROLL_PHOTOS_ROOT'))}
${fact('Immich server', `<code>https://photos.example.org</code>${s.immich === 'down'
    ? `<span class="caption fact-state is-down">${glyph.error}<span>Didn’t answer at 14:02.</span></span><span class="caption">An upload started now would fail. Approved shots wait in the outbox.</span>`
    : '<span class="caption fact-state">Answered at 14:02.</span>'}`, inFile('IMAGE_ROLL_IMMICH_SERVER'))}
${fact('Immich API key', '<span class="body">Set. It is never shown.</span>', inFile('IMAGE_ROLL_IMMICH_API_KEY'))}
${fact('Documentation server', '<span class="body">Not set. The search finds rolls and commands only.</span>', 'Set in the settings file once the documentation search is built.')}
${fact('Rejected shots', '<span class="body">Deleted 14 days after the upload finishes</span>', 'Fixed in image-roll. No setting changes it.')}
${fact('Sessions', '<span class="body">End after 7 days unused, and 30 days after the login</span>', 'Fixed in image-roll.')}
</dl>
</section>`

  const profileMain = (s) => `${pageHead('Profile', USER)}<div class="page">${loginFacts(s)}${passwordForm(s)}</div>${pageKeys()}`
  const settingsMain = (s) => `${pageHead('Settings', 'image-roll 0.1.0')}<div class="page">${themeFacts(s)}${serverFacts(s)}</div>${pageKeys()}`
  const accountMain = (s) => `${pageHead('Account', USER)}<div class="page">${loginFacts(s)}${passwordForm(s)}${themeFacts(s)}${serverFacts(s)}
<section class="page-sec" aria-labelledby="out-h"><h2 class="detail-h caption" id="out-h">Log out</h2><p class="body">Ends the session in this browser. Other browsers stay logged in.</p>${btn('Log out', 'secondary', { attrs: 'data-act="logout"' })}</section>
<p class="caption fact-where">image-roll 0.1.0</p></div>${pageKeys()}`

  // ---- The LoginScreen, as it is today ----
  const login = (s) => `<main class="login"><form class="login-form" data-form="login" novalidate>
<h1 class="title-2">image-roll</h1>
<label class="field"><span class="caption">User name</span><input class="body${s.live ? '' : ' is-focus'}" type="text" name="user" autocomplete="username"${s.live ? '' : ' readonly tabindex="-1"'}></label>
<label class="field"><span class="caption">Password</span><input class="body" type="password" name="password" autocomplete="current-password"${s.live ? '' : ' readonly tabindex="-1"'}></label>
${submit('Log in')}
</form></main>`
  const loginWithError = (s) => login(s).replace('<main class="login">', `<main class="login"><div class="msg" role="alert"><p class="msg-error label">${glyph.error}<span>The login didn’t work.</span></p><p class="body">The user name or the password is wrong. Check both, then log in again.</p></div>`)

  const screen = (raw) => {
    const s = { side: 'B', pages: 'A', page: 'sheet', form: { state: 'idle' }, immich: 'ok', theme: 'dark', ...raw }
    if (s.page === 'login') return s.loginError ? loginWithError(s) : login(s)
    const main = { sheet: sheetMain, rolls: rollsMain, profile: profileMain, settings: settingsMain, account: accountMain }[s.page](s)
    return `<div class="app">${side(s)}<main class="main">${main}</main></div>`
  }

  return { screen, USER, MIN, ROLL }
})()
