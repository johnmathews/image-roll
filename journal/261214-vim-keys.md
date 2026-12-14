# Vim's moves in the review screens, and G back to the grid

> Purpose: why H, J, K, L, X and G changed meaning on 2026-12-14, and how the change was kept to the one keyboard map.

## 1. Why

John asked on 2026-12-14: "h and l should be left and right, respectively. x should be the same as u for "not-picking" an image. j should be down (next row) and k should be up (previous row)." Until then J and K were the next and the previous shot, and X did nothing (call 51, from the keep-or-nothing change).

## 2. What changed

1. H and L do what ← and → do: the previous and the next shot, across groups, on the contact sheet, the shot detail and the large view.
2. J and K do what ↓ and ↑ do: the shot below and above on the contact sheet. In the shot detail and the large view the arrows by row do nothing, so J and K do nothing there either. The old meaning of J and K is gone.
3. X does what U does: it clears a keep and moves on, and on an undecided shot it writes nothing and moves on. It is never a reject, so [ADR-0013](../docs/adr/0013-keep-or-nothing.md)'s two states stand.
4. ⇧J and ⇧K stay the next and the previous roll. ⇧X is no key.
5. H, J, K and L repeat when held, as the arrows do. X acts once per press, as U does.

## 3. How

1. `lib/keymap.ts` stays the one source. Its rows read "L or →", "H or ←", "J or K or ↓ or ↑" and "U or X". The shortcut bar, the palette and the large view's two buttons take the first key of a row, so they show L and H, and U alone. The large view's buttons now read their keys from the map in place of a hard-coded J and K.
2. `SheetView.vue` and `ShotView.vue` bind each new key to the same handler as its arrow or U, so the two can never drift apart.
3. The call is number 87 in [brand-design.md](../docs/brand-design.md) §10. It replaces call 51's "X does nothing" and call 44's J and K as next and previous. The design system's component READMEs and previews show the new keys.

## 4. Open choices

1. The row move stays one row in the shortcut sheet, with four keys. Two rows, "Shot below" (J or ↓) and "Shot above" (K or ↑), would read more plainly but add a row and two new phrases to the sheet; that is John's call if the four keys read badly.
2. The letters lead their rows, as J did, so the bar and the large view show L H for "Next and previous", next first. "H L Previous and next" would follow the keyboard's left-to-right order.

## 5. G back to the grid

1. John asked the same day: "the `g` key should go back to the grid view (same as `esc` when in full screen mode)". His pick: in the large view and the shot view a plain G goes back to the contact sheet at once, as Esc does, and from the large view over the shot view it goes all the way to the sheet. The same press starts the G keys, so G then R, C, S or P carries on from the sheet. On the sheet and every other screen G only starts them, as before. It is call 88.
2. The keyboard map's "Back to contact sheet" row reads "Esc or G", and its note "Shot view and full screen. G also starts Going to". The bar and the palette still show Esc. The note's "full screen" means the word "full" now finds this row beside "Full screen", and `g` finds it beside the four G sequences.
3. `appKeydown` takes a `leave`, run on G's press besides the wait; `App.vue` passes one that closes the large view and, on the shot view, goes back to the sheet. Esc's way back from the shot view moved into `router/backToSheet.ts`, so G and Esc share it: the sheet's address is reused when it is the one before, otherwise replaced.
4. The way back can take a moment (`router.back()` is asynchronous), and a place pressed meanwhile at keyboard speed could have landed on the sheet instead of the roll list. So a place waits for the way back to arrive. An end-to-end test presses G then R from full screen over the shot view at full keyboard speed and lands on the roll list.
