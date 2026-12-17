# Model measurements for Phase 1 (S1)

> Purpose: what each candidate model for Phase 1's signals costs on the homelab guest and what it changed on a real roll, the models John picked from that (#76, S1), and what the measuring turned up along the way.

## 1. How it was measured

1. **Material.** The roll `2026-05-04_x100vi_02` (X100VI, 936 shots, 908 photo shots, 356 groups) was already closed, so `analyse` refuses it and the close had dropped the previews of the shots not kept. `scripts/measure_models.py proxies` builds a scratch tree shaped like the inbox, made of links to the real files, and runs the production `ensure_proxies` on it. The originals were only read: listings of the 1,812 set-aside and 32 kept files before and after match on path, size, mtime and mode.
2. **Speed and memory** on the guest (2 vCPU Ryzen 5 PRO 4650G, 3 GiB RAM), with the test Immich running: each model alone over 50 previews at 1 and 2 ONNX Runtime threads.
3. **Effect** on the Mac: each model over all 908 previews. `scripts/measure_models.py report` writes a local HTML page of what each model flagged. John marked it right or wrong.
4. Making the 908 previews (2048 px and 640 px) from the dataset took 766 s on the guest, 0.84 s a shot.

## 2. Speed and memory on the guest

Seconds a photo are the median of 50, inference alone.

| Model | Signal | 1 thread (s) | 2 threads (s) | Peak RSS (MiB) | File (MB) |
| --- | --- | --- | --- | --- | --- |
| U²-Net | subject mask | 1.34 | 0.78 | 987 | 176 |
| U²-Net-P | subject mask | 0.54 | 0.32 | 621 | 4.6 |
| SigLIP 2 base | embedding | 0.44 | 0.27 | 695 | 372 |
| DINOv2-small | embedding | 0.18 | 0.12 | 297 | 89 |
| CLIP ViT-B/32 | embedding | 0.12 | 0.07 | 699 | 352 |
| MediaPipe Face Landmarker, Tasks | faces | did not start | did not start | | 3.8 |
| MediaPipe Face Landmarker as ONNX | faces | 0.022 | 0.019 | 173 | 6.4 |

At 2 threads a 908-photo roll costs about 12 minutes for U²-Net and 1 minute for CLIP. BiRefNet-lite stayed out: its ONNX export takes a fixed 1024×1024 input and needed 13 s and 5.6 GiB a photo on the Mac.

## 3. What John's marks showed

1. **Look-alike groups.** Each embedding model would merge some of the roll's groups into one; John marked whether the groups shown belong together. CLIP: 94 of 98 right; SigLIP 2: 20 of 21; DINOv2: 13 of 15. The wrong merges were the same pictures for all three. At CLIP's loosest threshold tested (cosine 0.951) 43 of 44 merges were right, and the roll's 356 groups became 262. The marks measure wrong merges only: missed look-alikes are not counted.
2. **Subject masks.** U²-Net: 38 of 39 masks right. U²-Net-P: 16 of 16. In all 20 groups marked, the frame with the sharpest subject was a better pick than today's whole-frame pick. The two models pick the same frame in only 90 of 139 groups of two or more, so U²-Net-P is not a drop-in for U²-Net.
3. **How small a subject is.** Half the roll's masks cover under 7% of the frame and a quarter under 2%. Masks of 0.2%, 0.5% and 0.7% were marked right. A floor of 1% would leave 156 frames with no subject; 0.2% leaves 56.
4. **Closed eyes.** MediaPipe found a face in 96 frames and gave 13 a blink score of 0.5 or more. John marked 4 really shut and 2 open; most of the rest are people looking down or away, which also lowers the eyelids. Gaze does not separate them: the model reads lowered lids as looking down, and the shut frames score highest of all. Head pitch does: the 4 shut frames tilt down 10° or less, the 7 looking down 18° or more. One open frame, tipped up 20°, still has a blink score of 0.54.

## 4. What John picked (gate G1)

1. **Look-alikes: CLIP ViT-B/32**, the cheapest of three that were wrong in the same places. Licence: MIT (the ONNX export and OpenAI's CLIP code; OpenAI's model card states none).
2. **Subject sharpness: U²-Net**, with the subject floor at 0.2% of the frame. Licence: the code is Apache-2.0, the weights state none of their own; the ONNX file is rembg's release asset, and rembg is MIT.
3. **Closed eyes: MediaPipe's Face Landmarker models as ONNX**, run by ONNX Runtime (Apache-2.0, Google's weights). MediaPipe Tasks needs `libEGL.so.1`, which the guest lacks, and on the Mac it held a connection to Google. Two public conversions of its three models exist; QtMeshEditor's comes with its conversion script and a check against MediaPipe. Its blink scores correlate 0.96 with MediaPipe Tasks over 129 faces and match exactly given the same landmarks. On the guest it ran without libEGL, and a packet capture showed no outbound traffic. The files are copied into a GitHub release of image-roll with Google's licence and NOTICE (W3), so an install does not depend on a third party's repo.
4. **Faces looking down:** closed eyes judges a face only when its head tilts down less than a cut-off, about 10°, kept as a setting and checked on John's next real roll.

## 5. Found on the way: ONNX Runtime's telemetry

ONNX Runtime 1.32 sends usage telemetry to Microsoft (`mobile.events.data.microsoft.com`) by default. On macOS a measuring run held a TLS connection to it. With `ORT_DISABLE_TELEMETRY=1`, or with `onnxruntime.disable_telemetry_events()`, no connection was seen. The harness now does both before it opens a model. A packet capture of one run on the guest, without the switch, showed no lookup and no connection, so the Linux build may stay quiet, but one run proves little. The runtime's ADR (W3) makes the switch a rule, with outbound network blocked for analysis as a second layer.

## 6. Still open

1. The head-pitch cut-off rests on 13 frames, 6 of them marked.
2. Speed of a whole `analyse` with the picked models on the guest, run one model at a time (W4).
3. Missed look-alikes: no measure exists of groups CLIP should merge and does not.
