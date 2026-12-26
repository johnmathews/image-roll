# A save belongs to its photo

An independent review of the Edit view found that edits could be lost in silence. Most of it had one cause, and it is fixed ([frontend.md](../docs/frontend.md) §18.1, #14).

1. **The cause.** The store had one "saving" for the whole view. A reader who left with Esc during a slow save and opened another photo found that one inert, and a save that failed then said nothing. An old save could also close a view that was opened again. The store now keeps each save with its photo: what was sent, from which version, and whether its view is still open.
2. **An error is a toast in one case now:** a save that failed after its view was left. Nothing else on the page can say it. It has "Open edits" and no key, because Z means something else on every page.
3. **Esc during a save leaves the view, from crop mode too.** The crop is part of what was sent, so taking it back on screen alone would show something else than what is saved.
4. **Discarded edits come back through Undo alone.** Before, any next visit to the photo brought them back, even after a save and its undo.
5. **The wait for the RAW goes on after a 5xx.** One busy moment of the server used to end it with "The RAW file couldn’t be prepared." An answer such as "this roll is approved" still ends it, for asking again changes nothing. The second review found that an error that stays was then never said. It is said after three failures in a row or 10 seconds, while the questions go on.
6. **Without a graphics card** the stage was empty beside a panel that worked. The camera's JPG is there now, with a line that says so. The crop's frame is absent then: it would lie on a photo that shows none of the edits.
7. **A screenshot found a loop.** On a phone the notice of a failed drawing makes the stage smaller, a new size drew again, and the notice went and came for ever, with a request each time. A failed drawing keeps its size now.
8. **What the first tests missed.** The reviewer broke the code in ways that no test noticed, such as a late answer for another photo. `editPhoto.ts` had no test of its own. Each of those breaks now fails a test.
9. **A preset that is gone** had its reason in the shot detail alone. The large view's bar has it now, and a tile says it to a screen reader.
