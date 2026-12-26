# The sheet and the search say when an edit can't be shown

John, on 2026-12-26: "the app (and search row) should say if an edit cannot be shown. its ok to only know _why_ an edit cant be shown upon opening the image."

1. **The pick is A** of the mockup [261226-edit-not-shown](../brand/design-system/mockups/261226-edit-not-shown/README.md): the tag says "Edit not shown" in the place of "Edited", and a search row says it after the time.
2. **The tag was false before.** It said "Edited" on the plain photo, and only a screen reader heard the truth. The shot view's tag and the large view's bar said it too. All of them say the new words now.
3. **On a narrow tile the two tags stack.** Side by side they need a tile of about 185 px.
4. **Found on the way:** the browser draws a white frame round an `<img>` with no address, so each edited photo flashed one for up to 300 ms. Such a picture is hidden now.
5. **Not covered:** a file found damaged while the picture is made is known from the next answer of the roll on, so the tag can say "Edited" until then. While a layer of the composition overlay is on, the shot view shows the plain photo and its tag says "Edited", as before.
6. **The review found two faults,** both fixed: the stacked tags covered "Retry preview" on a tile whose preview had failed, and the shot's page kept the words after its RAW file got ready while Edit was open.
