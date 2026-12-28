# The R and A keys on the screens

R turns the photo and A sets its exposure, on the contact sheet, in the shot view, in full screen and in Edit. How it works is in [frontend.md](../docs/frontend.md) §18.6. This entry has what was decided on the way.

1. **A turn is counted, not looked up.** The sheet's data does not say how far a photo is turned. So the store counts the quarters drawn and those with no answer yet, and the photo on screen is drawn turned by the difference. The server's picture takes its place in the same frame as that turn ends. An end-to-end test reads the photo at every frame: it is never empty, never unturned again and never turned twice.
2. **A turn without an answer has no Retry.** It may be saved, and a second one would turn the photo further. An exposure can be sent again, for the same request gives the same figure.
3. **A refusal of one kind stays when another kind is saved.** A keep that is saved says nothing about a turn that was not.
4. **The overlay's layer goes at R and A.** It lies on the photo as it was taken. With it on, both keys seemed to do nothing.
5. **The toast of A comes with the answer,** for only the server has the figure. When the reviewer did something else meanwhile, the toast of that stays: its Undo and Z must name the same change.
6. **The page stops asking at the server's `null`,** and remembers that on the next screen. Each question reads the dataset and could keep its disks awake.
7. **The loaded picture itself goes on the page.** At first the `<img>` got the new address. A run of the whole suite caught an empty photo at the swap: the browser asked the server for the picture again. The element that had loaded now takes the place of the one before.
8. **Left as it is:** a photo whose edit has a preset and whose RAW is not ready. The server sends it as it was taken, so R shows for a moment and the photo then goes back, with "Edit not shown" on it. The turn is saved, and shows once the RAW is ready.
9. **What an independent review found.** Z pressed before the answer to an A that changed nothing took back an older decision: that A counted as a write that worked. The queue now tells a write that changed nothing from one that did, for decisions and turns too, and drops a Z straight behind it. A refused turn said that the photo was as it was, though other turns of it were saved. The toast lay on "Auto exposure" in the side panel. In crop mode nobody heard a turn. One test read a picture that the server was still making, got a 503 and failed: it now asks again.
