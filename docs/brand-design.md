# Brand design

**Status:** draft for the owner's review. **Last updated:** 2026-12-15. **Last verified:** 2026-12-15 ([the design-system gate](../scripts/check_design_system.py), and the built app's screenshots compared with the system's previews). **Supersedes:** none. **Covers:** `brand/design-system/`.

> Purpose
>
> What the image-roll web app looks and reads like, and why. This spec turns the owner's
> decisions on the brand mockup into rules, lists every call made beyond the mockup with its
> reason, and names the components the design system holds. The design system itself is in
> `brand/design-system/`, and [brand.md](brand.md) says how to change it.

## 1. What is decided and what awaits review

The owner decided nine things on 2026-12-12, the band of a card copy and the note of files not in Immich on 2026-12-13, the form and words of the app's messages and the account's place and pages on 2026-12-14, and the look of Ask's sources and steps the same day. This spec does not reopen them.

| Decision | The owner's words | Where recorded |
| --- | --- | --- |
| Direction | "Lets do safelight colors and styles, with the grease-pencil loop and cross from option C." | [Mockup README](../brand/design-system/mockups/261212-brand-directions/README.md) |
| The mix | "1. yes." The pencil takes Safelight's keep colour. The Pick tag stays, with the loop under it. Shots sit 16px apart. The cross, its colour and the dimmed photo, part of this pick, went with the last row's decision. | Mockup README |
| Voice | "2. plain words (b)". The screen says Group, shot, Edit, Retry preview, "Kept 3 shots." | Mockup README |
| Framework | "3. vue 3, vite, tailwind v4." | [ADR-0007](adr/0007-the-review-front-end-is-vue-3.md) |
| Login screen | "3a": a panel in the middle of the window, with the message above it as the app's error panel. | [Mockup README](../brand/design-system/mockups/261212-login/README.md) |
| Approve | "1a": one line in the header with the counts and when the shots not kept are deleted, and a filter on the sheet for those shots, now "Show discarded". Approve stays two presses. | [Mockup README](../brand/design-system/mockups/261212-approve/README.md) |
| A refused decision | "2c": a message pinned above the sheet with the server's reason and Retry, Show shot and Dismiss, and a line on the shot's caption. | [Mockup README](../brand/design-system/mockups/261212-refused-decisions/README.md) |
| A card copy | "A is good, but lets give the band a different background color so that it stands out a bit", then "2: amber-yellow (Recommended)": a plain band at the top of every screen in a pale amber role of its own, `notice`. | [Mockup README](../brand/design-system/mockups/261213-card-copy-progress/README.md) |
| Files not in Immich | "B: note under the header": a note on `panel` between the header and the sheet of an uploaded or closed roll, with the list of files open and no Dismiss. | [Mockup README](../brand/design-system/mockups/261213-not-in-immich/README.md) |
| Lists, not prose | "prose it not the correct form factor. bullet points are better - throughout the app", then "5. a": a heading and plain bullets. The words: "discarded" during review, "rejected" once a roll is approved ("Yes, that split"). | [Mockup README](../brand/design-system/mockups/261213-lists-not-prose/README.md) |
| Account | "4. a. then, next section (profile and settings screen) a. also", then "A: three rows": Profile, Settings and Log out as three rows at the foot of the side column, and a Profile page with the password change apart from a Settings page with the theme and the server's facts. New passwords need at least 15 characters ("Yes, all recommended"). | [Mockup README](../brand/design-system/mockups/261213-account-settings-profile/README.md) |
| Opening a shot | "4c": a click or a tap on the focused shot opens it and the double click goes, "Open shot" is a third button in the phone's bar, and "Previous shot" and "Next shot" sit under the photo on a phone, with the shot's place in its group between them. | [Mockup README](../brand/design-system/mockups/261212-opening-a-shot/README.md) |
| Keep or nothing | "lets have everything undecided, we manually approve and only the approvals go the the next stage. this way we dont have a 'rejected' state." | [ADR-0013](adr/0013-keep-or-nothing.md) |
| Ask's answer | "1A underline + ↗", "2B step list", both recommended: a source's path is underlined with a new ↗ glyph after it, and while Ask works the panel lists its steps (each search with its words, each doc read, then writing the answer). | [Mockup README](../brand/design-system/mockups/261214-ask-answer/README.md) |

Everything else in this spec is a call made while building the design system. Section 10 lists each one with its reason. All of it awaits the owner's review, and section 12 lists the questions that most need his answer.

## 2. Intent and references

image-roll's web app does one job: one person reviews a roll of photos and decides what goes to Immich. The design serves that job in four ways, all from the [README](../README.md).

1. **The photos are the main thing on screen.** Nothing in the interface is brighter or more colourful than a photo.
2. **Keyboard first.** Every action has a key, and the keys for the current screen stay in view.
3. **Dense and calm.** Much information, little chrome, one accent.
4. **Undo in place of a question.** A decision happens at once and a toast offers Undo.

Two references shape it.

| Reference | What is taken | What is left |
| --- | --- | --- |
| Linear | Density, calm, a command palette, shortcuts kept in view, lists that lead to detail views | Its colours, logo, glow and gradients |
| The darkroom and the contact sheet | The amber safelight, bands of film with sprocket holes, a number under each photo, grease-pencil marks | Paper and leather textures, film grain on the interface, skeuomorphic controls, darkroom words in copy |

## 3. The layers

Every screen uses the same tokens and components. Density is what changes.

| Layer | Where | How it behaves |
| --- | --- | --- |
| 1. The sheet | The contact sheet | Sparse chrome, many photos. A caption holds the number, the file, the score, the state and the reasons. |
| 2. The detail | The shot detail view, the command palette, messages | Denser words and numbers: every file, every signal, whole sentences. |

The app has no landing page and no marketing layer.

## 4. The direction as rules

The direction is Safelight with grease-pencil marks. Every value below comes from the round 2 mockup (`brand/design-system/mockups/261212-brand-directions/directions.css`) unless section 10 lists it.

### 4.1 Colour

Dark is the first theme. Light is the second.

