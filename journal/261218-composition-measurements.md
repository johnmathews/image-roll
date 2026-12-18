# Model measurements for Phase 2 (S1)

> Purpose: what each candidate model for Phase 2's composition signals costs on the homelab guest and what it found on a real roll, the models John picked from that (#81, S1), and what the measuring turned up along the way.

## 1. How it was measured

1. **Material.** The same roll as Phase 1's S1, `2026-05-04_x100vi_02` (X100VI, 908 photo shots), through the previews kept for Phase 1 (#81, D22). Nothing read an original.
2. **Candidates.** Licences did not filter them (John, D19 on #81). Detectors: D-FINE N and S, RT-DETRv2-S, YOLO11 n and s. Depth: Depth Anything V2 Small (518 and 364 px, and int8), Base and Large, MiDaS v2.1 small. Aesthetics: LAION's linear head on CLIP B/32, LAION's improved predictor on CLIP ViT-L/14, TOPIQ-IAA, MUSIQ-AVA and NIMA from pyiqa, and aesthetic-predictor v2.5 on SigLIP. Placement needs no new model: it reads U²-Net's mask.
3. **Conversion.** Models with no ready ONNX file were exported by `scripts/convert_candidates.py` and checked against their PyTorch originals on 20 public-domain photos: the largest score difference was 1.2e-05. MUSIQ runs at one fixed scale, a 1024 px square, because its multi-scale input does not export; on those photos that ranks them with 0.90 agreement against pyiqa's own MUSIQ at 2048 px.
4. **Speed and memory** on the guest (2 vCPU, 3 GiB RAM), with the test Immich running: each model alone over 50 previews at 1 and 2 threads, in a unit capped at 2300 MiB with no swap, so a model too large for the guest fails alone.
5. **Effect** on the Mac: each model over all 908 previews, and John's marks on a local report page.

## 2. Speed and memory on the guest

Seconds a photo are the median of 50, inference alone. Peak memory is at 2 threads.

| Model | Signal | 1 thread (s) | 2 threads (s) | Peak (MiB) |
| --- | --- | --- | --- | --- |
| D-FINE-N | supporting subjects | 0.17 | 0.12 | 235 |
| D-FINE-S | supporting subjects | 0.46 | 0.30 | 382 |
| RT-DETRv2-S | supporting subjects | 0.75 | 0.46 | 397 |
| YOLO11n | supporting subjects | 0.11 | 0.07 | 231 |
| YOLO11s | supporting subjects | 0.29 | 0.18 | 332 |
| MiDaS v2.1 small, 256 px | depth | 0.11 | 0.07 | 284 |
| Depth Anything V2 Small, 364 px | depth | 1.23 | 0.76 | 440 |
| Depth Anything V2 Small, 518 px | depth | 3.34 | 2.01 | 770 |
| Depth Anything V2 Small int8, 518 px | depth | 4.86 | 3.19 | 701 |
| Depth Anything V2 Base, 518 px | depth | 9.61 | 5.52 | 1601 |
| Depth Anything V2 Large, 518 px | depth | killed at the cap | killed at the cap | over 2300 |
| LAION B/32 head (CLIP B/32 and its head) | aesthetics | 0.12 | 0.07 | 535 |
| NIMA | aesthetics | 0.28 | 0.16 | 586 |
| TOPIQ-IAA | aesthetics | 1.55 | 0.96 | 1114 |
| MUSIQ-AVA, 1024 px | aesthetics | 2.51 | 1.79 | 1158 |
| LAION improved, CLIP ViT-L/14 | aesthetics | 1.89 | 1.39 | 1713 |
| aesthetic-predictor v2.5, SigLIP | aesthetics | killed at the cap | killed at the cap | over 2300 |

1. At 2 threads a roll of 900 costs about 2 minutes for D-FINE-N, 30 minutes for Depth Anything Small at 518 px, 11 at 364 px, and 83 for Base. Analysis already takes about 26 minutes for such a roll.
2. The LAION B/32 head costs nothing in production: analysis already runs CLIP B/32 for look-alikes, and the head is one dot product on its embedding.
3. The int8 Depth Anything is slower than fp32 on this CPU, and barely smaller in memory.
4. No run opened a connection: the harness's watch patches Python's `connect` and samples the process's sockets every 0.2 s.

## 3. What John's marks found

John marked 80 frames of the roll on 2026-12-18 on a local report page, 20 in each section. A frame counts as right for a model when John ticked that model. Where the models disagreed, the page showed those frames first, so these counts flatter none of them.

| Signal | Marks right, of 20 | Pick |
| --- | --- | --- |
| Supporting subjects | D-FINE-S 16; YOLO11s 13; RT-DETRv2-S 12; YOLO11n 12; D-FINE-N 5 | D-FINE-S |
| Depth bands | Depth Anything V2 Small 518 12; Small int8 11; MiDaS small 11; Small 364 10; Base 10 | MiDaS small |
| Aesthetic order | John saw no better frame in 10 pairs. Of the other 10: NIMA 8; MUSIQ 6; LAION B/32, LAION L/14, TOPIQ and v2.5 4 each | NIMA |
| Placement from U²-Net's mask | 11 verdicts right | no new model |

1. **Supporting subjects.** D-FINE-S is clearly the best, at about 4.5 minutes for a roll of 900.
2. **Depth.** No model stood out: each got the near, middle and far bands right on about half the frames. MiDaS is the cheapest by far, at about 1 minute a roll. The bands get a low weight and serve mostly as a reason and an overlay layer, and John may revisit this (#81, D27).
3. **Aesthetics.** NIMA leads, on only 10 pairs. Four of the six models agreed with John less often than a coin would. NIMA gets a modest weight, and the slider can raise it.
4. **Placement.** The verdict was wrong on 9 of 20 frames. John agreed these fixes (#81, D28):
   - "Centred" was right within 0.05 of the centre and wrong at 0.07, so it tightens to 0.06.
   - "On a third" widens to 0.09.
   - "Cut off" needs 28% of the subject's border on an edge, and the bottom edge counts for less, since a person cropped at the waist is normal framing.
   - A very small subject counts as no subject.

## 4. Picks

| Signal | Model | Seconds a photo on the guest | ADR |
| --- | --- | --- | --- |
| Supporting subjects and clutter | D-FINE-S | 0.30 | ADR-0027 |
| Depth bands | MiDaS v2.1 small, 256 px | 0.07 | ADR-0028 |
| Aesthetic score | NIMA, Inception-ResNet-v2 on AVA | 0.16 | ADR-0029 |

Together they add about 8 minutes to a roll of 900, on top of the 26 minutes analysis already takes. John picked the overlay direction at the same time: traced lines, one layer at a time (#81, G2).

## 5. Limits of this measurement

1. **A small sample.** Twenty marks a section tell a clear winner from the rest, as with D-FINE-S, but do not separate models within a few marks of each other.
2. **One roll from one camera.** Every frame is a 2026 X100VI roll, mostly of family in daylight.
3. **The guest's spare memory sets a ceiling.** Depth Anything V2 Large and aesthetic-predictor v2.5 could only be picked if the guest had more than its 3 GiB.
