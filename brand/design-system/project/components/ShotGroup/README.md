One group of shots on a band of film, under a one-line header.

## Use

- **The band:** a `tile` fill with `radius-sm` corners, `space-5` of padding above and below and `space-1-5` at the sides.
- **The sprocket holes:** a row along the top edge and a row along the bottom edge, `space-1-5` in from the edge and `space-2` in from each end. Each hole is `canvas`, 8px wide and 5px tall, and one comes every 18px. The edges are hard.
- **The header:** the group's name in `title-3`, then its kind, its count and the time of its first shot in `caption` and `ink-secondary`, joined by middle dots.
- **The shots:** ShotTiles `space-4` apart, `space-2` under the header, best first. A group with more shots than fit across runs onto further rows inside the same band.

## Two ways to lay it out

"One group per row" in the SheetHeader chooses (mockup `261229-rows-and-picks`, 1A and 1C).

- **On, as the sheet starts: a row of its own.** The band runs the sheet's full width, however few shots it holds, and takes the sheet's column tracks (`subgrid`), so photos line up from group to group. The band is what keeps groups apart, with `space-4` between two of them.
- **Off: a box.** Groups share a row where they fit. Each is as wide as its photos and has a 1px `control-border`, because two bands side by side need an edge. `28px` of ground lies between two boxes (`space-4` and twice the band's `space-1-5`), more than the `space-4` between two photos, and `space-4` between two rows. A box wider than the sheet takes the sheet's width and runs onto more rows.
- A box's height is its own: a group with a reason under a photo is taller than its neighbour.
- **Below 640px** every group has a row of its own, two photos across, and there is no box.

## Kinds

| Kind | What it holds | Header |
| --- | --- | --- |
| Burst | Shots taken in quick succession | "Group 7", "Burst · 5 shots · 14:02" |
| Similar | Shots that look alike, taken further apart | "Group 8", "Similar · 4 shots · 14:10" |
| Single | One shot with no neighbour | "Group 10", "Single · 14:30" |
| Videos | Every video on the roll, in the order taken | "Videos", "2 videos · not scored" |

## States

A group has no state of its own. Its shots carry theirs, and one of them, or two, the app's suggestion. The only shot of a group carries none, and what counts is the whole group: when "Show discarded" leaves one photo of five, it keeps its Suggested tag.

## You provide

The group's number, its kind, the time of its first shot, its shots in rank order, and which of the two layouts the sheet uses.

## In the app

A `<section>` labelled by its heading. The band and its holes are CSS: a background and two pseudo-elements. A box is as wide as `n` photos: `min(100%, n × (photo + 16px) − 2px)`, its padding and border included.
