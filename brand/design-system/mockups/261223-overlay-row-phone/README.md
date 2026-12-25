# The overlay row on a phone

**Question:** where does the "Overlay" row sit on a phone, so that a tap on Next shot never lands on Depth? These stay as they are: the row's three buttons and its legend, next and previous and their 36px, the bar at the foot, every word of the row, and the shot view at 640px and wider, which has no Next shot button.

**Status:** picked, A (2026-12-23). Built.

**Link:** https://claude.ai/artifact/35SFbPnSkCoENtHmDVooJ6 (private, created 2026-12-23; slug `10d0d072-e7a6-4273-81db-690f2ffce8c7`).

## Why

The shot shows at once and its overlay's answer comes later (`frontend/src/stores/overlay.ts`). The row then appears between the photo and next and previous (`frontend/src/views/ShotView.vue`) and pushes them down 72px: 12 of margin, 16 of label, 8 of gap and 36 of buttons. `frontend/e2e/opening.spec.ts` waits for the row before each tap because of it.

Two more things show in the mockup:

- **It moves twice.** A new shot starts without its row, so Next shot jumps up 72px, and down again when the row comes. A quick second tap can also land on nothing.
- **A layer that is on makes it worse.** It stays on from shot to shot, so its legend comes with the row. With Depth on, Next shot moves 229px here.

## Options

- **A. Under next and previous.** (Recommended.) Next and previous come straight after the photo, and the row and its legend come under them. Next shot never moves. A shot with no overlay: no cost. Cost: the shot's name and score move down 72px when the row comes, and the row sits 48px further from the photo.
- **B. Room kept from the start.** The row stays where it is, drawn faded until the overlay comes. A shot with no overlay loses 72px to one line, "This shot has no overlay." Cost: every shot gives the room, videos too, and with a layer on the legend still pushes Next shot, 157px here.
- **C. In the panel, under the score.** Next shot never moves. A shot with no overlay: no cost. Cost: the row is about 180px below the photo, its legend can fall below the screen, and a phone and a wide screen no longer share one order.

**Why A:** it fixes both the row and the legend, costs nothing on a shot with no overlay, and keeps the row near the photo. What still moves is text, which takes no tap.

| Measured on the mockup's phones | Today | A | B | C |
| --- | --- | --- | --- | --- |
| Next shot moves when the row comes | 72px | 0 | 0 | 0 |
| Next shot moves with Depth on | 229px | 0 | 157px | 0 |
| The shot's name moves when the row comes | 72px | 72px | 0 | 0 |
| Room taken on a shot with no overlay | 0 | 0 | 72px | 0 |

## What the design system lacks

No token and no component. The pick changes sentences that say where the row sits: A and C in the ShotDetail and CompositionOverlay READMEs, B there and in the CompositionOverlay's "No overlay" state, which says such a shot has no row. A also lets the end-to-end test tap without waiting for the row.

## The pictures

The drawn stand-ins of `../shared/photos.js`. No photograph is loaded. The layers are drawn roughly, because the question is the row. The delays (0.15, 0.4 and 1 second) are chosen to feel the difference and are not measured on the server.

## Decision

A, picked by John on 2026-12-23. Below 640px next and previous come straight after the photo, and the overlay row and its legend come under them, in the DOM as on screen. At 640px and wider nothing changes. The app measured at 390px: "Next shot" moved 72px when the row came and 229px with Depth on, and now moves 0px in both.

## Rounds

- **1, 2026-12-23:** today's screen and A, B and C, with the late row replayed on all four, a shot with no overlay and Depth on.
- **Pick, 2026-12-23:** A.

## How this mockup is built

`index.html` is the page and measures its own table. `try.html` is one phone at the window's size, which counts the taps that miss. `proto.js` and `proto.css` draw the phone.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261223-overlay-row-phone
```
