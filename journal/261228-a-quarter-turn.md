# A quarter turn

R will turn a photo a quarter clockwise, crop and all ([ADR-0053](../docs/adr/0053-a-turn-comes-before-the-rest-of-the-shape.md)). This part is the edit, the pictures and the endpoint. The keys and the buttons come next.

1. **Turning the maths alone was not enough.** The formulas are the same for a turned photo, but edges are rounded towards the top left. A turned crop could then have another pixel at one side. So the server and the browser work out the picture without the turn, and turn that.
2. **`frame` had two possible meanings.** It is the frame before the turn. The place of the RAW is measured there, and the frozen edits of approved rolls did not have to change. The price is that whatever draws a crop has to turn the frame first.
3. **A square photo has no way up.** The rule for ratios asked whether the photo is taller than wide, so 3:2 did not turn with a square. It now lies on its side and stands after a quarter.
4. **The hash of an edit would have changed for all of them,** with a field more in the document. An edit open in a tab during the upgrade could then not be saved, and every edited picture would have been made again. A turn of 0 stays out of the hash. The next field that is added needs the same.
5. **"No preset" on the Preset tab is the camera's own small picture,** which nothing draws. The browser turns it with CSS.
6. **"Reset crop" leaves the turn,** by the design system. A portrait without its crop is still a portrait.
