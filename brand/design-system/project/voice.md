# Voice

image-roll writes in plain words: short, exact and calm. The screen says what a thing is, what just happened and what to do next, in the words the owner uses for his own files: roll, group, shot, keep. The darkroom is drawn on the screen. It is never written on it.

The owner chose this voice on 2026-12-12 from three options ("plain words (b)"). The screen says Group, shot, Edit and Retry preview. On 2026-12-13 he added two decisions: a message with several facts is a heading and a list, not prose, and a shot that is not marked keep is "discarded" while its roll is in review and "rejected" once the roll is approved (the mockup `261213-lists-not-prose`). On 2026-12-16 a kept shot gained stars, 1 to 5 (the mockup `261216-star-ratings`): the verb is Rate, the thing is stars.

## The choices

| Choice | image-roll |
| --- | --- |
| Who speaks | Nobody. The app is a tool. No "we", no "I". |
| The reader | "You" only where a sentence needs it. Instructions use the imperative: "Plug a card into the server." |
| Language | English only. |
| Numbers | Always figures: "Kept 3 shots.", "1 of 5", "Score 91". |
| Exclamation marks | None. |
| Times and dates | As the pipeline writes them: "14:02", "2026-12-11". A video's length is "0:42". A time left is words, never a clock: "about 22 minutes", "under a minute". |
| The product as a subject | "image-roll" for the app. "The server" for the machine it runs on. |

## Rules

- **One name for each thing.** A roll is a roll. A shot is a shot, whatever files it holds. A group is a group. The contact sheet is the review screen. Never a second word for the same thing.
- **Drawn and never named.** The film band, its sprocket holes, the number under each photo and the pencil marks are pictures. No label, toast or message names them. A message names a shot by its file name: "The preview for DSCF4138 didn't load."
- **A button is a verb and its object.** "Approve roll", "Keep shot", "Clear keep", "Clear stars", "Retry preview". A shortcut label is the verb alone, because the key acts on the focused shot: "Keep", "Clear", "Rate", "Edit".
- **The same verb all the way through.** The key says Keep, the button says "Keep shot", the state says Kept, the toast says "Kept DSCF4135." A toast about one shot names it; one about many at once counts them: "Kept 3 shots." Stars follow the same rule: the key says Rate, the shortcut sheet "Rate shot", the toast "Rated DSCF4128 3 stars." or, on a shot not kept before, "Kept DSCF4128 with 3 stars.", and 0 "Clear stars" with the toast "Cleared the stars on DSCF4128."
- **Stars are a degree of Kept, never a state.** A rating is 1 to 5 stars and only a kept shot has one: a star keeps the shot, and clearing the keep clears its stars ("Cleared the keep and the 3 stars on DSCF4128."). A keeper with no stars is simply kept. In words it is always a figure and "stars", "1 star" for one: "3 stars", never "3/5" or "three stars".
- **A state is one word.** Kept, Undecided. There are two, and every shot starts undecided. A shot the reviewer did not keep is "discarded" while its roll is in review ("31 discarded shots are deleted 14 days after the upload finishes.", "Show discarded") and "rejected" once the roll is approved: its state line then reads Rejected, and the header's third count "rejected". Neither word is a decision: no key, button or command marks a shot discarded or rejected. A shot is kept, or it is left undecided. The header's count in review stays "undecided". A roll's state is a short phrase after its count: "48 shots · in review".
- **A reason names what the analysis saw.** Two or three words, sentence case, no full stop: "Eyes closed", "Soft", "Flat depth". A reason never says what to do. The reviewer decides.
- **A suggestion is labelled as one.** The analysis suggests and never decides: "Pick" and "Suggested skip". A suggestion is a hint and never a state. The word Kept belongs to the reviewer's decision.
- **Two or more facts make a list.** A heading says what happened, then one fact per bullet, each a whole sentence with a full stop, then what to do as one line after the list. A command to run ends that line, in IBM Plex Mono. The server's own words keep their `caption` line, as the server wrote them. Foundations, Lists, gives the bullet and the indent. One fact, or one fact and what to do, stays a sentence with no bullet: "The preview for DSCF4138 didn't load." "The original is safe on the server."
- **An error says what failed, what is safe, and what to do.** "The preview for DSCF4138 didn't load. The original is safe on the server." Then one button, "Retry preview". When a fix needs the server, the message gives the command to run.
- **A consequence is stated before the button.** Approving a roll cannot be undone, and no dialog asks first. The line by the button says what the press does, and says outright what is deleted: "Approving this roll", then "17 kept shots go to Immich and the library." and "31 discarded shots are deleted 14 days after the upload finishes." as a list.
- **Undo in place of a question.** A decision happens at once and a toast offers Undo. The app never asks "Are you sure?" about something Undo reverses.
- **A toast is one sentence, a fact in the past tense.** "Kept 3 shots." It never becomes a list. The caption under each photo holds the same fact, so nothing is lost when the toast goes.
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
| Rating: 3/5 saved | Rated DSCF4128 3 stars. |
| Remove rating, Unrate | Clear stars |
| ★★★ (with no words, for a screen reader) | 3 stars |
| Success! Your roll was approved successfully. | Approved. · 17 shots are queued for upload to Immich. · 31 shots are rejected. · Rejected shots are deleted 14 days after the upload finishes. · Decisions on this roll can no longer change. (A heading and four bullets.) |
| Approved. 17 shots are queued for upload to Immich. 31 shots not kept are set aside when the upload finishes, and deleted 14 days later. | The same facts as a heading and a list, one fact per bullet. Prose is not the form for several facts. |
| 31 undecided shots stay in the inbox. | 31 discarded shots are deleted 14 days after the upload finishes. |
| Not kept (in review) | Discarded: "Show discarded", "31 discarded shots". |
| Not kept (past review) | Rejected: the state line, the third count, "31 shots are rejected." |
| Reject shot, a Rejected state in review | No action marks a shot: a shot is kept, or it is left undecided. |
| Save failed. Try again. | The keep for DSCF4129 wasn't saved. DSCF4129 is still undecided. (With "Retry keep", "Show shot" and "Dismiss message".) |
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

