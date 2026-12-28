# Three windows opened under the large view

The owner reviewed a roll and reported that `?` does nothing in full screen.

1. **The window did open, under the photo.** The large view and the app's own windows (the shortcut sheet, the palette and the search panel) shared one layer, so the last one in the page covered the others. On a roll reached from inside the app the large view comes last.
2. **All three were hit, and each took the keyboard with it.** The photo then ignored every key until Esc.
3. **The tests passed.** They open the roll by its address, and then the order in the page is the other way round. Playwright's `toBeVisible` also counts an element as visible while another covers it, and `elementFromPoint` looks through a modal that lies under another. The new tests go by way of the app and ask what covers what.
4. **The three windows now have a layer of their own** ([frontend.md](../docs/frontend.md) §5 item 6).
