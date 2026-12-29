# Voice

image-roll writes in plain words: short, exact and calm. The screen says what a thing is, what just happened and what to do next, in the words the owner uses for his own files: roll, group, shot, keep. The darkroom is drawn on the screen. It is never written on it.

The owner chose this voice on 2026-12-12 from three options ("plain words (b)"). The screen says Group, shot, Edit and Retry preview. On 2026-12-13 they added two decisions: a message with several facts is a heading and a list, not prose, and a shot that is not marked keep is "discarded" while its roll is in review and "rejected" once the roll is approved (the mockup `261213-lists-not-prose`). On 2026-12-16 a kept shot gained stars, 1 to 5 (the mockup `261216-star-ratings`): the verb is Rate, the thing is stars. On 2026-12-26 the Edit view got its words (the mockups `261216-edit-view`, `261225-tone-curve` and `261226-edit-raw-and-presets`). On 2026-12-28 two keys joined, Turn and Auto exposure, and the words for a quick version (the mockup `261228-turn-and-auto`), and Undo got Redo beside it (the mockup `261228-undo-and-redo`). On 2026-12-29 a shot under review got three states, Kept, Rejected and Not viewed, the analysis's tip became "Suggested", and the panel of weights "Suggestions" (the mockup `261229-rows-and-picks`).

## The choices

| Choice | image-roll |
| --- | --- |
| Who speaks | Nobody. The app is a tool. No "we", no "I". |
| The reader | "You" only where a sentence needs it. Instructions use the imperative: "Plug a card into the server." |
| Language | English only. |
| Numbers | Always figures: "Kept 3 shots.", "1 of 5", "Score 91". |
| Exclamation marks | None. |
| Times and dates | A time is "14:02". A day is "24 Dec", in the reader's own zone, and "24 Dec 2025" when it is not in this year. A reason that the server keeps always has the year, also when a command prints it. A roll's name, a search and the commands on the server keep the pipeline's "2026-12-11". A video's length is "0:42". A time left is words, never a clock: "about 22 minutes", "under a minute". |
| The product as a subject | "image-roll" for the app. "The server" for the machine it runs on. |

## Rules

