/**
 * What a hand does to a crop: moving it, dragging one of its eight handles, choosing a ratio and
 * swapping its sides. Each gives a new crop to ask for. `shown` in `lib/shape.ts` then says how
 * much of it the photo has room for. docs/edit.md §1.5.
 */
import {
  type Frame,
  type Point,
  type Ratio,
  type Rect,
  type Shape,
  type Space,
  TOUCHING,
  type Wall,
  halfOf,
  nearest,
  proportion,
  room,
  shown,
  wanted,
} from '@/lib/shape'

export const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'] as const
export type Handle = (typeof HANDLES)[number]

/** The crop is kept with 6 decimals, so a corner on an edge can come out this far past it. */
const ROUNDED = 5e-6

/** A handle makes no side of a crop shorter than this share of the frame's. */
export const LEAST_SIDE = 0.08

type Edges = readonly [left: number, top: number, right: number, bottom: number]

const edgesOf = ({ left, top, width, height }: Rect): Edges => [
  left,
  top,
  left + width,
  top + height,
]

/** With 6 decimals, as the document has it. The far edges are rounded, so none passes 1. */
function kept([left, top, right, bottom]: Edges): Rect {
  const round = (value: number): number => Math.round(Math.min(1, Math.max(0, value)) * 1e6) / 1e6
  const between = (from: number, to: number): number =>
    Math.round((round(to) - round(from)) * 1e6) / 1e6
  return {
    left: round(left),
    top: round(top),
    width: between(left, right),
    height: between(top, bottom),
  }
}

/** For each side of a room, how far a point is past it, in shares of the frame. */
type CornerWall = (x: number, y: number) => number

function cornerWalls(shape: Shape, frame: Frame, place: Rect): CornerWall[] {
  const half = halfOf(frame)
  return room(shape, frame, place).map(
    ([a, b, c]) =>
      (x, y) =>
        a * (2 * x - 1) * half[0] + b * (2 * y - 1) * half[1] - c,
  )
}

/** Where the four corners are among the edges. */
const CORNERS = [
  [0, 1],
  [2, 1],
  [2, 3],
  [0, 3],
] as const

/**
 * A crop that a hand drew, as the document has it. It is beyond the camera's picture when a corner
 * is, by more than the rounding. In a free ratio it is the crop itself that was turned.
 */
function drawn(shape: Shape, frame: Frame, edges: Edges): Shape {
  const beyond_camera = cornerWalls(shape, frame, frame.camera).some((past) =>
    CORNERS.some(([x, y]) => past(edges[x], edges[y]) > ROUNDED),
  )
  const ratio_turned = shape.ratio !== 'free' && shape.ratio_turned
  return { ...shape, crop: kept(edges), ratio_turned, beyond_camera }
}

/**
 * The crop moved by `dx` and `dy`, in shares of the frame, with its size kept. At an edge of the
 * photo it slides along. `shape` is the one from when the move began.
 */
export function moved(shape: Shape, frame: Frame, [dx, dy]: Point, place: Rect): Shape {
  const from = shown(shape, frame, place)
  const half = halfOf(frame)
  const asked: Space = [
    (2 * (from.left + dx) + from.width - 1) * half[0],
    (2 * (from.top + dy) + from.height - 1) * half[1],
    0,
  ]
  const walls = room(shape, frame, place).map(([a, b, c]): Wall => {
    const reach = Math.abs(a) * from.width * half[0] + Math.abs(b) * from.height * half[1]
    return [[a, b, 0], c - reach]
  })
  const [x, y] = nearest(asked, walls)
  const left = (x / half[0] + 1 - from.width) / 2
  const top = (y / half[1] + 1 - from.height) / 2
  return drawn(shape, frame, [left, top, left + from.width, top + from.height])
}

/**
 * The crop with one handle dragged by `dx` and `dy`, in shares of the frame, as far as the photo
 * goes. With a ratio a corner holds the corner across it, and a side holds the middle of the side
 * across it. `shape` is the one from when the drag began.
 */
