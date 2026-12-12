# The review front end (W11)

**Date:** 2026-12-12.

The browser app in `frontend/` now exists: the roll list, the contact sheet and the shot detail, built from the design system and served by `image-roll serve`. [docs/frontend.md](../docs/frontend.md) is the living account. This entry records the calls made on the way and why.

## 1. Calls made during the build

1. **Approve roll takes two presses.** The design system drew one press. Approving is the one action undo cannot reverse, so the button now gives way in place to "Approve 39 shots" and "Cancel", with focus on Cancel. No dialog opens. The design system's `ApproveRoll` preview and notes changed first, then the app.
2. **Edit is hidden.** The design system draws an E key and an "Edit shot" button. Editing is not built, so the app shows neither in the shortcut bar, the palette, the detail view or the phone bar.
3. **Two batch commands in the palette.** "Keep picks" and "Reject suggested rejects" use the API's batch route, so one toast and one undo cover the whole batch. They were added to the design system's `CommandPalette` preview and notes first.
4. **Focus is state.** The store holds the focused shot. The ring is drawn from that state, so it stays on the shot while a button has the browser's focus, and one watcher on the sheet moves the browser's focus. No tile watches anything.
5. **Requests that change a roll go out one at a time.** A decision shows at once and is sent in order. An undo pressed straight after a decision always reaches the server after it.
6. **Undo follows the server.** Undo is never drawn before the answer, because only the server knows which action is the last one.
7. **A click focuses, a double click opens.** The design system says a click moves focus and does not say how a pointer opens a shot. On a phone the palette's "Open shot" does it. This one needs the owner's view.
8. **The theme script is a file.** `public/theme.js` sets the remembered theme before the first paint. An inline script would do the same and would break under a strict script policy.
9. **Node 22.22.0** for the build, CI and the image, the version the owner's other projects use. Node 22 leaves maintenance in April 2027.

## 2. What the API does not give yet

1. No route reads the event log. The end-to-end test reads it through `Catalogue` in a short Python call.
2. No analysis progress, so the roll list cannot say "Analysing 64 of 112 shots".
3. No poster and no resolution for a video, so a video shows "No preview" and "MOV".
4. Fonts leave the container image as `application/octet-stream`. Chromium loads them all the same.

## 3. What changed outside `frontend/`

`.gitignore`, `.dockerignore`, `Dockerfile` (a Node build stage pinned by digest), `pyproject.toml` (the built app is a wheel artifact), `.github/workflows/ci.yml` (jobs `frontend` and `e2e`), `CLAUDE.md`, `docs/development.md`, `docs/frontend.md`, and four files of the design system: the preview and the notes of `ApproveRoll` and of `CommandPalette`.
