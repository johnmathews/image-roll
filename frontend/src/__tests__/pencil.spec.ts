// @vitest-environment node
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import * as pencil from '@/lib/pencil'
import { pencilCross, pencilLoop, pencilSeed } from '@/lib/pencil'

interface Bundle {
  pencilLoop: (seed: number) => string[]
  pencilCross: (seed: number) => string[]
}

/** The design system's own generator, run as it is written. */
function designSystemBundle(): Bundle {
  const source = readFileSync(
    fileURLToPath(
      new URL('../../../brand/design-system/project/components/bundle.js', import.meta.url),
    ),
    'utf8',
  )
  const fakeWindow: { ImageRoll?: Bundle } = {}
  new Function('window', source)(fakeWindow)
  if (!fakeWindow.ImageRoll) throw new Error('bundle.js did not define window.ImageRoll')
  return fakeWindow.ImageRoll
}

describe('the pencil mark', () => {
  const bundle = designSystemBundle()
  // Every number a roll of 600 shots can print, and a few seeds far outside it.
  const shotNumbers = [...Array.from({ length: 600 }, (_, index) => index + 1), 4127, 99_999]

  it('draws the same loop as the design system for every shot number', () => {
    for (const number of shotNumbers) {
      expect(pencilLoop(pencilSeed(number)), `shot ${number}`).toEqual(
        bundle.pencilLoop(number * 97),
      )
    }
  })

  it('draws the same cross as the design system for every shot number', () => {
    for (const number of shotNumbers) {
      expect(pencilCross(pencilSeed(number)), `shot ${number}`).toEqual(
        bundle.pencilCross(number * 97),
      )
    }
    expect(pencilCross(2134)).toHaveLength(2)
  })

  it('has a loop, a cross and no other mark, here and in the design system', () => {
    expect(
      Object.keys(pencil).filter((name) => /^pencil[A-Z]/.test(name) && name !== 'pencilSeed'),
    ).toEqual(['pencilLoop', 'pencilCross'])
    expect(Object.keys(bundle).filter((name) => /^pencil/.test(name))).toEqual([
      'pencilLoop',
      'pencilCross',
    ])
  })

  it('takes the number under the photo times 97 as the seed', () => {
    expect(pencilSeed(22)).toBe(2134)
  })

  it('draws one path for a loop, the same on every call', () => {
    expect(pencilLoop(2134)).toHaveLength(1)
    expect(pencilLoop(2134)).toEqual(pencilLoop(2134))
    expect(pencilLoop(2134)).not.toEqual(pencilLoop(2231))
  })
})
