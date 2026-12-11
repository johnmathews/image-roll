# The review front end is Vue 3 with Vite and Tailwind v4

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The README proposed "htmx or Svelte" for the review app. The app is keyboard-first: a contact sheet with focus that moves between shots, keep and reject on single keys, undo toasts, a command palette and a shot detail view. That is client-side state, which a server-rendered htmx page handles poorly.

The owner's six other projects with a design system all use Vue 3, Vite and Tailwind v4. The design-system skill's component guidance (tokens mapped into Tailwind, shadcn-vue on Reka UI, the accessibility spec) is worked out on that stack.

The owner chose on 2026-12-12: "vue 3, vite, tailwind v4."

## 2. Decision

1. The review front end is a single-page app in `frontend/`, built with Vue 3, Vite and Tailwind v4, in TypeScript.
2. It talks to the FastAPI review API over JSON. FastAPI serves the built files, so the app deploys as one service.
3. Styling comes from the design system's tokens in `brand/design-system/`. Components are owned source on Reka UI primitives.
4. Tests use Vitest for units and Playwright for the accessibility and phone-width checks.

## 3. Consequences

1. The repository holds two toolchains: uv for Python and npm for the front end. CI runs both.
2. The container image needs a Node build stage. The runtime image stays Python only.
3. The review screens match the owner's other apps in structure, so components and checks carry over.
4. htmx and Svelte are ruled out. Moving later means rewriting the front end. The API does not change.