| Token | Dark | Light | Use |
| --- | --- | --- | --- |
| `canvas` | `#120d0b` | `#f3ede3` | The page, the ground behind a photo, sprocket holes, the pencil halo |
| `panel` | `#1a1310` | `#fbf7f0` | The roll list, the detail side panel, toast, palette, messages |
| `tile` | `#251b16` | `#e8dfd2` | A group's band, the current roll, a keycap, hover |
| `line` | `#34261f` | `#dbcfbe` | Dividers only |
| `control-border` | `#8a6e5c` | `#8b7866` | The border of a control |
| `ink` | `#f1e7da` | `#1f1611` | Text |
| `on-ink` | `#120d0b` | `#fbf7f0` | Text on an `ink` fill (the Pick tag) |
| `ink-secondary` | `#b6a190` | `#5f5145` | Supporting text |
| `error-ink` | `#ffa39a` | `#a3281c` | Something failed |
| `focus` | `#f5a23a` | `#9a4600` | The focus ring |
| `accent` | `#f5a23a` | `#9a4600` | The primary button, the current-roll marker, the highlighted command |
| `on-accent` | `#1a0f05` | `#fff8ee` | Text on `accent` |
| `keep` | `#8fd3a0` | `#286443` | A kept shot: the loop, the word, the count's tick |
| `notice` | `#65430e` | `#fae3a5` | The CardProgress band: a card copy and its analysis under way |
| `on-notice` | `#fcefd6` | `#2e2006` | Everything on `notice`: text, figures, the ProgressBar's fill, the band's buttons |

1. One accent. Amber marks the main action and where the reviewer is, and nothing else. The one exception is `notice`, a pale amber band for work under way (a card copy and its analysis): never a button, a state or decoration (section 10, call 56).
2. A state colour means one thing. `keep` appears only on a kept shot. The system has no second state colour: `reject` was withdrawn with the rejected state (section 10, call 49). An error takes `error-ink`.
3. A suggestion from the analysis is neutral. It never takes `keep`, because the analysis never sets a decision (`src/image_roll/catalogue/models.py`, `Decision`).
4. Every state shown by a mark or a colour is also said in words.
5. Nothing that must be read is faded, and no photo is dimmed.
6. No gradients, glows or textures. One shadow, under the toast and the command palette.

### 4.2 Type

IBM Plex Mono carries what the camera or the pipeline named or counted: roll names, file names, numbers, scores, keycaps, format tags. IBM Plex Sans carries what the app says. Both are self-hosted under the SIL Open Font License 1.1. The largest type in the app is 15px, and hierarchy comes from typeface, weight and the two ink colours. Sentence case throughout, tabular figures, no uppercase labels.

### 4.3 Space and shape

1. Spacing follows one scale from 2px to 48px.
2. Shots sit 16px apart at every width, so a pencil loop never touches the photo beside it.
3. Corners are square: 1px on a photo, 2px on a control, 4px on a keycap and the toast, 8px on a panel. Only the play disc on a video is round.
4. The sheet has five columns at 1000px and wider, four from 640px, two below 640px. Below 1000px the roll list becomes a top bar. Below 640px the shortcut bar gives way to three buttons for the thumb.

### 4.4 The marks

1. A kept shot gets a pencil loop round its photo. A shot that is not kept gets no mark.
2. The mark is two strokes on one path: a `canvas` halo 9.5 wide at 55% opacity, and a wax stroke 4.4 wide in `keep`. The halo keeps the mark visible on any photo.
3. Each mark is drawn from a seed, the number under the photo, so it is the same on every load.
4. The mark sits under the tags, and the caption repeats the state in words.
5. Each group sits on a band of film with sprocket holes. The band, the holes and the numbers are drawn and never named in copy.

## 5. Voice

image-roll writes in plain words: short, exact and calm. The full rules, the "Instead of / Write" table and the banned words are in `brand/design-system/project/voice.md`.

| Choice | image-roll |
| --- | --- |
| Who speaks | Nobody. No "we", no "I". |
| The reader | "You" only where a sentence needs it. Instructions use the imperative. |
| Formality | Plain and direct. Contractions are welcome. No jokes, no hype. |
| Language | English only. |
| Numbers | Always figures: "Kept 3 shots." |
| Exclamation marks | None. |
| Times and dates | As the pipeline writes them: "14:02", "2026-12-11", "0:42". |

1. A button is a verb and its object: "Approve roll", "Retry preview".
2. An error says what failed, what is safe and what to do.
3. Two or more facts make a heading and a list; one fact stays a sentence, and a toast is always one (section 10, call 62).
4. The words strip, frame (for a shot), develop and darkroom never appear on screen. The gate enforces this in every preview and asset.

## 6. Components

The system holds 28 components and a cover, for the six screens that exist (the login screen, the roll list, the contact sheet, the shot detail view, Profile and Settings), the large view of one photo, the sheet of keyboard shortcuts, the band of a card copy above them, and the note that names the files not in Immich.

| Group | Components |
| --- | --- |
| Shell | AppShell, RollList, CommandPalette, ShortcutSheet, LoginScreen, ProfileScreen, SettingsScreen, CardProgress |
| Sheet | SheetHeader, ContactSheet, ShotGroup, ApproveRoll |
| Shot | ShotTile, VideoTile, PhotoTag, PencilMark, ShotDetail, LargeView |
| Controls | Button, TextField, Keycap, ShortcutBar, PhoneActionBar |
| Messages | Toast, EmptyState, InlineError, NotInImmich, ProgressBar |

Each has a README (use, states, what the consumer provides) and a preview in real copy, in both themes. The assets hold one pencil loop per theme and five glyphs.

## 7. Non-goals

1. The edit view that the E key opens. Its design waits for the RAW development work.
2. Settings and multi-user screens. The app has one user, whose user name and password are set on the server. The login screen has no "forgot password" link and no "remember me" box.
3. Withdrawn on 2026-12-13: an ingest or card-progress screen. The server reports each card copy and analysis (`GET /api/progress`), and the owner asked to see it in the app. It is a band at the top of every screen, CardProgress, not a screen of its own (section 10, calls 56 to 59).
4. Email, a landing page, a logo and an app icon. The browser tab has a small icon (section 10, call 46), used nowhere else.
5. Languages other than English.

## 8. Anti-goals

1. A Linear look-alike: its purple, its glow, its gradients.
2. A photo-app cliché: film grain, paper texture, leather, polaroid borders, shutter sounds.
3. A dashboard: charts, big numbers, coloured status pills.
4. A second accent, or a state colour used for decoration.
5. Darkroom words in copy. The picture carries the metaphor.
6. A confirm dialog for anything Undo can reverse.

## 9. Constraints

1. WCAG 2.1 AA in both themes. Text pairs hold 4.5:1. Borders, the focus ring and the marks' colours hold 3:1. `scripts/check_design_system.py` measures every pair.
2. Every screen works from the keyboard alone, and at 375px wide without sideways scrolling.
3. No request leaves the server: fonts are self-hosted and nothing loads from a CDN.
4. No photographs in the design system. Previews use drawn scenes.
5. Vue 3, Vite and Tailwind v4 (ADR-0007). Tokens reach the app as CSS variables generated from `tokens.json`.
6. A photo is fitted whole and never cropped, tinted or overlaid with anything but its tags and its mark.

