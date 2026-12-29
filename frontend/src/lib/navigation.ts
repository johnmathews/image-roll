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
 * L and H: the next or the previous shot in reading order, across groups. It stops at both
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

const middle = (box: Box): number => (box.left + box.right) / 2

/**
 * The up and down arrows: the shot in the nearest row above or below whose middle is closest
 * to this one's. On the top or the bottom row focus stays where it is.
 *
 * Boxes side by side have headers and captions of different heights, so the tiles of one row start
 * at different heights. Two tiles are on one row when their tops are within half a tile of each other,
 * and the nearest row is every tile within half a tile of the nearest one. As near to the middle, the
 * tile that starts nearest wins.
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
  const apart = Math.min(...boxes.map((box) => box.bottom - box.top)) / 2
  const away = (box: Box): number => (box.top - from.top) * direction
  const beyond = boxes.filter((box) => away(box) > apart)
  if (beyond.length === 0) return from.id
  const nearest = Math.min(...beyond.map(away))
  // Whole pixels: columns that are the same can differ by a fraction of one.
  const aside = (box: Box): number => Math.round(Math.abs(middle(box) - middle(from)))
  return beyond
    .filter((box) => away(box) - nearest <= apart)
    .reduce((best, box) =>
      aside(box) < aside(best) || (aside(box) === aside(best) && away(box) < away(best))
        ? box
        : best,
    ).id
}
