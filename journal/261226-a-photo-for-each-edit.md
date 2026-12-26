# 2026-12-26: a finished photo for each edit

Approving a roll now gives every edited keeper one more photo in Immich, on top of its originals (#14, [ADR-0048](../docs/adr/0048-a-finished-photo-is-frozen-at-approval.md)). How it works is in [promote-upload.md](../docs/promote-upload.md) §17.

## 1. What was decided on the way

1. **Quiet hours are a setting,** `IMAGE_ROLL_QUIET_HOURS`, by the clock in Amsterdam whatever the server's zone is. Both nights on which the clock changes are tested.
2. **A changed recipe fails with a reason.** The edit is frozen by then, so a person may have the photo made with the new recipe (`--with-new-recipe`), and the event says so. No code does it by itself.
3. **A stack that the owner made is merged whole.** Immich leaves the rest of it behind otherwise, once with a single photo in it.
4. **When Immich is away the run stops at the first photo.** Trying each of a hundred would take 30 seconds or more apiece, and give each a pause of its own.

## 2. What was found out

1. **exiftool refuses to start on its own leftover.** A kill during the tags left `…_exiftool_tmp`, and every later run failed on it. The next run now clears the folder's half-made files first.
2. **The ends of the tones come from the reduced picture.** Fine grain is averaged away in it. Read from the full picture, the black point would move the photo another way than the Edit view showed.
3. **Immich's timeline shows only the cover of a stack.** A finished photo in the trash hides its originals. The runbook says what to do (§7.10).
4. **Immich reads the time from eleven tags, in its own order.** The test reads the original and the photo in that order.

## 3. What the review found

1. **Another look than was approved, without a word.** A LUT that the disk did not give counted as no LUT. For a photo without a preset that is a valid state, so it was frozen that way. The one look-up now tells three things apart: absent, damaged, and not read. Only the first is "no LUT", and the last stops the approval with nothing changed.
2. **One damaged row stopped everything:** the page of the roll, the list of rolls, the making and the sending.
3. **An outage made the pauses longer.** After 12 hours without Immich four photos took 18 hours more. What is wrong with Immich as a whole is now no failure of a photo.
4. **The sending ran on** into the quiet hours, and in front of a roll that had just been approved. It now looks at both before each photo.
5. **Five breaks went unnoticed by the tests,** among them an approval that freezes its photos in a second transaction. Each has a test now.
6. **A second look found the same silence one step further:** a LUT without its record still counted as none. The check wrote the LUT first and its record after, so a kill between them left just that. It now writes both beside their places and gives the record its name first.
7. **The approval read too much.** An edit of a shot that nobody kept stopped the roll when the disk failed. Only the looks of the kept shots are read now.
8. **A photo that Immich chokes on was sent every 15 minutes for ever.** It now gets its own pauses once another photo has shown that Immich is well.

## 4. What nobody has checked

A real Immich, the real darktable in the queue, the guest's memory and time, and both units under systemd.
