# The overlay row on a phone

> Purpose: why "Next shot" moved under a thumb on a phone, what was picked, and what changed ([#94](https://github.com/johnmathews/image-roll/issues/94)).

## 1. The fault

The shot shows at once and its overlay's answer comes later. The "Overlay" row then appeared between the photo and next and previous and pushed them down, so a tap on "Next shot" could land on "Depth". The [test fixes](261223-tests-that-failed-at-random.md) of the same day found it and left it open, because the row's place is a design decision.

## 2. The pick

Mockup [261223-overlay-row-phone](../brand/design-system/mockups/261223-overlay-row-phone/README.md), option A: below 640px next and previous come straight after the photo, and the row and its legend come under them. Keeping room for the row from the start (B) still moved "Next shot" with a layer on. Putting it in the side panel (C) put it far from the photo.

## 3. The change

The block of next and previous moved above the row in `ShotView.vue`, so the order on screen, in the DOM and by Tab is one order. No CSS reorders anything. From 640px up that block is not shown, so the wide layout is as it was: screenshots at 1280px in both themes are the same byte for byte before and after.

| "Next shot" at 390 by 844px, from the top of the window | Before | After |
| --- | --- | --- |
| Row absent | 358px | 358px |
| Row present | 430px | 358px |
| Depth on | 587px | 358px |

## 4. Tests

1. `opening.spec.ts` holds the overlay's answer back and measures "Next shot" before the row, with it, with Depth on and on the next shot. It fails on the old order.
2. "Next shot reaches every shot" no longer waits for the row before each tap.