## Words the app uses

| Word | Means |
| --- | --- |
| Roll | One import from a card, named by date and source: `2026-12-11_x100vi_01`. |
| Contact sheet | The screen that shows a roll's shots for review. |
| Group | Shots the analysis put together: a burst, or similar shots. "Group 7". |
| Shot | One capture, whatever files it holds. A video is a shot too, and is called a video where the difference matters. |
| Keep | The reviewer's one decision. Kept and Undecided are the two states. Every shot starts undecided. "Clear keep" puts a kept shot back. |
| Stars, rate | How good a kept shot is, 1 to 5, set with the keys 1 to 5 or a rating control. "Rate" is the key's verb, "Rated" its toast, "Clear stars" takes them away and keeps the shot. A rating goes to Immich with the shot. |
| Discarded | A shot the reviewer did not mark keep, while its roll is in review. It is deleted after the approval unless it is kept first. |
| Rejected | The same shot once its roll is approved: the approval did not keep it. A word for what happened, never a decision or an action. |
| Pick, Suggested skip | The analysis's two suggestions. A suggestion is a hint and never a state. |
| Score, reasons | What the analysis measured, as a number from 0 to 100, and what it saw. |
| Approve | Send every kept shot to the outbox for upload. Every discarded shot is then rejected, set aside and deleted. Decisions are final after it. |
| Set aside | What happens to the files of a rejected shot once the roll's upload has finished: they move to `_rejected/<roll>/` on the server and are deleted a set number of days later. The app never says a file "stays" anywhere. |
| Closed | A roll whose kept files are in the library and whose other files are set aside. |
| Outbox | Where approved shots wait for upload. |
| Define preset | Set how a preset looks, for all of its photos, with sliders, a curve and a black and a white point. |
| Sliders | Shadows, Midtone contrast and Highlights: a quick change to a part of the tones. |
| Curve | What each tone becomes, drawn as a line. It acts after the sliders. |
| Black point, White point | How near each photo's own darkest tones come to black, and its lightest to white: "Off", or 1 to 100, where they reach it. "Each photo’s darkest tones move towards black, and reach it at 100." Never a percentage or a share of the way. It acts before the sliders. |
| Point | One tone that the reader fixes on the curve: "Point 1 of 2, in 72, out 74". "In" is the tone before, "Out" the tone after, from 0 for black to 255 for white. |
| Darkest tone, Lightest tone | The tone that black and white become: the curve's two ends. Never "black point" or "white point": those move each photo's own tones to the ends of the curve. |
| Clipped, Clipping | A pixel that has lost detail. To white: any of its red, green and blue is at the lightest tone the look can give. To black: all three are at the darkest. "Show clipping" shows those pixels in a grey picture. |
| Changes | The sliders, the curve and the points together, while they are not saved: "Save changes". |
| Adjusted | A preset with a saved slider, curve or black or white point. It follows the count: "13 of 15 · adjusted". It says nothing about a verdict. |
| Log in, log out | Start and end a session with the one user name and password set on the server. "Login" is the noun: "The login didn't work." |

## Banned words

`checks.json` holds the same list, and the gate fails a preview or an asset that contains one. The gate matches letters anywhere in the file, so class names and comments avoid these words too.

| Word | Why |
| --- | --- |
| strip, frame | The owner's decision: the film band and the numbers are drawn and never named. "Frame" would also be a second word for a shot. |
| develop | Kept free for RAW development, which the pipeline does later. A preview loads. |
| darkroom | The E key says Edit. |
| are you sure | Undo replaces the question. |
| successfully, oops, sorry, please | Padding. State the fact and the next step. |
| seamless, effortless, powerful, amazing, awesome | Hype. The app says what happened, with figures. |
