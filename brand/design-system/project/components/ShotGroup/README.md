One group of shots on a band of film, under a one-line header.

## Use

- **The band:** a `tile` fill with `radius-sm` corners, `space-5` of padding above and below and `space-1-5` at the sides.
- **The sprocket holes:** a row along the top edge and a row along the bottom edge, `space-1-5` in from the edge and `space-2` in from each end. Each hole is `canvas`, 8px wide and 5px tall, and one comes every 18px. The edges are hard.
- **The header:** the group's name in `title-3`, then its kind, its count and the time of its first shot in `caption` and `ink-secondary`, joined by middle dots.
- **The shots:** ShotTiles `space-4` apart, `space-2` under the header, best first. A group with more than five shots runs onto further rows inside the same band.

## Kinds

| Kind | What it holds | Header |
| --- | --- | --- |
| Burst | Shots taken in quick succession | "Group 7", "Burst · 5 shots · 14:02" |
| Similar | Shots that look alike, taken further apart | "Group 8", "Similar · 4 shots · 14:10" |
| Single | One shot with no neighbour | "Group 10", "Single · 14:30" |
| Videos | Every video on the roll, in the order taken | "Videos", "2 videos · not scored" |

## States

A group has no state of its own. Its shots carry theirs.

## You provide

The group's number, its kind, the time of its first shot, and its shots in rank order.

## In the app

A `<section>` labelled by its heading. The band and its holes are CSS: a background and two pseudo-elements.
