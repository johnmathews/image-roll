# Phase 2 deploy: composition scoring on the guest

> Purpose: how Phase 2 (#81) reached the homelab guest on 2026-12-18, what a whole analysis now costs, and what the new signals said on 150 shots of a real roll.

## 1. The deploy, 2026-12-18 15:24 CET

1. Batches A (#82), B (#83) and C (#84) went onto the guest by runbook §3.1 and item 11:
   - the units were stopped;
   - the catalogue was backed up, and `integrity_check` answered `ok` at schema 7;
   - the release was pulled, built and installed;
   - the units were started again.
2. `image-roll models fetch` as the service user fetched D-FINE-S, MiDaS small and NIMA in 34 s, and `image-roll models check` exited 0.
3. `GET /api/health` answered `ok` with no model missing. `systemctl list-timers 'image-roll-*'` listed both timers. `sudo image-roll-analyse --pending` exited 0 with no roll waiting. The new `GET /api/shots/{id}/overlay` answered 401 without a login, as every route does.
4. Nothing under `deploy/` changed since the morning's deploy, so no unit was installed again.

## 2. A whole analysis, timed

1. **The run.** 150 consecutive JPGs of the closed roll `2026-05-04_x100vi_02` were copied to the guest's own disk and ingested into a scratch root in 26 s. `image-roll analyse --pending` then ran as the service user, with the same network block as `deploy/bin/image-roll-analyse`.
2. **The cost.**

   | | Release before (#76) | Phase 2 |
   | --- | --- | --- |
   | 150 shots, previews made | 258 s | 370 s |
   | A roll of 900 | about 26 min | about 37 min |
   | Memory peak | not measured | 1.5 GiB |

   The new passes add about 0.75 s a photo. John set no ceiling on analysis time (#81, D18).
3. **The overlay files.** Every photo got one, at about 4 KB, 600 KB for the 150.
4. **What the new signals said.**

   | Reason | Shots of 150 |
   | --- | --- |
   | Subject in a softer layer | 29 |
   | Cluttered | 3 |
   | Flat depth | 2 |
   | Subject cut off | 1 |

   - "Subject in a softer layer" fired on 19% of these shots, against 11% on the measurement roll's previews. It is the first reason to watch in John's test (#81, D29).
   - The placement, subject size and subject prominence readings are missing on the 4 or 5 shots with no subject, as designed.
   - The suggestions came out as 40 picks and 1 skip, with the rest unmarked. The new signals add no skip of their own.
5. **Cleanup.** The scratch root and its copies of the roll were deleted after the run. So were the guest's measurement copies in `/var/tmp/ir-measure` (#81, D22).

## 3. Still open

1. **John's test (W11).** John tests the phase on a real roll on the guest, and his approval on #81 closes it.
2. **D29 and D30.** They shipped at their recommended settings and wait for John's word. "Subject in a softer layer" fires at a quarter of the sharpest layer's detail. "Cluttered" needs two or more large competing objects.
