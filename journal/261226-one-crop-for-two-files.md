# One crop for two files

The parts under the Edit view (#14): the stored edit ([ADR-0046](../docs/adr/0046-an-edit-is-one-document-in-the-catalogue.md)), the shape ([ADR-0045](../docs/adr/0045-one-shape-in-the-raws-frame.md)) and the view's cards in the design system. The queue for a RAW has [an entry of its own](261226-the-app-asks-for-a-raw.md). Nothing in the app calls them yet.

1. **A crop is measured in the RAW's frame.** John's rule is that a crop made on the JPG marks the same part of the RAW, and the other way round. The camera can crop its JPG to 16:9 or zoom it, and the RAW keeps everything.
2. **"No crop" and "a crop of everything" differ.** The first is the camera's edge, the second the whole RAW. The first build of the catalogue made one of the other, and would have lost a crop.
3. **A field was saved at the wrong end.** The lead asked for no new field for a crop drawn past the JPG's edge. The code then opened the RAW's room little by little, and a hand could not place a crop there: the edge ran up to 23 times as fast. One yes or no, `beyond_camera`, made it simple, with 68 lines less.
4. **A crop is kept as a hand drew it.** Its ratio is worked out each time, so swapping portrait and landscape twice gives the same crop. Saving the result had made it shrink to 44%.
5. **The place of the RAW beside its JPG is measured,** from the size alone, because cameras crop and zoom about the middle. Two real pairs were at most 1.8 pixels of 7,728 off. A zoom made in the camera itself has not been measured.
6. **A review hung for an hour and a half** on a browser script with no time limit. Each has one now.
7. **Open:** what the Edit view does when the two files can't be lined up. The design system draws the RAW with a notice to check the crop.
