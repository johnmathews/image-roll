# NIMA scores the aesthetics

**Status:** accepted (2026-12-18).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The overall aesthetic score (#81) is one input to ranking, never the verdict. Six models were measured on the guest and a real roll. John marked 10 pairs where he preferred one frame, and the tables are in `journal/261218-composition-measurements.md`. John picked at gate G1 (2026-12-18, D20).

## 2. Decision

1. The aesthetic score comes from NIMA (Inception-ResNet-v2, trained on AVA). On the 10 pairs it agreed 8 times. MUSIQ agreed 6 times. LAION B/32 linear, LAION improved L/14, TOPIQ-IAA and aesthetic-predictor v2.5 agreed 4 times each. The sample is thin, so the weight stays modest.
2. On the guest it takes 0.16 s a photo at 2 threads, with a 586 MiB peak.
3. NIMA has no public ONNX file. `scripts/convert_candidates.py` exported it from pyiqa 0.1.17 (`nima`, weights `NIMA_InceptionV2_ava-b0c77c00.pth` from chaofengc/IQA-PyTorch-Weights at commit f480f1d8). image-roll hosts the result as `nima.onnx`, 217,349,881 bytes, in its release `models-2026-12-18`, with the licences and a NOTICE, as it hosts the face models (ADR-0026, D13).
4. Input: shorter side to 299 px (bilinear), centre crop, scale to 0..1, mean and spread 0.5. Output `score`, 1 to 10, higher is better, with AVA's ten-bin mean inside the graph.
5. Licence: CC-BY-NC-SA-4.0 for the weights, PolyForm-Noncommercial-1.0.0 for the pyiqa code. Both bar commercial use. Licences did not filter the candidates (D19).

## 3. Rejected

1. aesthetic-predictor v2.5 did not fit the guest's memory (killed at a 2300 MiB cap).
2. MUSIQ, both LAION models and TOPIQ-IAA agreed with John on 6 pairs or fewer.

## 4. Consequences

1. `models fetch` downloads 217 MB more.
2. The aesthetics pass (W8) runs one model at a time like the others, and ranks by the score at a modest weight.
3. Both licences bar commercial use, so a commercial use of image-roll needs a different model first.
