# Dates as people say them

A day on screen now reads "26 Dec" and no longer "2026-12-26". John decided it on 2026-12-26: "image roll should indeed use the dd-mmm date format".

1. **Where it shows:** when a roll's set-aside files are deleted, when the password was changed, when the presets were checked, and when a failed finished photo is tried again.
2. **The year shows only when it is not this one.** "24 Dec" for a password changed a year ago would mislead. So near the end of December a deletion in January reads "9 Jan 2027".
3. **The short months are written out in the code.** A browser's own British English says "Sept", four letters among eleven of three.
4. **What keeps "2026-12-26":** roll names, the search by date, the API, and what the commands on the server print. The daily sweep prints UTC to the second for the log, beside roll names that start with such a day.
5. **One sentence comes from the server:** the Presets page shows why an export and its RAW file are two photos, with the time of each. It reads "20 Dec 2026 at 10:31:05", always with the year, because the server keeps the text. `image-roll presets check` prints the same sentence. The review found it.
6. **The tests don't spell out a day without its year,** or they would fail from 1 January. One test holds the clock still and checks the form itself (`format.spec.ts`).