export function dragged(
  shape: Shape,
  frame: Frame,
  handle: Handle,
  [dx, dy]: Point,
  place: Rect,
): Shape {
  const from = shown(shape, frame, place)
  const start = edgesOf(from)
  const asked = proportion({ ...shape, crop: from }, frame)
  const target =
    asked === null
      ? freely(start, handle, dx, dy)
      : inRatio(start, handle, dx, dy, (asked * frame.height) / frame.width)
  const walls = cornerWalls(shape, frame, place)
  let edges = reached(start, target, walls)
  if (asked === null) {
    // One side has met the edge of the photo. The other can still follow the hand.
    edges = reached(edges, [target[0], edges[1], target[2], edges[3]], walls)
    edges = reached(edges, [edges[0], target[1], edges[2], target[3]], walls)
  }
  return drawn(shape, frame, edges)
}

function freely([l, t, r, b]: Edges, handle: Handle, dx: number, dy: number): Edges {
  const across = Math.min(LEAST_SIDE, r - l)
  const down = Math.min(LEAST_SIDE, b - t)
  return [
    handle.includes('w') ? Math.min(l + dx, r - across) : l,
    handle.includes('n') ? Math.min(t + dy, b - down) : t,
    handle.includes('e') ? Math.max(r + dx, l + across) : r,
    handle.includes('s') ? Math.max(b + dy, t + down) : b,
  ]
}

/** `across` is the width for each part of the height, both in shares. */
function inRatio(
  [l, t, r, b]: Edges,
  handle: Handle,
  dx: number,
  dy: number,
  across: number,
): Edges {
  const [w, h] = [r - l, b - t]
  const east = handle.includes('e') ? 1 : handle.includes('w') ? -1 : 0
  const south = handle.includes('s') ? 1 : handle.includes('n') ? -1 : 0
  // A corner follows the hand along the crop's diagonal.
  const longer = ((east * dx) / w + (south * dy) / h) / (east !== 0 && south !== 0 ? 2 : 1)
  const least = Math.min(w, Math.max(LEAST_SIDE, LEAST_SIDE * across))
  const width = Math.max(least, w * (1 + longer))
  const height = width / across
  const left = east > 0 ? l : east < 0 ? r - width : (l + r - width) / 2
  const top = south > 0 ? t : south < 0 ? b - height : (t + b - height) / 2
  return [left, top, left + width, top + height]
}

/** The furthest of the crops between two, of which the first lies inside, that lies inside. */
function reached(from: Edges, to: Edges, walls: CornerWall[]): Edges {
  let share = 1
  for (const past of walls)
    for (const [x, y] of CORNERS) {
      const [before, after] = [past(from[x], from[y]), past(to[x], to[y])]
      // A corner that lies on the edge and stays there can come out a hair past it.
      if (after > TOUCHING && after > before)
        share = Math.min(share, Math.max(0, -before / (after - before)))
    }
  const between = (at: 0 | 1 | 2 | 3): number => from[at] + (to[at] - from[at]) * share
  return [between(0), between(1), between(2), between(3)]
}

/**
 * The crop in another ratio. The document keeps the crop as it was drawn, and `wanted` gives it
 * the ratio, so a walk through the ratios ends where it began. "Free" has no ratio to give, so
 * there the crop with its ratio becomes the drawn one. Whether it is beyond the camera's picture is
 * for a hand to change, and stays.
 */
export function withRatio(shape: Shape, frame: Frame, ratio: Ratio): Shape {
  const ratio_turned = shape.ratio !== 'free' && shape.ratio_turned
  if (ratio !== 'free') return { ...shape, ratio, ratio_turned }
  if (shape.ratio === 'free') return shape
  // A crop that nobody has drawn stays so in the photo's own ratio.
  if (shape.crop === null && shape.ratio === 'original') return { ...shape, ratio }
  return { ...shape, ratio, ratio_turned: false, crop: kept(edgesOf(wanted(shape, frame))) }
}

/** The crop with its sides swapped: upright, or back on its side. A square has none to swap. */
export const swapped = (shape: Shape): Shape =>
  shape.ratio === '1:1' ? shape : { ...shape, ratio_turned: !shape.ratio_turned }