## 10. Calls made beyond the mockup

Each row is a call for the owner to confirm or correct.

| # | Call | Reason |
| --- | --- | --- |
| 1 | Gaps the mockup drew off the scale (1, 5, 7, 9, 14, 18 and 22px) snap to the nearest step. Drawn sizes (control heights, sprocket holes, pencil strokes) stay fixed numbers. | One scale keeps new screens consistent, and the difference is at most 2px. |
| 2 | Mono type styles use weight 500 where the mockup wrote 600. | Only the 400 and 500 files ship. The mockup mapped 600 to the 500 file, so the rendering is identical. |
| 3 | No `display` or `body-large` type style. | The app has no landing page, and its largest type is 15px. |
| 4 | Five radius names (`xs`, `sm`, `md`, `lg`, `full`) for the mockup's 1px, 2px, 4px, 8px and round. | The names match Tailwind v4's keys. |
| 5 | One shadow token, `shadow-overlay`, from the mockup's toast. The command palette uses it too, with no scrim. | The sheet stays visible behind the palette, which keeps the reviewer's place. |
| 6 | The tag for a clear failure is `canvas` with `ink` text. It reads "Suggested skip" (call 50). | A state colour belongs to a decision. The analysis only suggests. |
| 7 | Three more shot states: not scored yet, no preview, preview error. | The analysis runs after ingest, and a preview can fail. The mockup drew neither. |
| 8 | A quiet button with no border. Primary hover fades to 88%. Disabled is 40%. | Navigation ("Back to contact sheet") needs less weight than an action. Hover text contrast measures 7.21:1 dark and 4.82:1 light at worst. |
| 9 | Approve roll takes two presses and has no dialog and no Undo. The first press swaps the button for "Approve N shots" and "Cancel", with a line that says it can't be undone. A result message replaces both after the second. | Approving cannot be undone (`LEGAL_ROLL_MOVES` has no move out of `approved`), and the README keeps confirmation for exactly that. See section 12. |
| 10 | A failed upload shows the server command to run. | No API retries an upload today. The CLI does (`image-roll upload <roll> --retry`). |
| 11 | Roll states in the list: waiting for analysis, analysing with figures, in review, waiting for upload, upload failed, uploaded, nothing kept, closed. | They follow the catalogue's roll states. Progress is words and figures, as the mockup drew it. |
| 12 | Below 1000px the roll list becomes a top bar with "Rolls" and "Commands". | The mockup hid the list on narrow screens with no way back to it. |
| 13 | The shot detail view shows its photo clean: no pencil mark, no dimming. | The reviewer opens a shot to judge it. The state is in the side panel's words. |
| 14 | Format tags: RAW from any camera reads "RAW", a rendered file reads its format, joined by a plus sign. A video reads its container and resolution. | Camera-agnostic (project rule 3) and short enough for a 157px tile. |
| 15 | A single shot is a group too: "Group 10", "Single · 14:30". | One layout rule for every shot shape (project rule 4). |
| 16 | Videos are shots and are inside the counts. The "videos" count says how many. | The promote step treats a video as any other shot. |
| 17 | No toggle: P keeps, U clears the keep, Z undoes the last decision (call 51). | One meaning for each key. |
| 18 | The theme switch lives in the command palette. The app opens dark. | No extra chrome for a setting changed rarely. |
| 19 | On a touch screen the palette's field is 16px, and the phone buttons are 36px in a 52px bar that takes the tap. | A smaller field makes a phone zoom the page. The bar gives a 44px target without taller buttons. |
| 20 | A failed load offers "Retry" and the thing: "Retry preview", "Retry rolls". | It extends the owner's "Retry preview" to every load. |
| 21 | Component names use product words (ShotTile, ShotGroup). The gate bans strip and frame even in class names. | The gate matches letters anywhere in a preview, and one vocabulary serves code and copy. |
| 22 | Glyph files are drawn in one mid brown (`#8a6e5c`). In a page they take their word's colour. | A file cannot follow the theme. The brown measures 3.5:1 or more on every surface in both themes. |
| 23 | The cover line: "From the camera card to Immich, one roll at a time." | It restates the project's own one-line description. |
| 24 | The design system draws Edit in the shortcut bar, the palette and the phone bar, as the mockup drew it. The app shows it faded until editing exists (call 48). | The README assigns E to edit. Section 12 asks whether it shows before the edit view exists. |
| 25 | The toast stays 8 seconds. Z works after it has gone. | Long enough to read and reach for. The mockup set no time. |
| 26 | A score shows as a whole number from 0 to 100, and so does each signal. | The catalogue stores a score to two places and a signal from 0 to 1. A caption has room for two digits. |
| 27 | A shot the analysis could not read says "No preview" and "Not scored". A preview that fails to load in the browser says "Preview didn't load." with "Retry preview". | They are different failures. Only the second can be retried from the browser. |
| 28 | The cover sets the name at 44px in IBM Plex Mono. | The cover is the design system's first tile and no screen of the app. The 15px limit covers the app. |
| 29 | The login screen is a new component, LoginScreen, with no shell and no command palette. Its message is an InlineError above the panel. | The owner's pick, 3a. A reader who is not logged in has no rolls to list and no command to run. |
| 30 | A text field is a new component, TextField: the command palette's search field under a `caption` label. Under 640px it is 44px tall with 16px text, and "Log in" is 44px tall and as wide as the panel. | The mockup proposed both sizes. 44px is a thumb's target, and a phone zooms the page on a field with smaller text. |
| 31 | A login the server holds back counts down. The message reads "The login is paused.", says why and what to do, and its last line is the count in words: "4 seconds left". The button is switched off until zero. The count is read out once, then at each multiple of 10 seconds and at zero. | The API refuses a held login at once with the seconds left, so the figure is the server's. The mockup drew the count in the headline as "0:32". It is a line of its own because the headline is read out as an alert, and an alert that changed every second would be read out every second. |
| 32 | The messages of a login: "The login didn't work." for a wrong pair, never naming which. "The login wasn't sent." for an empty field. "The login wasn't checked." when too many wait. "The login didn't reach the server." when it is silent. | Each says what happened and what to do. The server does not say which of the two was wrong, and the screen does not guess. |
| 33 | "Log out" is a palette command under a fifth heading, Login, and only on a server that asks for a login. A logout the server did not confirm shows an InlineError above the screen with "Retry log out". | No extra chrome for an action used rarely (call 18). A reader who believes they logged out and did not must be told. |
| 34 | The confirm line names two figures: the shots marked keep, which go to Immich and the library, and the shots not kept, which are set aside and deleted. Every figure is the API's. | The owner's pick, 1a, and his later decision that only a shot marked keep goes on ([ADR-0013](adr/0013-keep-or-nothing.md)). The line no longer has an undecided figure: an undecided shot is not kept. |
| 35 | Before the approval the line gives days ("deleted 14 days after the upload finishes") and never a date. A closed roll gives the date. | The days count from the end of the upload. A date before that would be a made-up figure, as with the login's countdown (call 31). The days and the date both come from the API. |
| 36 | Between the two presses nothing changes a decision: P, U, Z, the phone's buttons, the shot detail's buttons and the palette's commands do nothing, and a toast says why. A change that arrives all the same closes the step with an InlineError, "Approve roll was cancelled." | The figure on the button must be the figure that was read. Blocking is plain for a key press. A refusal or another window's change cannot be blocked, so the step ends and says so. |
| 37 | A roll with no shot kept takes a third press, "Approve and keep nothing", after the server asks for it. "Show discarded" ("Show not kept" before call 63) is absent when it would change nothing: every shot is kept, or none is. | The API refuses the first approval of such a roll and takes an explicit confirmation ([api.md](api.md) §4.9). The app asks the reviewer in the same place, with no dialog. No other share of a roll asks twice. |
| 38 | A closed roll's result names the folder in mono, the number of files, the day they are deleted and one sentence on rescuing a file by hand. No Restore action. A set-aside shot says "Set aside" where its photo was, on a patch of `canvas`. | The owner's decision: the app has no Restore. The patch keeps the words readable over anything drawn in the box. |
| 39 | A refused decision's message names the decision and the shot ("The keep for DSCF4129 wasn't saved."), says what the shot still is, and gives the server's reason in `caption` and `ink-secondary`. It stays until its retry is saved, a later decision on the shot is saved, or it is dismissed. | The owner's pick, 2c. A message the next key press removed let a roll be approved with a shot not kept that the reviewer had kept. |
| 40 | Several refused decisions stack, one panel each, the newest first. A second refusal for the same shot replaces the first. The stack is pinned and scrolls in itself past half the window's height. | Each has its own Retry. One per shot keeps the newest wish. The sheet must stay in view under a long stack. |
| 41 | Approve roll is off while a change that wasn't saved has its message on screen. The button is disabled and the line under it, in `ink`, says why and what to do. | Of the two safe designs (block, or say that the shots stand as the server has them), blocking leaves no way to approve past a warning unread. Dismiss is the explicit "leave it as the server has it". |
| 42 | A click or a tap on a shot without focus gives it focus and nothing else. On the focused shot it opens the shot, however long after. The shot that has focus when the sheet opens therefore opens at one click. Nothing is drawn on the photo. | The owner's pick, 4c. A second press needs no timing, so it works for a thumb and for a slow hand, and the double click had no meaning on a touch screen. |
| 43 | On the contact sheet of a roll past review, and between the two presses of Approve roll, the phone's bar stays with "Open shot" alone. The shot detail view has no bar there. | The mockup drew a roll in review only. A bar that holds what works on this roll matches the palette, and opening is what a phone can still do on such a roll. |
| 44 | "Previous shot" is switched off on the first shot the sheet shows and "Next shot" on the last. The palette lists both on the shot detail view only, each absent where it would do nothing. After a move the shot's title takes focus and the page does not scroll. | The mockup's "switched off" at the ends, and the palette's rule that a command with nothing to do is absent. On the sheet J and K already move in view. A page that scrolled after each press would take the row from under the thumb. |
| 45 | Below 640px a control of the top bar, the SheetHeader or the ShotDetail's head takes presses over 44px of height and looks as before: 28px. The phone's 36px buttons take them over 52px. Two rows of header buttons sit 16px apart there, where they sat 8px apart. | A thumb needs 44px, and call 19 already gave the phone's bar a target taller than its buttons. Taller buttons would change the look of every header on a phone, which is a question for a mockup. The owner can ask for taller buttons instead. |
| 46 | The browser tab has an icon: the focused shot, a 3:2 box in `tile` with the `focus` ring, on a rounded square of `canvas`, in the dark theme's values. It holds no letter. | A page with no icon made every load log an error for a missing file. The picture is the one thing every screen of the app has, built from three tokens. It is no logo and appears nowhere on a screen. |
| 47 | A video with no poster draws its play disc and the words "No preview" as one centred stack, the disc with a 1px `control-border`. "No preview" sits on a patch of `canvas`, as "Set aside" does. A preview that failed to load shows its error in the disc's place. | The disc sat in the middle of the box and covered the words by 6px. |
| 48 | Edit shows in its four places (the shortcut bar, the palette, the shot view's side panel and the phone's bar) at 40% opacity, with `aria-disabled="true"` and never `disabled`. It stays in the tab order. E (⇧E since call 66) or a press shows the toast "Edit is coming. Nothing changed." with no Undo, and changes nothing else. It is absent on a roll past review and between the two presses of Approve roll, like Keep shot. | The owner's pick, 5a, and his requirement that a keyboard and a screen reader user can find out Edit is coming. The faded label is below 4.5:1, which the contrast rule allows for a switched-off control, and `aria-disabled` is what tells the automated check it is one. A screen reader reads "Edit is coming." as the control's description. |
| 49 | A shot has two states, undecided and kept. The `reject` colour, the pencil cross, the rejected glyph and the dimming of a rejected photo are withdrawn from the tokens, the assets, the components and the app. | The owner's decision ([ADR-0013](adr/0013-keep-or-nothing.md)): only a shot marked keep goes on, so no rejected state exists to draw. |
| 50 | The tag "Suggested reject" reads "Suggested skip". | The analysis's hint must not use the word of a state that no longer exists. "Skip" says what the reviewer does, pass over the shot, and does not imply that a decision was made. |
| 51 | P keeps and a second P changes nothing. U clears the keep. X does nothing. | One toggle key was the other design. A second, accidental press of a toggle would un-keep a shot without a sound, and a shot that is not kept is deleted. |
| 52 | The phone bar's first button says what its press does: "Keep shot" on an undecided shot, "Clear keep" on a kept one. | A thumb has no U key. One button that names its action keeps the bar at three buttons. |
| 53 | The header's third count reads "undecided" while the roll is in review and "not kept" once it is approved (now "rejected", call 63). | It is the same figure, every shot not marked keep. Before the approval the reviewer can still change it. After it the figure says what the approval did. |
| 54 | A shot whose files are deleted says "Deleted" where its photo was, as a set-aside shot says "Set aside". | The API now says what became of each shot ([api.md](api.md) §4.2), so the tile need not fall back to "No preview" for a file that is gone on purpose. |
| 55 | Past review a shot's state line follows what the approval did, not its decision: "Kept" with the loop for a shot the approval kept, "Not kept" (now "Rejected", call 63) for every other shot. In review the two states are Kept and Undecided. | Once a roll is approved no shot is undecided any more. "Undecided" beside "Set aside", or on an uploaded shot that keep everything or the earlier rule kept, would misstate what happened. |
| 56 | A card copy is a `notice` band (`#65430e` dark, `#fae3a5` light) with `on-notice` text (`#fcefd6`, `#2e2006`), at the top of the main column on every screen. It is the one exception to rule 1 of section 4.1: it fills no button and marks no state. `accent` stays Approve roll's alone. | The owner's picks in [261213-card-copy-progress](../brand/design-system/mockups/261213-card-copy-progress/README.md): "lets give the band a different background color so that it stands out a bit", then "let it be a pale yellow or amber to show its something to be considered and aware of", then shade 2. `on-notice` on `notice` measures 7.81:1 dark and 12.52:1 light. |
| 57 | A button on the band takes `on-notice` text, the secondary an `on-notice` border, and on hover an `on-notice` fill with `notice` text. | The mockup left the hover open. `tile`, the usual hover fill, sits within 1.04:1 of `notice` in light and would not show. The inverted pair measures 7.81:1 dark and 12.52:1 light, and the `focus` ring holds 4.28:1 and 5.11:1 on the band. |
| 58 | The ProgressBar's track is `control-border` in light and `canvas` in dark, with no token of its own. | The mockup's measure: the fill holds 3:1 on its track in both themes (3.75:1 light, 16.96:1 dark), and the empty part shows on the band. The gate measures both pairs in both themes. |
| 59 | Four states the mockup did not draw take its words where they fit: an ingest finished before its analysis starts ("`<roll>` is saved." "The analysis starts next."), a card with no new file ("The card holds no new files." "No roll was made."), a failed analysis ("The analysis of `<roll>` didn't finish." as an InlineError), and a stalled analysis ("The analysis may have stopped. The roll's files are safe."). A failure's lines sit on a `panel` band, not in a panel of their own. | The server reports them (`GET /api/progress`), and a band that showed nothing or a wrong step for them would mislead. The failure's band follows the mockup's drawing of the failed copy. |
| 60 | The files immich-go left out of an upload are named in a note of their own, NotInImmich, on `panel` between the SheetHeader and the grid of an uploaded or closed roll, with the list open and no Dismiss. It takes no meaningful colour and no glyph: `ink` for its lines and `ink-secondary` for the log's words. The paths are in IBM Plex Mono. | The owner's pick in [261213-not-in-immich](../brand/design-system/mockups/261213-not-in-immich/README.md): "B: note under the header". Nothing failed: the upload finished cleanly and the file is safe in the library. `error-ink` means a failure, `notice` work under way (call 56), `keep` a kept shot and `accent` the main action, so none fits (section 4.1). The fact does not change, so the note has nothing to dismiss. |
| 61 | Three things option B did not draw. A roll uploaded and not yet in the library takes the words the mockup gave option A for it, with the list's paths in the roll and "The list gives the path in the roll." ("their paths" for several). "Show all 14 files" shows every file and puts focus on the first file it brought into view: the button is gone after its press and cannot keep focus. The note is a `section` named "Files not in Immich" with no live region. | The mockup's words table names the uploaded state for every option. A press that left focus on nothing would send a keyboard reader back to the top of the page. The mockup's accessibility note for B: nothing changes while the reader watches. |
| 62 | A message with two or more facts is a heading and a list: the heading in `label` (`caption-strong` in the caption-sized line under Approve roll, `error-ink` with the glyph in an InlineError), one fact per item, each a sentence in `body` with a full stop, a "•" in `ink-secondary` at `space-1` and the text at `space-4` (`on-notice` on the CardProgress band), then what to do as one line after the list, a command at its end in IBM Plex Mono. One fact, or one fact and what to do, stays a line with no bullet, and so does every toast. The server's reason keeps its `caption` line as the server wrote it. The header's result keeps `role="status"` on the whole block and an InlineError `role="alert"`; the list is a real `ul`. Every message of `copy.ts` with several facts returns a heading, items and an optional closing line and command (`ListCopy`, `ResultCopy`, `ErrorCopy`), never one string. | The owner's pick, A, in [261213-lists-not-prose](../brand/design-system/mockups/261213-lists-not-prose/README.md): his own example, and it reads the same in the header, an error and the band. A screen reader says "list, 4 items" and reads each sentence whole. It needs no new type or colour: only the bullet and its indent, recorded in foundations.md. The approved roll's header grows from one line to five, the cost the mockup named. |
| 63 | The words of a shot not marked keep follow the roll's state: "discarded" while it is in review ("Show discarded", "31 discarded shots are deleted 14 days after the upload finishes.", "Showing the 31 discarded shots."), "rejected" once it is approved (the state line "Rejected", the third count "rejected", "31 shots are rejected."). "Not kept" leaves the screen. The header's third count in review stays "undecided". The days say when they count from: "14 days after the upload finishes" for an approved roll, "14 days after the roll is closed" for an uploaded roll and one with nothing kept. A roll with nothing kept also says "Decisions on this roll can no longer change." Three approval errors say "Every decision is as it was." in place of "Every decision is kept." Neither word is a decision: there is still no reject key, button, filter or command ([ADR-0013](adr/0013-keep-or-nothing.md)). | The owner's answers of 2026-12-13 ("not kept" is awkward, "discarded" in its place; "Yes, that split") and of 2026-12-14 on the mockup's notes ("Yes, all recommended"). "Kept" in "every decision is kept" read as the decision Keep. The days count from the end of the upload or from the close, so "in 14 days" would be wrong by the length of the upload (call 35). |
| 64 | P keeps the focused shot and U clears its keep, then focus moves to the next shot in order, across groups, as J moves it. On a shot already kept P changes nothing and moves on with no toast, and so does U on an undecided shot. On the last shot of the roll the decision is made and focus stays. Z puts focus back on the shot it undid. A held P acts once; two quick presses keep two shots. The same holds on the contact sheet, in the shot detail view and in the LargeView, and for the palette's "Keep shot" and "Clear keep", the side panel's buttons and the phone's: in the shot detail view they load the next shot, on the sheet the next tile takes focus and scrolls clear of the Toast. On a roll past review and between the two presses of Approve roll nothing is decided and focus stays where it is. Past review the first press says why in a toast and later presses are silent, as P, U and Z were before; between the two presses of Approve roll every press says why. | The owner's pick, 1A, in [261213-keyboard-review-flow](../brand/design-system/mockups/261213-keyboard-review-flow/README.md), with "Yes, all recommended" for the last shot and Z. One rule, J's, so the reviewer always knows where focus lands. A press that decides nothing has nothing to move on from. |
| 65 | E opens the LargeView, a new component: the focused shot's photo fitted whole on `canvas` over the whole window, the roll list and the header included, and a bar along its foot drawn like the ShortcutBar with the shot's number, file name, state and place in its group, then J K Next and previous, P Keep, U Clear, E Esc Back. The bar's keys are buttons with no border, a `tile` fill on hover. P or U there decides and shows the next shot, still large. E or Esc goes back to where E was pressed with the shot on screen focused; a click on the photo goes back, and a click on the shot detail's photo opens it. No browser full screen (Fullscreen API). A video shows its poster with the play disc. It is a modal dialog named "DSCF4133, full screen", its bar's words the live description. The palette gains "View full screen" (E) and, over the view, "Leave full screen" (Esc). Keep and Clear leave its bar on a roll past review, as they leave the ShortcutBar. | The owner's pick, 2A: the largest photo that behaves the same in every browser, with no message of the browser's on each entry, and Esc stays the app's. No new colour: the pairs are the ShortcutBar's and the tile caption's. |
| 66 | Edit's key is ⇧E, which amends call 48 by one key: the ShortcutBar's faded hint reads ⇧E Edit after Open (or Back), the side panel's button and the palette's row carry ⇧E, and ⇧E says "Edit is coming. Nothing changed." The shortcut handler names a letter pressed with Shift apart from the letter alone (`shift+e`), and still drops ⌘, Ctrl and Alt. | The owner's answer: "Edit's key: ⇧E". E now opens the LargeView. A faded hint keeps Edit findable by keyboard, as call 48 asked. |
| 67 | The toast after a decision on one shot names it: "Kept DSCF4135.", "Cleared the keep on DSCF4135." A decision on many shots at once ("Keep picks") keeps its count, "Kept 3 shots." | The owner's "as recommended": focus has left the shot by the time the toast shows, so the toast says which shot Z undoes. |
| 68 | Three things the LargeView's mockup did not draw. A decision the server refused, and a failed undo, show at the top of the view as they are pinned under the SheetHeader: the InlineError's "A refused decision" on `canvas` with a `line` rule below, `space-3` round it, scrolling in itself past half the window's height, and the photo fitted in the space left. The screen under the view leaves its copy out while the view is open. The Toast is one toast that moves into the view and back, so its 8 seconds go on. Below 640px a tap on the ShotDetail's photo does nothing new, the palette's "View full screen" is the way in, and each key of the view's bar takes presses over 44px of height (an unseen target 12px above and below, the rows `space-6` apart) while it looks as it does above 640px. | A refused decision is an error, and an error shows where the failure is (InlineError): under the modal it would go unseen until the view closed, and the toast that said "Kept" has already been taken down. A toast that restarted on every E or Esc would stay longer than 8 seconds and be read twice. The mockup's phone section says the shot detail's photo is already full width there, and call 45 gives every phone control a 44px target. |
| 69 | `?` opens the ShortcutSheet, a new component: the CommandPalette's panel up to 1240px wide and 56px from the top, the keys in columns at least 200px wide in five groups (Moving, Deciding, Viewing, Going to, App), a filter "Find a shortcut" with focus on open, and "⌘K Commands" in its foot. Four things the mockup left open. The count of rows found is announced politely ("3 shortcuts") and only once something is typed. The nothing-found line ends with the palette's Keycap, so it reads "Ctrl K" where the machine has no ⌘. ⌘K while the sheet is open closes it and opens the palette, and the palette's "Keyboard shortcuts" closes the palette and opens the sheet: one window at a time. Closing gives focus back to what had it before the sheet opened, or to the focused shot when that is gone. | The owner's pick, A, in [261213-shortcut-sheet](../brand/design-system/mockups/261213-shortcut-sheet/README.md). Two modal windows over each other would hold focus twice. A count read on every open would repeat what the list shows. |
| 70 | After G the next key is a place, and only that. A held G waits on, and the palette or the sheet opening ends the wait, so what is typed there is never taken for a place. R goes to the roll list, C to the contact sheet of the last roll open in this tab (the app's start, the newest roll in review, when none was), Esc cancels, and any other key ends the sequence and does nothing else: G then P never keeps. Shift alone waits for the letter. A key with ⌘, Ctrl or Alt ends the sequence and does its own job. The shortcut bar lists the places in place of its hints for the 1.5 seconds, in a polite live region; the places come from the keyboard map, so Settings and Profile join the bar with their screens. A screen with no bar (the roll list) takes G all the same. | "One key, one meaning" in the mockup's notes. A key that ran after a G the reader forgot would surprise more than a key that did nothing. |
| 71 | ⇧A is Approve roll's first press wherever the button works (a roll in review, Approve roll not already between presses): on the contact sheet, and from the shot view and the large view, which give way to the contact sheet first. Focus lands on "Approve 17 shots", so ⏎ is the second press and Esc cancels. The third press on a roll with nothing kept, "Approve and keep nothing", always takes focus on Cancel, so ⇧A ⏎ ⏎ deletes nothing. A press of the button itself or the palette's "Approve roll" still puts focus on Cancel. On a roll past review ⇧A shows the toast P shows there, and with a change not saved it shows "Approve roll is off" where the reader is, without leaving the shot view. ⇧J and ⇧K open the contact sheet of the next and the previous roll in the roll list's order; at either end nothing happens, and with no roll on screen ⇧J opens the first roll and ⇧K the last. ⇧T switches the theme, and a second press switches it back. None of the four repeats when held, runs in a field, runs with ⌘, Ctrl or Alt held, or runs while the palette or the sheet is open. | The owner's "Yes, all recommended". The keyboard reader asked for the approval by key, so the key's answer sits under the next key; a pointer's first press is a slower, more deliberate act, and Cancel stays the safe answer there (call 9). Keeping nothing deletes every shot 14 days after the close, so that press stays deliberate for every reader (call 37). |
| 72 | The palette is named "Commands", in its field's label and as the side column's foot, "⌘K Commands". Its rows show their keys from the one keyboard map: "Approve roll" ⇧A, "Switch to light theme" ⇧T, and a new first row under Go to, "Roll list" with G then R. A last heading, Help, holds "Keyboard shortcuts" with `?`, found by "short", "keys" and "help". It is absent on a phone, taken as a window under 640px whose pointer is coarse, so a narrowed desktop window still lists it. | The search mockup's decision 5: `/` is Search, ⌘K runs commands. The shortcut mockup's palette draws the Roll list row. A phone has no keys to list. |
| 73 | The account sits at the foot of the side column as three rows, Profile, Settings and Log out, above the hint and under a `line` rule, drawn as the RollList's rows: `body`, a `tile` hover, and on the page that is open the current roll's `tile` fill, `accent` marker and `aria-current="page"`, with no roll current. Below 1000px the top bar does not change: the rows sit at the foot of the Rolls screen, 44px tall on a phone. Log out asks nothing and shows the LoginScreen. On a server with no login Log out is absent, and Profile has no form. | The owner's pick, 1A, over the recommended menu. Nothing is lost by a stray Log out and the way back is one form, so a question would only add a press. A row that would do nothing is absent, as in the palette. |
| 74 | A new password needs at least 15 characters and nothing else, at most 1024, counted as Unicode code points as the server counts them (an emoji is one). The browser checks, before it sends anything and in the server's order, that no field is empty, the length, and that the two new ones match; the server checks all three again and the current password. The maximum is not shown until it is passed. A field to type again is emptied and takes focus. | NIST SP 800-63B (revision 4) asks for 15 where a password is the only factor, and for no rules on kinds of characters. The same order on both sides gives the same message whichever side catches it. A browser's `String.length` would count an emoji twice and disagree with the server. |
| 75 | A changed password's result is a plain note, InlineError's sibling: the same panel, "Password changed." in `label` and `ink` with no glyph, then its three facts as a list, with `role="status"`. A failure is an InlineError above the form. | Nothing failed, so `error-ink` is wrong, and green is for a kept shot only. The words say it worked; colour would say more than they do. |
| 76 | Six things the mockup did not draw. Profile's and Settings' title takes focus when the page opens, and "Back to contact sheet" and Esc go to the contact sheet of the roll open last, or to the opening page when none was. Their ShortcutBar reads Esc Back, ? Shortcuts, ⌘K Commands. A change the server holds back reads "The password change is paused." with the reason, "After 5 failed logins in a row, the server makes the next one wait." and the seconds left, as the LoginScreen counts them. A password set with `image-roll reset-password` reads "Reset on the server on 2026-12-13 at 14:02". Settings that did not load are an InlineError with "Retry settings", and the theme still works. The documentation server reads "Set. Passages link to `https://documentation.itsa-pizza.com`." or "Not set. The search finds shots only.", with its three settings. | The current password counts toward the login's wait ([ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md)), so the form says the wait as the login does. Esc on a page leads back to the work, as on the shot view. The documentation search was built after the mockup (W6). |
| 77 | G then S opens Settings and G then P Profile, listed in the keyboard map under Going to after G then C. The palette's Go to gains "Open profile" and "Open settings", after "Roll list", each absent on its own page. | The owner's "Yes, all recommended" on the G sequences ([261213-shortcut-sheet](../brand/design-system/mockups/261213-shortcut-sheet/README.md)). A command that would do nothing is absent. |
| 78 | Typed passwords keep Profile. While any of its three fields holds text, Esc and the app's keys that go elsewhere (the G places, ⇧J, ⇧K) do nothing; Esc goes back once the fields are empty. The sidebar's rows, the palette and the browser's own Back still leave, since each is a choice. When the login's wait starts, the button that had focus is switched off, so focus goes to "Current password", emptied, where the next try starts. Confirmed by John 2026-12-14. | The lead's call after review, confirmed by the owner: Esc pressed from habit on the button would throw away three typed passwords with no word. A question before leaving would add a dialog the mockup does not have, so the keys simply stay. A switched-off button cannot hold focus, and focus left on the page body is lost to a keyboard and a screen reader. |
| 79 | `/` opens the SearchPanel, a new component on the CommandPalette's panel (mockup A). Seven things the mockup did not draw. The answer's "Sources" are rows of the doc's number and its path in `code` ("1 `docs/analysis.md`"), not its title and section, and the answer has no "[1]" marks: the chat sends its reply whole, in markdown, with the docs it read as a list of paths ([api.md](api.md) §4.16). The markdown is read into paragraphs, lists, headings (set in `label`), code, bold, italic and links, each set as text; a link opens only an `http` or `https` address, in a new tab, and any other address leaves its words without a link. A shot search that fails is one line in `error-ink` under the shots' heading, as the documentation server's: "The server didn’t answer, so no shots are listed." A question with no prefix asks for no shots, as the mockup's prototype does. Under 2 characters nothing is asked. An answer that didn't arrive has a secondary "Ask again" Button where "Stop" stood, so a pointer and a phone can ask again without ⏎. Opening a found shot closes the panel and the LargeView and opens the shot view on its roll. On a phone the panel sits `space-2` from the edges and the top. | The documentation server's chat has no citation marks to map and no titles in its sources (F2). Server text set as HTML could run a script; text cannot. A failure that says nothing would read as "nothing found". The rest follows the mockup's words where it gave them. |
| 80 | The side column's foot lists "/ Search" above "⌘K Commands", and each is a button drawn as the hint: 24px tall, `space-2` at the sides, a `tile` fill on hover, the focus ring on focus. A press opens its panel. Confirmed by John 2026-12-14. | The plan's rule that every key has a pointer path: from 1000px up the top bar's buttons are gone, and the foot's text was the only sign of either panel. The look at rest is the mockup's. |
| 81 | `/` is one row of the keyboard map, "Search" under Going to with the note "Shots and the docs", the slash's name "Slash". The ShortcutBar adds "/ Search" before "⌘K Commands" on every screen that shows the bar, Profile and Settings included. A held `/` opens the panel once and types nothing into its field. ⌘K over the panel closes it and opens Commands, as over the ShortcutSheet. While the panel is open no key of the screen or the app runs. | The shortcut sheet's mockup listed Search under Going to with "Shots, rolls and the docs"; search finds no roll, so the note leaves rolls out. Search works on every screen of the shell, so its hint is on every bar. |
| 82 | Ask's steps (2B) are drawn from the relay's `status` events by fixed rules the mockup's prototype only implied. "Asking the documentation server…" stands alone until the first search or read; a `thinking` before any step keeps it. A `thinking` after a step adds "Writing the answer…", which is only ever the last row: a search or a read after it takes its place, and a doc read again removes it without adding a row. A search with no words reads "Searching the docs…" and "Searched the docs". At most the 20 newest rows are listed. | The brief's rules on the README's word table. The mockup's done form "Asked the documentation server" would add a row with no content once a step follows. A writing row kept in the middle would say the answer was being written while the chat went on searching. The public chat takes at most 3 tool rounds, so 20 rows is far above a real answer and only bounds a stream gone wrong. |
| 83 | The step list is a `ul` inside a `role="status"` block, not a `ul` with `role="status"` as the mockup drew it. Each row has a 4px dot in its colour, `space-3` before its text. | A list whose element takes another role loses its list, and axe fails each `li` outside one. The block keeps the status for a screen reader and the list its count. |
| 84 | The ↗ is a fifth glyph in the system's set (`assets/Icons/out.svg`, `StateGlyph` `out`), and takes `ink-secondary` beside a path in `ink`, the one glyph that does not take its word's colour. | The mockup's 1A, measured there: 7.2 and 7.4 on `panel`, 5.8 and 6.8 on a highlighted row's `tile`. A glyph in the path's `ink` would read as part of the path. |
| 85 | A doc read again is drawn as the last row, "Reading `README.md`…", like "Writing the answer…": the next step takes its place and it is never kept as a done row, and the doc's earlier "Read `README.md`" row stays once. Call 82's "a doc read again adds no row" is narrowed to that. | The lead's call after review: adding no row left the step before it, a search, showing as current while the chat was reading. The list keeps one done row per doc, as the mockup's "a doc read twice is listed once" asks. |
| 86 | The line for an answer that didn't arrive is "The documentation server didn’t finish the answer. Press ⏎ to ask again.", in place of "The documentation server stopped answering, so the answer isn’t complete." An empty reply is no answer and takes this line. | The lead's call after the deploy of 2026-12-14: the public chat sent an empty reply when it ran out of tool rounds (2 of the last 5 questions), and the panel drew an empty answer above its sources. "Stopped answering" is untrue for that case; "didn’t finish" is true for every case the line covers. |
| 87 | The moves are vim's beside the arrows. H and L are the previous and the next shot, as ← and →. J and K are the shot below and above, as ↓ and ↑, and wherever the arrows do nothing (the shot detail, the large view) they do nothing. X clears the keep, as U does. ⇧J and ⇧K stay the next and the previous roll. The keyboard map lists each with its arrow ("L or →", "H or ←", "J or K or ↓ or ↑") and U with X ("U or X"); the shortcut bar and the large view's buttons show L and H, and U alone. Call 51's "X does nothing" and call 44's J and K as next and previous give way to this. Decided by John 2026-12-14. | The owner's words: "h and l should be left and right, respectively. x should be the same as u for “not-picking” an image. j should be down (next row) and k should be up (previous row)." X clears and never rejects, so the app keeps two states ([ADR-0013](adr/0013-keep-or-nothing.md)). The letters lead each row, as J led before, so a reader whose hands stay on the letters sees them first. |
| 88 | G goes back to the contact sheet at once in the shot detail and the large view, as Esc does there; from the large view over the shot detail it goes all the way to the sheet. The same press starts the G keys, so G then R, C, S or P carries on from the sheet. On the sheet and every other screen G only starts them, as before. The keyboard map's "Back to contact sheet" row reads "Esc or G", with the note "Shot view and full screen. G also starts Going to". The bar and the palette still show Esc. Decided by John 2026-12-14. | The owner's words: "the `g` key should go back to the grid view (same as `esc` when in full screen mode)", and his pick that the same G still leads the G keys with no delay. One row with a second key and a longer note changes the sheet least. |
| 89 | The current shot's focus ring is 4px, the keep ring's weight, at the same 2px offset round the whole tile; every control's ring stays 2px. A straight, even frame round photo and caption against the keep ring's rough oval round the photo alone, so shape tells them apart, not colour. Option A of [261215-current-frame](../brand/design-system/mockups/261215-current-frame/README.md), John, 2026-12-15 |

## 11. Mockup values changed

None. Every colour pair the system uses passes in both themes with the mockup's values.

| Pair | Needs | Dark | Light |
| --- | --- | --- | --- |
| `ink` on `canvas`, `panel`, `tile` | 4.5 | 15.79, 15.01, 13.78 | 15.27, 16.65, 13.48 |
| `ink-secondary` on `canvas`, `panel`, `tile` | 4.5 | 7.80, 7.42, 6.81 | 6.56, 7.15, 5.79 |
| `error-ink` on `canvas`, `panel`, `tile` | 4.5 | 10.07, 9.57, 8.79 | 6.27, 6.83, 5.53 |
| `keep` on `canvas`, `panel`, `tile` | 4.5 | 11.02, 10.48, 9.62 | 6.02, 6.57, 5.32 |
| `on-accent` on `accent` | 4.5 | 9.07 | 6.13 |
| `on-ink` on `ink` | 4.5 | 15.79 | 16.65 |
| `accent` and `focus` on `canvas`, `panel`, `tile` | 3.0 | 9.29, 8.83, 8.11 | 5.55, 6.05, 4.90 |
| `on-notice` on `notice`, and `notice` on `on-notice` | 4.5 | 7.81 | 12.52 |
| `on-notice` on the bar's track: `canvas` in dark, `control-border` in light | 3.0 | 16.96 | 3.75 |
| `focus` on `notice` | 3.0 | 4.28 | 5.11 |
| `control-border` on `canvas`, `panel`, `tile` | 3.0 | 4.10, 3.90, 3.58 | 3.62, 3.95, 3.20 |

## 12. Questions for the owner

1. **Approve roll's confirm step.** Answered 2026-12-12: option 1a of [261212-approve](../brand/design-system/mockups/261212-approve/README.md). Approve stays two presses in place, with no dialog. Calls 34 to 38 of section 10 say how it is built.
2. **Edit before the edit view exists.** Answered 2026-12-12: option 5a of [261212-edit-coming](../brand/design-system/mockups/261212-edit-coming/README.md). Edit shows in the shortcut bar, the palette, the side panel and the phone bar at 40% opacity, marked `aria-disabled="true"`, and E or a press says "Edit is coming. Nothing changed." Call 48 of section 10 says how it is built.
3. **Videos in the counts.** "48 shots" includes the 2 videos. Should the header count photos and videos apart?
4. **The reason shown for a blurry shot.** Answered 2026-12-12: option 6a of [261212-blurry-and-soft](../brand/design-system/mockups/261212-blurry-and-soft/README.md). The words are exactly "Blurry" (below the blur floor) and "Soft" (from the floor to the soft threshold), never both, set like any other reason with no special weight. The voice file's example "Subject soft" became "Soft". Built in [analysis.md](analysis.md) §5.1.
5. **Opening a shot by pointer, and next and previous on a phone.** Answered 2026-12-12: option 4c of [261212-opening-a-shot](../brand/design-system/mockups/261212-opening-a-shot/README.md). Calls 42 to 44 of section 10 say how it is built.