- **One name for each thing.** A roll is a roll. A shot is a shot, whatever files it holds. A group is a group. The contact sheet is the review screen. Never a second word for the same thing.
- **Drawn and never named.** The film band, its sprocket holes, the number under each photo and the pencil marks are pictures. No label, toast or message names them. A message names a shot by its file name: "The preview for DSCF4138 didn't load."
- **A button is a verb and its object.** "Approve roll", "Keep shot", "Clear keep", "Clear stars", "Retry preview". A shortcut label is the verb alone, because the key acts on the focused shot: "Keep", "Reject", "Rate", "Edit", "Turn". "Auto exposure" is the one name without a verb, the same on the key, the button and the command. Beside the slider that is named Exposure it is "Auto". "Undo" and "Redo" stand alone everywhere, on the button, the key and the command: the toast says what they did. A control that sets how the sheet shows names what it sets: "Kept only", "One group per row", "Photo size", "Suggestions". Its label is the same on and off. In the palette it is a verb again: "Show kept only".
- **The same verb all the way through.** The key says Keep, the button says "Keep shot", the state says Kept, the toast says "Kept DSCF4135." A toast about one shot names it; one about many at once counts them: "Kept 3 shots." Stars follow the same rule: the key says Rate, the shortcut sheet "Rate shot", the toast "Rated DSCF4128 3 stars." or, on a shot not kept before, "Kept DSCF4128 with 3 stars.", and 0 "Clear stars" with the toast "Cleared the stars on DSCF4128." The key says Turn, the button "Turn photo", the list of edits "Turned", the toast "Turned DSCF4133 a quarter clockwise."
- **Stars are a degree of Kept, never a state.** A rating is 1 to 5 stars and only a kept shot has one: a star keeps the shot, and clearing the keep clears its stars ("Cleared the keep and the 3 stars on DSCF4128."). A keeper with no stars is simply kept. In words it is always a figure and "stars", "1 star" for one: "3 stars", never "3/5" or "three stars".
- **A state is one word or two.** Kept, Rejected, Not viewed. Every shot starts Not viewed. A shot the reviewer moved on from without keeping it, or pressed X on, is Rejected. The word says that it was seen and not kept, and a keep takes it back at any time before the approval. Once the roll is approved there are two states: Kept, and Rejected for every other shot. The approve line speaks of both that are not kept as "other photos", and the button that shows them says "Show discarded". A toast about a shot that is Not viewed again says "has no mark again", because the shot has just been looked at. A roll's state is a short phrase after its count: "48 shots · in review".
- **A reason names what the analysis saw.** Two or three words, sentence case, no full stop: "Eyes closed", "Soft", "Flat depth". A reason never says what to do. The reviewer decides.
- **A suggestion is labelled as one.** The analysis suggests and never decides: "Suggested" and "Suggested skip". A photo alone in its group is never "Suggested": there is nothing to choose from. A suggestion is a hint and never a state. The words Kept and Rejected belong to the reviewer. The app never says that it picks: "Suggestions change in 3 of 14 groups", never "picks".
- **Two or more facts make a list.** A heading says what happened, then one fact per bullet, each a whole sentence with a full stop, then what to do as one line after the list. A command to run ends that line, in IBM Plex Mono. The server's own words keep their `caption` line, as the server wrote them. Foundations, Lists, gives the bullet and the indent. One fact, or one fact and what to do, stays a sentence with no bullet: "The preview for DSCF4138 didn't load." "The original is safe on the server."
- **An error says what failed, what is safe, and what to do.** "The preview for DSCF4138 didn't load. The original is safe on the server." Then one button, "Retry preview". When a fix needs the server, the message gives the command to run.
- **A consequence is stated before the button.** Approving a roll cannot be undone, and no dialog asks first. The line by the button says what the press does, and says outright what is deleted: "Approving this roll", then "17 kept photos go to Immich and the library.", "31 other photos are deleted 14 days after the upload finishes." and "9 of those you haven’t viewed." as a list. The last one is a fact, not a warning, and it is absent when there are none.
- **What is not saved is counted.** "3 changes not saved", "1 change not saved", "No changes". Leaving never asks: the toast says "Discarded 3 changes on DSCF4133." and offers Undo.
- **A thing that waits says what still works.** "Presets and tones wait. Crop works now." A part that is off for good says why, and never that something failed: "Presets need a RAW file".
- **A hint names what a move does,** and which way: "Right makes the dark parts lighter." It never says what a photo should look like.
- **Undo in place of a question.** A decision happens at once and a toast offers Undo. After an undo the toast offers Redo. The app never asks "Are you sure?" about something Undo reverses.
- **A toast is one sentence, a fact in the past tense.** "Kept 3 shots." It never becomes a list. After an undo or a redo one word stands before the fact: "Undone. DSCF4135 has no mark again.", "Undone. DSCF4136 is rejected again.", "Redone. DSCF4135 is kept again."
- **A press that changed nothing is not called undone.** "Back to DSCF4136. It was rejected already.", or "It has no mark again." when that press drew its cross, and after a redo "Moved on from DSCF4136." The caption under each photo holds the same fact, so nothing is lost when the toast goes.
- **Progress says what is happening, with figures.** "Analysing 64 of 112 shots", "Approving…", "Copying the card · 81 of 1,844 files · 4.8 of 109 GB". The words keep full colour.
- **The time left is said as people say it.** "The card can be removed in about 22 minutes", down to "about 1 minute" and "under a minute". Until there is a speed it says "Measuring the speed". It is never a clock and never a promise to the second.
- **Sentence case, full stops on sentences, none on labels.** Contractions are welcome: "didn't", "wasn't".

## Instead of, write

The left column holds the darkroom wording from the brand mockup and the wording a template would ship. The right column is what image-roll says.

