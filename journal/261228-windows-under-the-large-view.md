# Three windows opened under the large view

The owner reviewed a roll and reported that `?` does nothing in full screen.

1. **The window did open, under the photo.** The large view and the app's own windows (the shortcut sheet, the palette and the search panel) shared one layer, so the last one in the page covered the others. The large view comes last once a screen was built anew, as after going to a shot and back. On the first screen opened it does not, also when that is a roll opened by its address, and a jump with ⇧J from the first sheet reuses that screen.
2. **All three were hit, and each took the keyboard with it.** The photo then ignored every key until Esc.
3. **The tests passed.** They press E on the first contact sheet they open, the one case where the order in the page is the other way round. Playwright's `toBeVisible` also counts an element as visible while another covers it, and `elementFromPoint` looks through a modal that lies under another. The new tests open the roll from another page and ask what covers what.
4. **The three windows now have a layer of their own** ([frontend.md](../docs/frontend.md) §5 item 6).
5. **The review found two more.** After the palette or the search panel closed, the focus went to the shot under the large view. And `?` and `/` did nothing on a slider of the scoring weights. Both are fixed too.
