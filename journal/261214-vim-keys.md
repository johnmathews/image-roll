# Vim's moves in the review screens

> Purpose: why H, J, K, L and X changed meaning on 2026-12-14, and how the change was kept to the one keyboard map.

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
