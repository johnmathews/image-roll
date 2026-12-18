# D-FINE-S finds the supporting subjects

**Status:** accepted (2026-12-18).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Composition scoring (#81) needs the objects around the main subject. Five detectors were measured on the guest and a real roll against John's marks on 20 frames. The full tables are in `journal/261218-composition-measurements.md`. John picked at gate G1 (2026-12-18, D20).

## 2. Decision

1. Supporting subjects come from D-FINE-S, trained on COCO. It agreed with 16 of John's 20 marks. YOLO11s agreed with 13, RT-DETRv2-S 12, YOLO11n 12 and D-FINE-N 5.
2. On the guest (2 vCPU) it takes 0.30 s a photo at 2 threads, with a 382 MiB peak.
3. The pin is the onnx-community export at a fixed Hugging Face commit, `onnx/model.onnx`, 41,535,197 bytes. The export's preprocessor config is not fetched: its values are constants in `models.py` (squash to 640 px, scale to 0..1, no normalising). Outputs are `logits` and `pred_boxes`.
4. Licence: Apache-2.0, from D-FINE's repository and the ustc-community card. The onnx-community export states none of its own. Licences did not filter the candidates (D19).

## 3. Rejected

1. YOLO11s (13 marks) and YOLO11n (12) agreed with fewer of John's marks.
2. RT-DETRv2-S agreed with 12 marks.
3. D-FINE-N agreed with 5 marks, the fewest.

## 4. Consequences

1. `models fetch` downloads 42 MB more, from Hugging Face.
2. The detection pass (W6) reads the 300 queries with a sigmoid per class, and keeps boxes at 0.5 or more.
3. A different detector or version is a reviewed change to the pin (ADR-0012, ADR-0026).
