/**
 * Where focus goes on the contact sheet. Pure functions, so the rules are tested without a page.
 */
import type { Group, Shot } from '@/api/types'

/** True for a shot that is a video. The sheet puts the videos in a group of their own, last. */
export const isVideo = (shot: Pick<Shot, 'shape'>): boolean => shot.shape === 'video'

/**
 * Every shot of a roll in the order the sheet draws it: each group in turn, its shots best
 * first, then the photos the analysis has not reached, then the videos.
 */
export function readingOrder(groups: readonly Group[], notScored: readonly Shot[]): Shot[] {
  return [
    ...groups.flatMap((group) => group.shots),
    ...notScored.filter((shot) => !isVideo(shot)),
    ...notScored.filter(isVideo),
  ]
}

/**
 * J and K: the next or the previous shot in reading order, across groups. It stops at both
 * ends. With no shot focused, or one that is no longer on the sheet, it starts at the first.
 */
export function step(
  order: readonly number[],
  current: number | null,
  delta: 1 | -1,
): number | null {
  const first = order[0]
  if (first === undefined) return null
  const index = current === null ? -1 : order.indexOf(current)
  if (index === -1) return first
  return order[Math.min(order.length - 1, Math.max(0, index + delta))] ?? first
}

/** Where a shot's tile is on the page. */
export interface Box {
  id: number
  left: number
  right: number
  top: number
  bottom: number
}

/** Tiles whose tops are closer than this many pixels are on one row. */
const SAME_ROW = 4

const middle = (box: Box): number => (box.left + box.right) / 2

/**
 * The up and down arrows: the shot in the nearest row above or below whose middle is closest
 * to this one's. Groups share the sheet's columns, so "directly below" is the same column.
 * On the top or the bottom row focus stays where it is.
 */
export function rowStep(
  boxes: readonly Box[],
  current: number | null,
  direction: 1 | -1,
): number | null {
  const first = boxes[0]
  if (first === undefined) return null
  const from = boxes.find((box) => box.id === current)
  if (from === undefined) return first.id
  // A tile belongs to another row when it starts below this one's foot, or ends above its head.
  const beyond = boxes.filter((box) =>
    direction === 1 ? box.top >= from.bottom : box.bottom <= from.top,
  )
  if (beyond.length === 0) return from.id
  const nearestRow =
    direction === 1
      ? Math.min(...beyond.map((box) => box.top))
      : Math.max(...beyond.map((box) => box.top))
  // Two groups on one row of the sheet can differ by a fraction of a pixel.
  const row = beyond.filter((box) => Math.abs(box.top - nearestRow) < SAME_ROW)
  return row.reduce((best, box) =>
    Math.abs(middle(box) - middle(from)) < Math.abs(middle(best) - middle(from)) ? box : best,
  ).id
}