| Instead of | Write |
| --- | --- |
| Strip 07 · Burst · 5 frames · 14:02 | Group 7 · Burst · 5 shots · 14:02 |
| 2 videos · passed through, not scored | 2 videos · not scored |
| Darkroom (for the ⇧E key) | Edit |
| Kept 3 shots: frames 24, 25 and 30. | Kept 3 shots. |
| No roll loaded. Plug a card into the server. The roll appears here once every file is copied and checked. | No rolls yet. Plug a card into the server and the roll appears here once the copy is verified. |
| The preview for frame 33 didn't develop. | The preview for DSCF4138 didn't load. |
| Develop preview again | Retry preview |
| Are you sure you want to clear the keep? | Cleared the keep on DSCF4135. (With an Undo button.) |
| Undo last decision, Undo last change, Revert | Undo |
| Redo last action, Repeat, Reapply | Redo |
| Action reverted | Undone. DSCF4135 has no mark again. (With a Redo button.) |
| Nothing more to undo, No history | Nothing to undo. (In crop mode: "Nothing to undo in this crop.") |
| Rating: 3/5 saved | Rated DSCF4128 3 stars. |
| Remove rating, Unrate | Clear stars |
| ★★★ (with no words, for a screen reader) | 3 stars |
| Success! Your roll was approved successfully. | Approved. · 17 shots are queued for upload to Immich. · 31 shots are rejected. · Rejected shots are deleted 14 days after the upload finishes. · Decisions on this roll can no longer change. (A heading and four bullets.) |
| Approved. 17 shots are queued for upload to Immich. 31 shots not kept are set aside when the upload finishes, and deleted 14 days later. | The same facts as a heading and a list, one fact per bullet. Prose is not the form for several facts. |
| 31 undecided shots stay in the inbox. | 31 other photos are deleted 14 days after the upload finishes. |
| Warning: you skipped 9 photos! | 9 of those you haven’t viewed. |
| Undecided, Unseen, New | Not viewed |
| Not kept | Rejected, when it was viewed or its roll is approved. "Not viewed" when it was not. |
| Pick, Best shot, Top pick | Suggested |
| ⏎, ⇧E, Ctrl ⇧Z (not on a Mac) | Enter, Shift E, Ctrl Shift Z |
| Scoring weights (the panel's title), Weights (its button) | Suggestions |
| Filter: keepers | Kept only · Showing the 7 photos you kept. |
| No results | You haven’t kept a photo yet. |
| Zoom, Thumbnail size | Photo size |
| Save failed. Try again. | The keep for DSCF4129 wasn't saved. DSCF4129 isn't kept. (With "Retry keep", "Show shot" and "Dismiss message".) |
| Submit | Approve roll |
| Processing… | Analysing 64 of 112 shots |
| Ingesting… 42% (ETA 00:21:43) | Copying the card. The card can be removed in about 22 minutes |
| Safe to eject | The card can be removed. Don't format it until the roll is in Immich. |
| Upload error (code 1) | The upload to Immich failed. / The 17 shots are safe in the outbox. / On the server, run `image-roll upload 2026-12-11_x100vi_01 --retry` (one fact, so a line and no bullet) |
| Checksum mismatch | The roll wasn't approved. DSCF4127.RAF in the inbox no longer matches its checksum, so nothing was copied. |
| No results found | No command or roll matches "aprove". |
| Invalid credentials | The login didn't work. The user name or the password is wrong. Check both, then log in again. |
| Sign in, Sign out, Submit | Log in, Log out |
| Out of focus, eyes shut, bad composition | Blurry · Eyes closed · Subject cut off |
| AI recommends deleting this photo | Suggested skip |
| Edit is coming. Nothing changed. | Nothing: Edit works. On a video, "Videos aren't edited." |
| Done, OK, Apply all | Save edits |
| Discard unsaved changes? | Discarded 3 changes on DSCF4133. (With an Undo button.) |
| Unsaved changes | 3 changes not saved |
| Developing RAW… | Preparing the RAW file · It takes about a minute, once for each photo. · Presets and tones wait. Crop works now. (A heading and two bullets.) |
| Queued. Position 1 | The RAW file waits for an analysis · The server is analysing another roll: 64 of 112 shots. · The RAW file comes next, by itself. · Presets and tones wait. Crop works now. |
| RAW conversion failed (exit code 1) | The RAW file couldn't be prepared. · The original is safe on the server. · Crop still works. (With "Retry RAW file", and the server's reason in a caption.) |
| Unsupported file, Presets unavailable | Presets need a RAW file · IMG_0127 has only a HEIC file. · Tones and crop work on it. |
| Camera not supported | No preset fits this camera · The presets are made for another camera. · DSC_0412 is from a NIKON D3500. · Tones and crop work on it. (Before its RAW file is ready: "Crop works now. Tones need the RAW file first.") |
| Switched source from JPEG to RAW | DSCF4116 now uses its RAW file, without the camera's look. (With an Undo button.) |
| Before, Before and after | Showing the original, the camera's JPG ("the camera's HEIC" for a HEIC, and "Showing the original" for a shot with one file) |
| Edits unavailable, Pending edits | The saved edit is kept. It shows once the RAW file is ready. (One more bullet in the wait. After a failure: "The saved edit is kept. It can't be shown now.") |
| Alignment failed, Low confidence | Check the crop · The JPG and the RAW file of DSCF4116 couldn't be lined up. · The RAW file may show a little more or less of the scene. · Presets and tones work. |
| No preset available | Check the presets · The server has damaged LUTs for this camera. · A preset with a damaged LUT isn't in the list. · Tones and crop work. |
| Warning: 1 edit will be lost | DSCF4127 goes without its edits: its preset, Warm evening, is gone. / To give DSCF4127 another preset, cancel and open Edit. |
| Rendering 3/4 (75%) | 3 of 4 finished photos are in Immich. The last one is being made. |
| Render error. Retry? | 1 finished photo couldn't be made. · Its originals are in Immich and in the library. · Its edits are kept. · 3 other finished photos are in Immich. (With "Try again".) |
| Preprocessing 12/17, Queue stalled | 12 of 17 ready to edit, no room on the server for more |
| Couldn't save. Try again. | The edits on DSCF4133 weren't saved. · The server didn't answer. · They are still here, as you set them. / Check that image-roll is running on the server, then save again. |
| Rotate, Rotate 90° CW, Rotate right | Turn photo · Turned DSCF4133 a quarter clockwise. |
| Auto-enhance, Auto adjust, Fix, Magic | Auto exposure · Set the exposure of DSCF4129 to +1.3 EV. |
| Already optimal, No changes made | The exposure of DSCF4135 needed no change. (No Undo button: nothing changed.) |
| Draft, Proxy, Low quality, Rendering… | Edited, quick version (on a tile: Quick version) |
| Tilt, Keystone, Transform | Straighten, Vertical, Horizontal |
| Aspect ratio: As shot | Original |
| Exposure 0.7, +0,7 stops | +0.7 EV |

