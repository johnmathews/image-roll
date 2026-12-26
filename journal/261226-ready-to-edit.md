# The count of photos that are ready to edit

The roll's header now counts the kept photos that Edit opens at once: "12 of 17 ready to edit" (#14, W31). John picked option A of the mockup. The design is in calls 155 to 157 of `docs/brand-design.md`, and how it asks the server in `docs/frontend.md` §12.2.

1. **One reason at most.** The server can report the quiet hours and a full disk together. "More from 09:00" would be false then, so what a person has to put right goes first.
2. **"A program on the server is missing or wrong"** covers all three cases of `program`: missing, not running, and another version. The words "is missing" alone would be false for the last.
3. **The answer outlives the page.** Every photo that is opened takes the roll page away. Without a store each way back would ask again and wake the disks at night.
4. **A keep at night asks too,** 30 seconds after the last one. The save has just used the same disks, so the question wakes nothing.
5. **With only failed photos left the server gives no `waits_until`,** so the page can't know the quiet hours. A return to the page asks once then, at night too.
6. **End-to-end tests ran in the machine's own quiet hours.** A photo that waits reads otherwise between 00:00 and 09:00, so one test took two sentences. The demo server has no quiet hours now unless a test or `QUIET=` names them.
7. **P acts on the current shot,** which is not always the one with DOM focus. A first version of the end-to-end test focused a tile by hand and kept nothing.
8. **The longest words pushed Approve roll to a row of its own.** The counts now wrap inside the room between the title and the buttons, so the button keeps its place.
9. **The review of the finished-photo screens** came in while this was built. Its finding on a browser clock that is ahead held here too. Its eight fixes are in the entry of those screens.
