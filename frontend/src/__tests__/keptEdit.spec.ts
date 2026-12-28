// An edit that the tab kept for a reload, also one that an older version of the app wrote.
import { beforeEach, expect, it } from 'vitest'

import { NO_EDIT } from '@/lib/edit'
import { keepEdit, keptEdit } from '@/lib/keptEdit'

const DOCUMENT = { ...NO_EDIT, exposure: 3, straighten: -12 }

const leave = (document: object, from: object = NO_EDIT): void =>
  sessionStorage.setItem('image-roll-edit:3', JSON.stringify({ document, from, version: 'v1' }))
const without = (name: string, document: object): object =>
  Object.fromEntries(Object.entries(document).filter(([key]) => key !== name))

beforeEach(() => sessionStorage.clear())

it('gives back what was kept, with its turn', () => {
  const kept = { document: { ...DOCUMENT, turn: 3 }, from: NO_EDIT, version: null }
  keepEdit(3, kept)
  expect(keptEdit(3)).toEqual(kept)
})

it('takes an edit from before the turn was added for one of a photo that nobody turned', () => {
  leave(without('turn', DOCUMENT), without('turn', NO_EDIT))
  expect(keptEdit(3)).toEqual({ document: DOCUMENT, from: NO_EDIT, version: 'v1' })
})

it('takes nothing that is no edit', () => {
  for (const turn of [4, -1, 0.5, '1', null]) {
    leave({ ...DOCUMENT, turn })
    expect(keptEdit(3), String(turn)).toBeNull()
  }
  leave(without('ratio', DOCUMENT))
  expect(keptEdit(3)).toBeNull()
})