## Words the app uses

| Word | Means |
| --- | --- |
| Roll | One import from a card, named by date and source: `2026-12-11_x100vi_01`. |
| Contact sheet | The screen that shows a roll's shots for review. |
| Group | Shots the analysis put together: a burst, or similar shots. "Group 7". |
| Shot | One capture, whatever files it holds. A video is a shot too, and is called a video where the difference matters. |
| Keep | The reviewer's one decision that the approval reads. A kept shot is Kept. "Clear keep" takes it back, and the shot is Rejected. |
| Rejected, reject | A shot that was viewed and not kept, and after the approval every shot that was not kept. "Reject" is the verb of X. A shot becomes Rejected by moving on from it too. |
| Not viewed | A shot under review that nobody has moved on from or decided on. |
| Stars, rate | How good a kept shot is, 1 to 5, set with the keys 1 to 5 or a rating control. "Rate" is the key's verb, "Rated" its toast, "Clear stars" takes them away and keeps the shot. A rating goes to Immich with the shot. |
| Discarded | The rejected and the not viewed shots together, while the roll is in review: "Show discarded". Never a state on a shot. |
| Photo | A shot, where the screen speaks of what the reader sees or loses: "Showing the 7 photos you kept.", "31 other photos are deleted". A count, a group and a command say shot. |
| Kept only | The sheet with the kept photos alone. |
| One group per row | The layout where each group has a row of its own. Off, groups share a row, each in its own box. |
| Photo size | How large the photos on the sheet are, in six steps. The text keeps its size. |
| Suggestions | The panel of sliders that set which photo the app suggests in each group. Each slider is a weight: "Save weights". |
| Suggested, Suggested skip | The analysis's two suggestions. A suggestion is a hint and never a state. |
| Score, reasons | What the analysis measured, as a number from 0 to 100, and what it saw. |
| Approve | Send every kept shot to the outbox for upload. Every other shot is then rejected, set aside and deleted. Decisions are final after it. |
| Set aside | What happens to the files of a rejected shot once the roll's upload has finished: they move to `_rejected/<roll>/` on the server and are deleted a set number of days later. The app never says a file "stays" anywhere. |
| Closed | A roll whose kept files are in the library and whose other files are set aside. |
| Outbox | Where approved shots wait for upload. |
| Finished photo | The photo with its edits, made from a kept shot after the approval. It lies on top of its originals in Immich. |
| Ready to edit | A kept photo whose RAW file is prepared, so that Edit opens it at once. Any other opens too, and takes about a minute. |
| Define preset | Set how a preset looks, for all of its photos, with sliders, a curve and a black and a white point. |
| Sliders | Shadows, Midtone contrast and Highlights: a quick change to a part of the tones. |
| Curve | What each tone becomes, drawn as a line. It acts after the sliders. |
| Black point, White point | How near each photo's own darkest tones come to black, and its lightest to white: "Off", or 1 to 100, where they reach it. "Each photo’s darkest tones move towards black, and reach it at 100." Never a percentage or a share of the way. It acts before the sliders. |
| Point | One tone that the reader fixes on the curve: "Point 1 of 2, in 72, out 74". "In" is the tone before, "Out" the tone after, from 0 for black to 255 for white. For one photo with a preset, "In" is the tone before the preset's curve. |
| Darkest tone, Lightest tone | The tone that black and white become: the curve's two ends. Never "black point" or "white point": those move each photo's own tones to the ends of the curve. |
| Clipped, Clipping | A pixel that has lost detail. To white: any of its red, green and blue is at the lightest tone the look can give. To black: all three are at the darkest. "Show clipping" shows those pixels in a grey picture. |
| Changes | What is set and not saved. For a preset, the sliders, the curve and the points: "Save changes". For one photo, counted: "3 changes not saved", and saved with "Save edits". |
| Adjusted | A preset with a saved slider, curve or black or white point. It follows the count: "13 of 15 · adjusted". It says nothing about a verdict. |
| Edit, edits | "Edit shot" opens the Edit view. "Edits" is all that is set for one photo: its preset, its tones and its crop. The file of the photo never changes. |
| Edited | The tag on a photo that is drawn with its edits. |
| Quick version | The edits drawn on the camera's JPG, while the RAW file is prepared: "Edited, quick version" in the shot view and in full screen, "Quick version" on a tile. The colours can still change. |
| Exact picture | The edits drawn from the RAW file. It takes the quick version's place by itself, and the word is then "Edited". |
| Edit not shown | The photo has edits, and this is the plain one: its preset is gone, a file is damaged, or it has a preset and its RAW file is not ready. The opened shot says which. |
| Original | The photo with no edit: "Show original", "Showing the original, the camera's JPG". As a ratio: the shape of the camera's own picture. |
| RAW file, JPG | The two files of one shot. A HEIC is named as one, never as a JPG. A crop alone keeps the JPG. A preset or a tone uses the RAW file, and "File" in the panel names the one on show. |
| Prepare | What the server does with a RAW file before presets and tones work on it, once for each photo. "Preparing the RAW file", "Retry RAW file". |
| The camera's look | The colours and tones that the camera gave its JPG. A RAW file has none of it. |
| Preset | A look with a name, for any photo of the camera that it was made for. "No preset" is the first choice, and "None" the value in the panel. |
| Light | The tab with Exposure, Contrast, Shadows and Highlights for one photo. |
| Tones | Exposure, Contrast, Shadows, Highlights, the curve and the two points together: "Presets and tones wait." |
| Exposure | How light the whole photo is, in EV with a sign and one place: "+0.7 EV", "0.0 EV", "−1.3 EV". |
| Auto exposure | A press that sets Exposure, up or down, and nothing else: "Auto exposure", and "Auto" beside the slider. A photo that is fine is left alone. |
| Turn | A quarter clockwise, for a photo that lies on its side: "Turn photo". The list of edits says "Turned" with "90°", "180°" or "270°". The file of the photo never changes. Never "rotate". |
| Crop | The part of the photo that stays. "Crop photo" opens it, "Apply crop" ends it, "Reset crop" takes it off. Its value is the ratio and the size in pixels, "4:3 · 4328 × 3246", or "Not cropped". |
| Ratio | The shape of a crop: Free, Original, 3:2, 4:3, 1:1, 16:9. "Swap to portrait" and "Swap to landscape" turn it, and never the photo. |
| Straighten, Vertical, Horizontal | Level the photo by up to 15°, and correct walls that lean and lines that run away. "+2.6°" for the first, a whole number for the other two. |
| Reset | Take off what is set: "Reset edits", "Reset crop", "Reset curve". The file of the photo is not touched. |
| Undo, Undone | Take back the last action, whatever it was, one at a time: a decision, a turn, a saved edit, or one change in Edit. |
| Redo, Redone | Put back what Undo took back. A new action ends it. |
| Log in, log out | Start and end a session with the one user name and password set on the server. "Login" is the noun: "The login didn't work." |

## Banned words

`checks.json` holds the same list, and the gate fails a preview or an asset that contains one. The gate matches letters anywhere in the file, so class names and comments avoid these words too.

| Word | Why |
| --- | --- |
| strip, frame | The owner's decision: the film band and the numbers are drawn and never named. "Frame" would also be a second word for a shot. |
| develop | A preview loads, and a RAW file is prepared. |
| darkroom | The ⇧E key says Edit. |
| are you sure | Undo replaces the question. |
| successfully, oops, sorry, please | Padding. State the fact and the next step. |
| seamless, effortless, powerful, amazing, awesome | Hype. The app says what happened, with figures. |
