# LUT tools built

Unit W7 of Phase 3: `image_roll.lut`, which turns a Lightroom preset into a LUT and applies it. The facts are in [docs/presets.md](../docs/presets.md). This entry holds the decisions and what is still open.

## Decisions

1. **The chart stays at level 8**, as the README said. Measured errors at levels 5 to 12 show nothing visible to gain above it.
2. **One folder per preset, and no renaming.** Lightroom's export has a Put in Subfolder field, so typing the preset's name there is the only change between exports. The folder's name becomes the LUT's name.
3. **An altered chart stops the run.** A LUT built on a chart that Lightroom changed is wrong in a way nobody sees, so `convert` asks for `--correct` or `--as-is` and does not choose.
4. **The correction inverts the untouched export**, so the LUT maps Lightroom's picture without the preset to its picture with it. That is the step the matching LUT hands over to.
5. **An unchanged value stands for the exact node.** The chart rounds to 16 bits, and without this an untouched chart gave a LUT a hair off the identity.
6. **A profile's own table is read, because it could be proved.** A table's name is the MD5 of its content, and all 313 installed tables matched. How Lightroom applies the table could not be proved, and the command says so.
7. **Tables marked "embed never" are refused.** The maker asked for them not to be copied into other files. The chart gives the same look.
8. **tifffile is a new runtime dependency.** Pillow cannot hold a 16-bit colour picture, and the render and fitting units need to read the same TIFFs.

## Found on the way

1. A `.cube` line with `nan` in the middle passed the first check, since `max(0, nan)` is 0 in Python. The test for it caught that.
2. CIEDE2000 jumps where two hues are opposite. Two correct versions disagree there when their Lab values differ by a rounding, so the formula is compared on the same Lab values.
3. The ordinary presets installed on the Mac hold no table. They need the chart.

## After the review

The review found that a wrong LUT could be written without a word. What changed:

1. **The undo could run away.** The fixed step overshot where the change was steeper than 2 to 1, so a change of 1.5 stops reversed greys. The step now adapts per node (the extragradient method, which converges for any change that never turns a colour back), and the result is checked by sending it forward. +1, +1.25, +1.5 and +2 stops and hard contrast curves come out with no visible error.
2. **Distorted charts passed.** The review's suggestion, a limit on the second difference, would have refused at least 11 of 225 real tables. The chart's own seams tell more: a distortion bends the table at every eighth step of green, and a look does not. Real tables score 0.09 at most, and every distortion the review named 0.94 or more, except the half turn, which has a check of its own. A cut to pure black or pure white is an honest look and is refused.
3. **A TIFF strip of no bytes** is filled with black by the library. It is now refused. This was found while testing the check for cut files, which the library already makes, so that check went.
4. A `.cube` file needs a line end on its last line, because a number cut in two is still a number.
5. The MD5 match proves the bytes of a profile's table and not their meaning. The page says so now.

## Open

1. No chart has been through Lightroom. The export without a preset is the first real check.
2. The cost on the guest is not measured.
3. Fitting the matching LUT is W8.
