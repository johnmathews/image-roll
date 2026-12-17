# The roadmap, reordered

> Purpose: what John decided about image-roll's roadmap on 2026-12-17, and what changed in the docs.

## 1. Decisions

1. **No phase briefs. The gate stays.** The README asked for a brief in `docs/phases/phase-N.md` before each phase. None was ever written: the work went through GitHub tracking issues, engineering-team plans, ADRs and the journal. Each phase now has a tracking issue, filed when the phase starts. John still approves a phase before it starts and tests it on a real roll before the next one.
2. **The order:** finish Phase 1's model signals, then composition scoring, then RAW and presets, then the Edit view. RAW and presets moved ahead of edits.
3. **Phase 2 is split.** The signals the first version was meant to have (closed eyes, subject sharpness, embedding near-duplicates) and the weight sliders finish Phase 1 ([#76](https://github.com/johnmathews/image-roll/issues/76)). Composition (detector, depth, aesthetics) stays Phase 2.
4. **Daily snapshots are enough.** The runbook's hourly snapshots are dropped.
5. **The NAS disks under the dataset sleep from midnight to 09:00** to save energy. Nothing scheduled may read or write the dataset then.

## 2. What changed

1. README: the roadmap table and its phases, "How each phase runs" (tracking issue instead of brief), decision 14 and the roles (a lead agent on Opus, never Fable), and the night-time rule under Homelab context.
2. CLAUDE.md: the homelab guest exists. Its Shipping entry now says how it is upgraded and checked.
3. Runbook §2 item 2: daily snapshots, after 09:00.

## 3. Still open

1. **ADR-0024** limits the first Edit view to JPG and HEIC because RAW was to come later. With RAW in Phase 3, Phase 4 starts by asking John whether the first version edits RAW too.
2. **How long analysis may take for a full card**, asked in #76. The models are measured on the guest first.
3. **The disks did not sleep on the night of 2026-12-16.** They stayed active for the whole night, with no change of state. image-roll's units logged nothing that night apart from the one-minute health check, which opens no file. The cause lies outside image-roll and is followed up on the homelab side.
4. **Offsite copy.** The runbook asks for a Cloud Sync of `library/`, `00_inbox/` and the catalogue backup to an offsite bucket. Whether one exists is not confirmed.
