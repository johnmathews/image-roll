import { describe, expect, it } from 'vitest'

import { type Box, readingOrder, rowStep, step } from '@/lib/navigation'

import { demoRoll } from './fixtures'

const ids = (roll = demoRoll()): number[] =>
  readingOrder(roll.groups, roll.not_scored).map((shot) => shot.id)

describe('reading order', () => {
  it('runs through each group in turn, best first, and ends with the videos', () => {
    expect(ids()).toEqual([3, 4, 2, 7, 10, 11, 18, 38])
  })

  it('puts the photos of a roll that is not analysed yet before its videos', () => {
    const roll = demoRoll()
    const photos = roll.groups.flatMap((group) => group.shots)
    const [first, second] = roll.not_scored
    const mixed = [first!, ...photos, second!]
    expect(readingOrder([], mixed).map((shot) => shot.id)).toEqual([3, 4, 2, 7, 10, 11, 18, 38])
  })
})

describe('L and H', () => {
  const order = ids()

  it('moves to the next shot inside a group', () => {
    expect(step(order, 3, 1)).toBe(4)
  })

  it('moves from the last shot of a group to the first shot of the next', () => {
    expect(step(order, 2, 1)).toBe(7)
    expect(step(order, 7, 1)).toBe(10)
  })

  it('moves back from the first shot of a group to the last shot of the one before', () => {
    expect(step(order, 7, -1)).toBe(2)
    expect(step(order, 10, -1)).toBe(7)
  })

  it('moves from the last scored shot into the videos', () => {
    expect(step(order, 11, 1)).toBe(18)
  })

  it('stays on the first and the last shot at the ends', () => {
    expect(step(order, 3, -1)).toBe(3)
    expect(step(order, 38, 1)).toBe(38)
  })

  it('starts at the first shot when nothing has focus, or the focused shot is gone', () => {
    expect(step(order, null, 1)).toBe(3)
    expect(step(order, 999, -1)).toBe(3)
  })

  it('has nowhere to go on a roll with no shots', () => {
    expect(step([], null, 1)).toBeNull()
  })
})

describe('the up and down arrows', () => {
  // Two rows of a five-column sheet: a group of five, then a group of two and a group of one.
  const box = (id: number, column: number, row: number): Box => ({
    id,
    left: column * 100,
    right: column * 100 + 84,
    top: row * 200,
    bottom: row * 200 + 180,
  })
  const boxes = [
    box(1, 0, 0),
    box(2, 1, 0),
    box(3, 2, 0),
    box(4, 3, 0),
    box(5, 4, 0),
    box(6, 0, 1),
    box(7, 1, 1),
    box(8, 2, 1),
  ]

  it('moves down to the shot directly below', () => {
    expect(rowStep(boxes, 2, 1)).toBe(7)
  })

  it('moves up to the shot directly above', () => {
    expect(rowStep(boxes, 8, -1)).toBe(3)
  })

  it('moves to the nearest shot when the row below is shorter', () => {
    expect(rowStep(boxes, 5, 1)).toBe(8)
  })

  it('stays put on the top and the bottom row', () => {
    expect(rowStep(boxes, 2, -1)).toBe(2)
    expect(rowStep(boxes, 7, 1)).toBe(7)
  })

  it('starts at the first shot when nothing has focus', () => {
    expect(rowStep(boxes, null, 1)).toBe(1)
  })

  // Boxes side by side: a burst with two lines of heading beside a single with one, and captions of
  // different heights. The tiles of one row start up to a few lines apart (docs/frontend.md §5.2).
  const at = (id: number, left: number, top: number, width = 180): Box => ({
    id,
    left,
    right: left + width,
    top,
    bottom: top + width * (2 / 3) + 60,
  })
  const inBoxes = [
    at(1, 0, 40),
    at(2, 200, 40),
    at(3, 400, 40),
    at(4, 640, 22),
    at(5, 0, 300),
    at(6, 240, 282),
    at(7, 440, 282),
    at(8, 640, 318),
  ]
  it('goes by where the tiles are, in boxes of different height', () => {
    expect([1, 2, 3, 4].map((id) => rowStep(inBoxes, id, 1))).toEqual([5, 6, 7, 8])
    expect([5, 6, 7, 8].map((id) => rowStep(inBoxes, id, -1))).toEqual([1, 2, 3, 4])
  })
  it('never takes the tile beside it for a row of its own', () => {
    // 4 starts higher than 3, and is no row above it.
    expect(rowStep(inBoxes, 3, -1)).toBe(3)
    expect(rowStep(inBoxes, 6, 1)).toBe(6)
  })
  it('comes back where it was from a row as long, at each photo size', () => {
    for (const width of [150, 180, 220, 270, 330, 420]) {
      const sheet = Array.from({ length: 12 }, (_, index) =>
        at(index, (index % 4) * (width + 16), Math.floor(index / 4) * (width + 90), width),
      )
      for (const id of [0, 1, 2, 3]) {
        const below = rowStep(sheet, id, 1)
        expect(below).toBe(id + 4)
        expect(rowStep(sheet, below, -1)).toBe(id)
      }
    }
  })
})
