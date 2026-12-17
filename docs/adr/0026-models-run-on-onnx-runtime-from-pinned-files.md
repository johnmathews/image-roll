# Models run on ONNX Runtime, from pinned files

**Status:** accepted (2026-12-17).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Phase 1's model signals (#76) use three models, picked by John from measurements on the guest and a real roll ([journal](../../journal/261217-model-measurements.md)): CLIP ViT-B/32 for look-alikes, U²-Net for the subject, and MediaPipe's Face Landmarker for closed eyes. MediaPipe Tasks, the Face Landmarker's own runtime, needs `libEGL.so.1`, which the guest lacks, and on the Mac held a connection to Google. ONNX Runtime 1.32 sends usage telemetry to Microsoft by default. Analysis reads private photos.

## 2. Decision

1. ONNX Runtime, on the CPU, is the one model runtime, and a dependency of the package.
2. Each model file is pinned in `image_roll.analysis.models` by its address, size and SHA-256. `image-roll models fetch` downloads them at install into `IMAGE_ROLL_MODELS_DIR`, keeping a download only when both match. Analysis never downloads: it refuses a file that is missing or the wrong size, and names the command.
3. The face models are Google's MediaPipe Face Landmarker converted to ONNX by QtMeshEditor, not the `mediapipe` package (#76, D12). They come from image-roll's own GitHub release `models-2026-12-17`, with Google's LICENSE and a NOTICE, so an install depends on no third party's repository (D13).
4. Telemetry is off in code. The one function that opens a session sets `ORT_DISABLE_TELEMETRY=1` before ONNX Runtime first loads and calls `disable_telemetry_events()`. The deploy blocks outbound network for analysis as a second layer.

## 3. Licences

| File | Licence |
| --- | --- |
| `clip_b32_vision.onnx` | MIT: Xenova's export and OpenAI's CLIP code. OpenAI's model card states none |
| `u2net.onnx` | Apache-2.0 code; the weights state none. rembg's asset; rembg is MIT |
| The three `mediapipe_face_*.onnx` | Apache-2.0, Google |

## 4. Consequences

1. An install runs `image-roll models fetch` once: about 530 MB from GitHub and Hugging Face.
2. `image-roll models check` hashes every file. Opening a session checks the size only: hashing 352 MB at every open is too slow.
3. `GET /api/health` lists the files that are missing or the wrong size.
4. A new model or version is a reviewed change to its pin (ADR-0012).
5. The container image carries the runtime and no model file.
6. Until the deploy blocks outbound network for analysis, the code switch is the only layer.
