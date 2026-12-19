# Phase 2 closeout: John's test, his follow-ups and the second deploy

> Purpose: how Phase 2 (#81) closed: what John's real-roll test found, the four follow-ups it led to, their deploy on 2026-12-19, and what carries into Phase 3.

## 1. John's test, 2026-12-18

1. John put the test card back in the guest's reader at 21:04 CET with a few new shots. The ingest copied 20 files, 10 shots of RAW and JPG, into roll `2026-12-18_x100vi_01`, skipped the 1,844 files it already knew, and analysed the roll in the same unit. Nothing was written to the card.
2. Every shot of that roll fell into a group of its own, and only "Cluttered" fired, on one shot. So the roll tested the sliders, the overlay and the scores, but not the order within a group.
3. John approved Phase 2 on that roll (D31), and counted the same card as his test of Phase 1 (D32). #76 closed, with motion blur against missed focus left on #15.

## 2. What the test found, and what John decided

1. The detector names everyday things wrongly (a towel as "Chair") and misses things outside COCO's 80 classes (a kettle). Its tags now name only the role: "Subject", "Supports" or "Competes" (D33 a). Every box keeps its own tag (D37, 2b).
2. The dotted depth lines were hard to read. Depth is now drawn as shaded bands in three hues, cyan, violet and magenta at 40% (D36, B). The pale-to-deep ramp of mockup `261218-overlay-depth-fill` is the alternative, easier to tell apart with red-green colour blindness.
3. The choice of colours belongs to the reviewer's account (D38), so it follows them to every browser. It lives in a new catalogue table, migration 0008 ([ADR-0030](../docs/adr/0030-reviewer-preferences-live-in-the-catalogue.md)). Settings shows it under "Your account" as a row like the theme's (D39, 3a).
4. S shows the subject mask in place of M. A layer key pressed while a shot's overlay was still loading was dropped. It is now kept ([journal](261218-overlay-keys.md)).
5. The subject mask's choice of subject is "ok but not great". That is mostly the model's choice, and a better model is left for a later phase (D35 b, [#86](https://github.com/johnmathews/image-roll/issues/86)).

## 3. The second deploy, 2026-12-19 09:01 CET

1. #87 (the keys) and #88 (tags, shaded depth, the preference) went onto the guest by runbook §3.1 and items 11 and 12:
   - the units were stopped, with no ingest running;
   - the catalogue was backed up to a dated file, and `integrity_check` answered `ok` at schema 7;
   - release 28bc55b was installed;
   - `image-roll init` upgraded the catalogue from schema 7 to 8, and `integrity_check` answered `ok`;
   - `image-roll models check` exited 0, and the units were started again.
2. `GET /api/health` answered `ok` with no model missing, and `systemctl list-timers 'image-roll-*'` listed both timers.
3. The new roll's overlays carried the shaded bands with no new analysis, since the server traces them from the stored band maps. Each took 13 to 27 ms to build and weighed 5 to 7 KB.

## 4. What carries into Phase 3

1. The README's phase gate asks for a tech-debt pass after each phase. Neither Phase 1 nor Phase 2 had one. John chose to run it as the first step of Phase 3 (D40 b).
2. Open issues from this phase:
   - [#86](https://github.com/johnmathews/image-roll/issues/86): a better subject model and detector;
   - [#46](https://github.com/johnmathews/image-roll/issues/46): two tests with wall-clock bounds;
   - [#71](https://github.com/johnmathews/image-roll/issues/71): e2e specs that fail on timing.
3. "Subject in a softer layer" and "Cluttered" still use the starting values D29 (a) and D30 (a). John deferred both.
