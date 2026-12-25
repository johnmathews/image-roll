# What an edit reads

The Edit view (#14) comes next, and it needed one answer first: presets are fitted to RAW renders, and ADR-0024 said the first Edit view reads the JPG only.

1. **John decided it on 2026-12-25:** the RAW for a preset or a change of tones, the JPG for a crop and perspective ([ADR-0043](../docs/adr/0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md)). ADR-0024 is superseded.
2. **Perspective is new.** The mockup of 2026-12-16 had a crop and left straightening out of the first version. John named perspective, so the next mockup draws both.
3. **One shape for the pair.** John added that a crop, straightening or perspective on one file holds for the other. The camera can crop the JPG and leave the RAW whole, so equal fractions are not enough: the two have to be laid on one another.
4. **What it brings up:**
   - the first change of a tone also changes the photo's look, from the camera's to the RAW's;
   - the first such change waits about 30 s for a render, unless it was made ahead;
   - an analysis is refused while a render runs, so renders that start by themselves need a rule for that.
5. **Next:** a mockup of what the first one did not have, for John's pick, and the presets' tone formula in Python.
6. **2026-12-26: John picked A for all six questions** of [the mockup](../brand/design-system/mockups/261226-edit-raw-and-presets/README.md), and agreed that the server prepares the RAW of kept photos ahead of time, as a second step.
