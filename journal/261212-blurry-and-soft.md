# Blurry and Soft: one word per shot (W16)

John picked option 6a: "Blurry" and "Soft", set like any other reason.

- Below the blur floor a shot reads "Blurry". From the floor up to 0.15 it reads "Soft". Never both.
- `REASON_BLURRED` became `REASON_BLURRY`. `displayed_reasons` in `scoring.py` drops the signal's "Soft" when the ranking said "Blurry", so the tuned floor decides and the two reasons cannot disagree.
- Stored rows keep the old word until the roll is analysed again or re-ranked. No migration.
- The voice file's example "Subject soft" now reads "Soft".
