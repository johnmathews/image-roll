# Preset verdict: which photos fail

**Question:** a preset now has about 15 photos, and up to 1 in 5 of them may fail. How does the built Presets page (option C of [261223-preset-comparison](../261223-preset-comparison/README.md)) say the verdict, and how does it show which photos fail? These stay as they are: the shell, the head, the photo with its keys and buttons, "Score", "Where it differs", every colour role, and the order of the page on a phone.

**Status:** John picked B on 2026-12-25. Built as the PhotoRow and the PresetsScreen. The recommendation had been A.

**Link:** https://claude.ai/artifact/Kc9rMwr5JX9wCUFeRTHjMW (private, created 2026-12-25; slug `96acfb84-2d9a-4e5d-847e-ded3f0bc54ed`).

## Why

John decided the rule on 2026-12-25:

- A preset passes when at most 1 in 5 of its photos fail and none fails badly. Before, one failing photo failed the preset.
- A photo that can't be compared counts as failing.
- The page shows which photos failed, for a preset that passes too.

The built page puts a word on every photo. With 15 photos that is "Passes" 13 times, and 8 rows on a phone. Its title has one verdict, the photo's, so "Warm evening DSCF4142 Fails" would read as a preset that fails.

## The limits

Proposed with this mockup, and settled by John on 2026-12-25 as they are here. The page takes them from the check and has none of its own.

| A photo | Typical | Worst spots |
| --- | --- | --- |
| Passes | 3 or less | 8 or less |
| Fails | over 3 | over 8 |
| Fails badly, at twice the limit | over 6 | over 16 |

## What every option shares

- **The number counts the word before it:** "Passes 13 of 15", "Fails 5 of 15". A preset that fails on bad photos alone reads "Fails 1 badly". "Fails 10 of 15" for 10 that pass would read as 10 that fail.
- **Two verdicts in the title:** the preset's with its count, then the photo's. On a phone they are always two lines, so "Next photo" stays where it is.
- **The reasons are a list** beside the photo: "Why Warm evening passes", then "2 photos fail. Up to 3 of 15 may." and "None fails badly."
- **Four words for a photo:** Passes, Fails, Fails badly, Not compared. "Not compared" takes the place of "Not judged", because the photo now counts.
- **The rule is on the page at every width,** as two lists: "When a preset passes" and "When a photo passes". Today the pass mark shows below 1000px only. "What the scores mean" keeps the scale and loses the pass mark.
- **While a check runs** a preset reads "Rendering 9 of 15" and its reasons say "so far". It gets its verdict early only when no later photo can change it: one that fails badly, or more than 1 in 5 that fail.

## Options

- **A. Groups, what fails first.** (Recommended.) Each result is said once, with its count, in front of its photos: "Fails 2", then "Passes 13". "Next photo" goes through what fails first. Cost: the photos are not in the order of their file names, and a photo's scores show only when it is open.
- **B. A row of small pictures.** One row in the order of the file names, with the result under each. It scrolls sideways. Best at knowing a photo by its picture. Cost: what fails can be out of sight, since a phone shows 4 of 15, and the server has to make small pictures.
- **C. A list with the scores.** Every photo with its two scores, the furthest off first, beside the photo. On a phone the photos that pass are closed until asked for. Best at seeing by how much each photo fails. Cost: on a desktop the open photo's own scores and "Where it differs" move down, below the first screen.

**Why A:** the question the page answers first is which photos fail, and A answers it at the top of the list, in words, on a desktop and on a phone. It keeps the scores beside the photo, and it changes the least of what is built.

| Measured on the mockup | Today | A | B | C |
| --- | --- | --- | --- | --- |
| The photos' list on a phone, 390px | 368px | 332 to 404px | 112px | 130 to 394px, all 15 open 746px |
| "Next photo" moves, over 15 photos of 6 presets | not measured | 0 | 0 | 0 |
| The list above the photo on a desktop, 1280px | 60 to 92px | 60px | 112px | none |

While a check runs, "Next photo" sits 8px lower for every photo, because the page's own line "A preset check is running." comes under the head. It does so today.

## What the design system lacks

1. **VerdictTag has no "Fails badly" and no "Not compared".** Drawn as the Fails tag with its own word, and as plain words. Its README says that one failing photo fails its preset, and that a preset with a photo not judged has no verdict. PresetsScreen says the second too. Both change with the pick.
2. **A verdict with a count.** Drawn as the VerdictTag with a `caption` after it.
3. **A heading inside a row of buttons** (A). Drawn in `caption-strong` for what fails, `caption` for the rest.
4. **A row of small pictures** (B). Its one new size is `--candidate-frame`, 84px.
5. **A list with figures** (C). The system has no table.
6. **ScoreMeter ends at 10.** "Badly" for Worst spots starts over 16, so the track can't show it. Drawn in words: "more than twice the limit of 8". Its README names the limits 2 and 5.
7. **The words of the scale and the new limits meet oddly.** A photo with Worst spots at 7 passes and reads "Another colour · limit 8". The scale is not changed here.

## Asked with the pick, and answered

1. The limits: as proposed.
2. A photo with no export counts as failing, as one that can't be compared does.
3. "Not compared" takes the place of "Not judged" for a photo.

## The pictures

No photograph is loaded. The 15 scenes are the drawn stand-ins of `../shared/photos.js` and of `../261223-preset-comparison/pictures.js`. Each score is CIEDE2000 measured between the two drawn versions of a scene, and the differences were set so that each state shows. The presets' names are made up.

## Decision

**B, a row of small pictures,** picked by John on 2026-12-25. [Brand design](../../../../docs/brand-design.md) §10, calls 102 to 105.

The mockup page says "in the order the photos were taken". The order is the file names', which is the same until a camera's counter starts over or it names its files another way.

What the built page has that the mockup did not draw:

- "Export missing" on a photo, with the reason "1 photo has no export, and counts as failing."
- The check's remarks on a preset's chart, as items of the reasons.
- A preset with no verdict to come: "Warm evening has no verdict", with the server's reason.
- More than three bad photos: three are named, then "2 more photos fail badly."
- An upright photo is shown whole in the same 84 by 56px, and a long file name ends in "…".
- A photo that Tab reaches at the edge of the row is moved into view whole.

## Rounds

- **1, 2026-12-25:** A, B and C, live at 1280px and 390px in both themes, each in five states: passes with 2 failing photos, fails with 5, fails on 1 bad photo, 1 photo that can't be compared, and a check still running.

## How this mockup is built

`index.html` is the page, `try.html` one option at the window's size. `proto.js` and `proto.css` draw the screens. `scores.js` holds the scores, made by `PV.measureAll()` in `proto.js`. `photos.js` and `pictures.js` are links.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261225-preset-verdict
```
