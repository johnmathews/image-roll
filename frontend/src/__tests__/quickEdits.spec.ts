// R and A on the contact sheet, in the shot view and in the large view (docs/frontend.md §18.6,
// option 1B and 2A of brand/design-system/mockups/261228-turn-and-auto/): the queue of turns, what
// the toast says, what a refusal says, and how the photo is drawn meanwhile.
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, defineComponent, h } from 'vue'

import { ApiError } from '@/api/client'
import type { AutoExposureResult, EditResult, EditedPictures } from '@/api/types'
import RefusedDecisions from '@/components/RefusedDecisions.vue'
import ShotImage from '@/components/ShotImage.vue'
import ShotTile from '@/components/ShotTile.vue'
import { useEditShortcut } from '@/composables/openEdit'
import { useShotPicture } from '@/composables/shotPicture'
import { useOverlayStore } from '@/stores/overlay'
import { useSheetStore } from '@/stores/sheet'

import { edit, shotEdit } from './editFixtures'
import { demoRoll } from './fixtures'

const fake = vi.hoisted(() => ({
  getRoll: vi.fn(),
  setDecision: vi.fn(),
  undo: vi.fn(),
  turnPhoto: vi.fn(),
  setAutoExposure: vi.fn(),
  getOverlay: vi.fn(),
}))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))
vi.mock('vue-router', async (original) => ({
  ...(await original<typeof import('vue-router')>()),
  useRouter: () => ({ push: vi.fn() }),
}))

const ROLL = '2026-12-11_demo_01'
/** Shot 3 is the first of the roll, 4 the next one and 18 a video. */
const [PHOTO, NEXT, VIDEO] = [3, 4, 18]
const PLAIN = '/api/shots/3/preview?size=preview'

let run = 0
/** The picture of an edit, at an address that no other test has. */
const picture = (name: string, quick = false): EditedPictures => ({
  thumb_url: `/api/shots/3/preview?size=thumb&edit=${run}-${name}`,
  preview_url: `/api/shots/3/preview?size=preview&edit=${run}-${name}`,
  problem: null,
  ...(quick ? { quick } : {}),
})
const saved = (document: Parameters<typeof edit>[0], name: string, quick = false): EditResult => ({
  roll: ROLL,
  shot_id: PHOTO,
  action: `a-${name}`,
  edit: shotEdit({ version: name, document: edit(document) }),
  edited_pictures: picture(name, quick),
  undoable: 1,
})
const exposed = (exposure: number, changed = true): AutoExposureResult => ({
  ...saved({ exposure }, `e${exposure}`, true),
  action: changed ? 'a' : null,
  exposure,
  held_back: false,
  changed,
})

interface Call<T> {
  resolve: (value: T) => void
  reject: (error: unknown) => void
}
/** A call that the test answers by hand, each time it is made. */
function byHand<T>(call: ReturnType<typeof vi.fn>): Call<T>[] {
  const calls: Call<T>[] = []
  call.mockImplementation(
    () => new Promise<T>((resolve, reject) => calls.push({ resolve, reject })),
  )
  return calls
}
const busy = () => new ApiError(503, 'catalogue_busy', 'The catalogue is busy.')
const late = () => new ApiError(0, 'timeout', 'no answer in time')

const asked: HTMLImageElement[] = []
/** A picture that the test lets come or fail. It is a real element, for the page puts it in. */
function FakeImage(): HTMLImageElement {
  const image = document.createElement('img')
  let src = ''
  Object.defineProperty(image, 'src', {
    get: () => src,
    set: (to: string) => {
      src = to
      image.setAttribute('src', to)
      if (to !== '') asked.push(image)
    },
  })
  return image
}

async function opened() {
  const sheet = useSheetStore()
  await sheet.load(ROLL)
  return sheet
}

/** A photo as the shot view and the large view draw it, with the keys of both. */
function screen() {
  const sheet = useSheetStore()
  const overlays = useOverlayStore()
  const wrapper = mount(
    defineComponent({
      setup() {
        useEditShortcut()
        const shot = computed(() => sheet.focused)
        const { drawn } = useShotPicture(() => shot.value, 'preview_url', {
          plain: () => overlays.layer !== null,
          turns: () => shot.value && { id: shot.value.id, ...sheet.turnsOf(shot.value) },
        })
        return () => h(ShotImage, { picture: drawn.value, alt: '' })
      },
    }),
    { attachTo: document.body },
  )
  const img = () => wrapper.get('img')
  return {
    sheet,
    overlays,
    /** The address on screen and the quarters it is turned by. */
    drawn: () => [img().attributes('src'), Number(img().attributes('data-turned') ?? 0)],
    transform: () => (img().element as HTMLElement).style.transform,
  }
}
const press = async (key: string, its: KeyboardEventInit = {}): Promise<void> => {
  document.body.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...its }),
  )
  await flushPromises()
}

enableAutoUnmount(afterEach)
beforeEach(() => {
  run += 1
  setActivePinia(createPinia())
  vi.stubGlobal('Image', FakeImage)
  asked.length = 0
  for (const call of Object.values(fake)) call.mockReset()
  fake.getRoll.mockImplementation(async () => demoRoll())
  fake.getOverlay.mockResolvedValue(null)
})
afterEach(() => vi.unstubAllGlobals())

describe('the queue of turns', () => {
  it('sends every press, one after another, and stays on the shot', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const sheet = await opened()
    for (let i = 0; i < 3; i += 1) void sheet.turnPhoto()
    expect(sheet.toast).toMatchObject({ text: 'Turned DEMO0003 a quarter clockwise.', undo: true })
    expect(sheet.turnsOf(sheet.focused!)).toMatchObject({ drawn: 3, waiting: 3 })
    await flushPromises()
    expect(calls).toHaveLength(1)
    calls[0]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    expect(calls).toHaveLength(2)
    calls[1]!.resolve(saved({ turn: 2 }, 't2'))
    await flushPromises()
    calls[2]!.resolve(saved({ turn: 3 }, 't3'))
    await flushPromises()
    expect(fake.turnPhoto.mock.calls).toEqual([[PHOTO], [PHOTO], [PHOTO]])
    expect(sheet.turnsOf(sheet.focused!)).toEqual({ drawn: 3, waiting: 0, picture: 3 })
    expect(sheet.focusedId).toBe(PHOTO)
    expect(sheet.focused).toMatchObject({ edited: true, edited_pictures: picture('t3') })
  })

  it('undoes in its place: Z right after R waits for the turn', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    fake.undo.mockResolvedValue({
      roll: ROLL,
      action: 'a',
      restored: [],
      edit: { shot_id: PHOTO, edited: false, edited_pictures: null },
      counts: demoRoll().roll.counts,
      undoable: 0,
    })
    const sheet = await opened()
    void sheet.turnPhoto()
    void sheet.undo()
    await flushPromises()
    expect(fake.undo).not.toHaveBeenCalled()
    calls[0]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    expect(fake.undo).toHaveBeenCalledOnce()
    expect(sheet.focused).toMatchObject({ edited: false, edited_pictures: null })
  })

  it('shows the photo of an undone edit, also when Kept only hid it', async () => {
    fake.turnPhoto.mockResolvedValue(saved({ turn: 1 }, 't1'))
    fake.undo.mockResolvedValue({
      roll: ROLL,
      action: 'a',
      restored: [],
      edit: { shot_id: PHOTO, edited: false, edited_pictures: null },
      counts: demoRoll().roll.counts,
      undoable: 0,
    })
    const sheet = await opened()
    await sheet.turnPhoto()
    sheet.toggleKeptOnly()
    expect(sheet.focused).toBeNull()
    await sheet.undo()
    expect([sheet.keptOnly, sheet.focused?.id]).toEqual([false, PHOTO])
  })

  it('does not undo an older action when the turn before Z failed', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const sheet = await opened()
    void sheet.turnPhoto()
    void sheet.undo()
    await flushPromises()
    calls[0]!.reject(busy())
    await flushPromises()
    expect(fake.undo).not.toHaveBeenCalled()
  })

  it('puts the photo back when a press fails, says so, and sends the presses after it', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const sheet = await opened()
    void sheet.turnPhoto()
    void sheet.turnPhoto()
    await flushPromises()
    calls[0]!.reject(busy())
    await flushPromises()
    expect(sheet.turnsOf(sheet.focused!)).toMatchObject({ drawn: 1, waiting: 1 })
    calls[1]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    // The second press was saved. The first one still was not.
    expect(sheet.refusals).toMatchObject([
      { kind: 'turn', retryLabel: 'Retry turn', copy: { reason: 'The catalogue is busy.' } },
    ])
    expect(sheet.notes.get(PHOTO)).toEqual({ refused: 'turn' })
    expect(sheet.toast?.text).toBe('Turned DEMO0003 a quarter clockwise.')
  })

  it('counts the presses that failed as one message, and Retry sends them all', async () => {
    fake.turnPhoto.mockRejectedValue(busy())
    const sheet = await opened()
    await Promise.all([sheet.turnPhoto(), sheet.turnPhoto()])
    expect(sheet.toast).toBeNull()
    expect(sheet.refusals).toHaveLength(1)
    expect(sheet.refusals[0]!.copy.failed).toBe('2 turns of DEMO0003 weren’t saved.')
    expect(sheet.turnsOf(sheet.focused!)).toMatchObject({ drawn: 0, waiting: 0 })

    fake.turnPhoto.mockReset()
    fake.turnPhoto.mockResolvedValueOnce(saved({ turn: 1 }, 't1'))
    fake.turnPhoto.mockResolvedValueOnce(saved({ turn: 2 }, 't2'))
    await sheet.retryRefusal(sheet.refusals[0]!.id)
    expect(fake.turnPhoto).toHaveBeenCalledTimes(2)
    expect(sheet.refusals).toEqual([])
  })

  it('offers no second turn after one that got no answer, for it may be saved', async () => {
    fake.turnPhoto.mockRejectedValue(late())
    const sheet = await opened()
    await sheet.turnPhoto()
    expect(sheet.refusals[0]!.retryLabel).toBeNull()
    const words = mount(RefusedDecisions, { props: { refusals: sheet.refusals } })
    expect(words.find('[data-action="retry"]').exists()).toBe(false)
    expect(words.text()).toContain('It isn’t known whether the turn of DEMO0003 was saved.')
    // What the server holds is read again.
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
  })

  it('keeps a refused decision when a turn is saved, and a refused turn when a keep is', async () => {
    fake.setDecision.mockRejectedValueOnce(busy())
    const sheet = await opened()
    await sheet.decide('keep')
    fake.turnPhoto.mockResolvedValueOnce(saved({ turn: 1 }, 't1'))
    await sheet.turnPhoto()
    expect(sheet.refusals.map((each) => each.kind)).toEqual(['keep'])
    fake.turnPhoto.mockRejectedValueOnce(busy())
    await sheet.turnPhoto()
    expect(sheet.refusals.map((each) => each.kind)).toEqual(['turn', 'keep'])
    // A turn that is saved after it settles it.
    fake.turnPhoto.mockResolvedValueOnce(saved({ turn: 2 }, 't2'))
    await sheet.turnPhoto()
    expect(sheet.refusals.map((each) => each.kind)).toEqual(['keep'])
  })

  it('says of one failed turn among saved ones only what is so', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const sheet = await opened()
    for (let i = 0; i < 3; i += 1) void sheet.turnPhoto()
    await flushPromises()
    calls[0]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    calls[1]!.reject(busy())
    await flushPromises()
    calls[2]!.resolve(saved({ turn: 2 }, 't2'))
    await flushPromises()
    expect(sheet.refusals.map((each) => each.copy)).toEqual([
      {
        failed: 'The turn of DEMO0003 wasn’t saved.',
        items: ['DEMO0003 shows only the changes that were saved.'],
        reason: 'The catalogue is busy.',
      },
    ])
  })

  it('counts a turn whose answer comes after its roll was left', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const sheet = await opened()
    void sheet.turnPhoto()
    await flushPromises()
    const other = demoRoll()
    other.roll.name = 'other'
    fake.getRoll.mockResolvedValueOnce(other)
    await sheet.load('other')
    calls[0]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    const turned = demoRoll()
    Object.assign(
      turned.groups.flatMap((group) => group.shots).find(({ id }) => id === PHOTO)!,
      {
        edited: true,
        edited_pictures: picture('t1'),
      },
    )
    fake.getRoll.mockResolvedValueOnce(turned)
    await sheet.load(ROLL)
    // Nothing is on its way any more, so the photo is not held back from its new pictures.
    expect(sheet.turnsOf(sheet.shot(PHOTO)!).waiting).toBe(0)
  })

  it('reads the roll again once the turn of a kept photo is saved', async () => {
    const roll = demoRoll()
    roll.groups.flatMap((group) => group.shots).find(({ id }) => id === PHOTO)!.decision = 'keep'
    fake.getRoll.mockResolvedValue(roll)
    fake.turnPhoto.mockResolvedValue(saved({ turn: 1 }, 't1'))
    const sheet = await opened()
    await sheet.turnPhoto()
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
  })

  it('does nothing on a video or past review, and says why', async () => {
    const sheet = await opened()
    sheet.focus(VIDEO)
    await sheet.turnPhoto()
    await sheet.autoExposure()
    expect(sheet.toast).toMatchObject({ text: 'Videos aren’t edited.', undo: false })

    setActivePinia(createPinia())
    const past = demoRoll()
    past.roll.reviewable = false
    fake.getRoll.mockResolvedValue(past)
    const closed = await opened()
    await closed.turnPhoto()
    expect(closed.toast?.undo).toBe(false)
    expect(fake.turnPhoto).not.toHaveBeenCalled()
    expect(fake.setAutoExposure).not.toHaveBeenCalled()
  })

  it('says that a roll approved elsewhere takes no edit, with nothing to retry', async () => {
    fake.turnPhoto.mockRejectedValue(new ApiError(409, 'roll_not_reviewable', 'Approved.'))
    const sheet = await opened()
    await sheet.turnPhoto()
    expect(sheet.problem?.copy.failed).toBe('The edit wasn’t saved.')
    expect(sheet.refusals).toEqual([])
    expect(sheet.turnsOf(sheet.focused!)).toMatchObject({ drawn: 0, waiting: 0 })
  })

  it('keeps out a picture read elsewhere while a turn is on its way', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const sheet = await opened()
    void sheet.turnPhoto()
    await flushPromises()
    calls[0]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    void sheet.turnPhoto()
    await flushPromises()
    sheet.takePictures({ id: PHOTO, edited: true, edited_pictures: picture('t2') })
    expect(sheet.focused!.edited_pictures).toEqual(picture('t1'))
    // Nor the exact picture of a quick version, that was asked for before this turn.
    const asked = new Map([[PHOTO, picture('t1').preview_url]])
    sheet.takeEditedPictures(asked, { [PHOTO]: picture('exact') })
    expect(sheet.focused!.edited_pictures).toEqual(picture('t1'))
  })
})

describe('Z right behind a press that changes nothing', () => {
  const nothing = {
    roll: ROLL,
    action: null,
    decision: 'keep' as const,
    changed: [],
    unchanged: [PHOTO],
    counts: demoRoll().roll.counts,
    undoable: 1,
  }
  type Sheet = Awaited<ReturnType<typeof opened>>
  it.each<[string, () => void, (sheet: Sheet) => Promise<void>]>([
    [
      'an exposure that needs no change',
      () => fake.setAutoExposure.mockResolvedValue(exposed(13, false)),
      (sheet) => sheet.autoExposure(),
    ],
    [
      'a dark photo that is left dark',
      () => fake.setAutoExposure.mockResolvedValue({ ...exposed(0, false), held_back: true }),
      (sheet) => sheet.autoExposure(),
    ],
    [
      'a turn that saves nothing',
      () => fake.turnPhoto.mockResolvedValue({ ...saved({}, 't0'), action: null }),
      (sheet) => sheet.turnPhoto(),
    ],
  ])('undoes no older action: %s', async (_, answers, act) => {
    answers()
    const sheet = await opened()
    sheet.roll!.undoable = 1
    await Promise.all([act(sheet), sheet.undo(), sheet.undo()])
    expect(fake.undo).not.toHaveBeenCalled()
    expect(sheet.toast).toMatchObject({
      text: 'Nothing was undone, because the press before it changed nothing.',
      undo: false,
    })
    expect(sheet.focusedId).toBe(PHOTO)
    // The next press is a new one: it undoes the last action there is.
    await sheet.undo()
    expect(fake.undo).toHaveBeenCalledOnce()
  })

  it('undoes the change made in between', async () => {
    fake.setAutoExposure.mockResolvedValue(exposed(13, false))
    fake.setDecision.mockResolvedValue({ ...nothing, action: 'b', unchanged: [] })
    const sheet = await opened()
    await Promise.all([sheet.autoExposure(), sheet.decide('keep', [NEXT]), sheet.undo()])
    expect(fake.undo).toHaveBeenCalledOnce()
  })
})

describe('Auto exposure', () => {
  it('says the figure once the server has it, with Undo, and stays on the shot', async () => {
    const calls = byHand<AutoExposureResult>(fake.setAutoExposure)
    const sheet = await opened()
    void sheet.autoExposure()
    await flushPromises()
    expect(sheet.toast).toBeNull()
    calls[0]!.resolve(exposed(13))
    await flushPromises()
    expect(sheet.toast).toMatchObject({
      text: 'Set the exposure of DEMO0003 to +1.3 EV.',
      undo: true,
    })
    expect(sheet.focused).toMatchObject({ edited: true, edited_pictures: { quick: true } })
    expect(sheet.focusedId).toBe(PHOTO)
  })

  it('has no Undo when nothing was saved, and draws nothing anew', async () => {
    fake.setAutoExposure.mockResolvedValue(exposed(13, false))
    const sheet = await opened()
    await sheet.autoExposure()
    expect(sheet.toast).toMatchObject({
      text: 'The exposure of DEMO0003 needed no change.',
      undo: false,
    })
    expect(sheet.focused!.edited_pictures ?? null).toBeNull()
  })

  it('says why a dark photo is left dark, without Undo', async () => {
    fake.setAutoExposure.mockResolvedValue({ ...exposed(0, false), held_back: true })
    const sheet = await opened()
    await sheet.autoExposure()
    expect(sheet.toast).toMatchObject({
      text: 'DEMO0003 stays as it is: a lighter exposure would turn too much of it white.',
      undo: false,
    })
  })

  it.each([false, true])('says that an exposure of one’s own became 0 (%s)', async (held_back) => {
    fake.setAutoExposure.mockResolvedValue({ ...exposed(0), held_back })
    const sheet = await opened()
    await sheet.autoExposure()
    expect(sheet.toast).toMatchObject({
      text: 'Set the exposure of DEMO0003 to 0.0 EV.',
      undo: true,
    })
  })

  it('leaves the toast of a later change, whose Undo is its own', async () => {
    const calls = byHand<AutoExposureResult>(fake.setAutoExposure)
    fake.setDecision.mockResolvedValue({
      roll: ROLL,
      action: 'b',
      decision: 'keep',
      changed: [],
      unchanged: [],
      counts: demoRoll().roll.counts,
      undoable: 2,
    })
    const sheet = await opened()
    void sheet.autoExposure()
    void sheet.decide('keep', [NEXT])
    await flushPromises()
    calls[0]!.resolve(exposed(13))
    await flushPromises()
    expect(sheet.toast?.text).toBe('Kept DEMO0004.')
  })

  it('stays refused until it is set, and can be sent again also after no answer', async () => {
    fake.setAutoExposure.mockRejectedValueOnce(late())
    const sheet = await opened()
    await sheet.autoExposure()
    expect(sheet.refusals).toMatchObject([
      { kind: 'exposure', retryLabel: 'Retry auto exposure', shotIds: [PHOTO] },
    ])
    fake.setAutoExposure.mockResolvedValueOnce(exposed(13))
    sheet.move(1)
    await sheet.retryRefusal(sheet.refusals[0]!.id)
    expect(fake.setAutoExposure).toHaveBeenLastCalledWith(PHOTO)
    expect(sheet.refusals).toEqual([])
  })
})

describe('the keys', () => {
  it('act on R and A alone, and never with ⌘, Ctrl or Alt', async () => {
    fake.turnPhoto.mockResolvedValue(saved({ turn: 1 }, 't1'))
    fake.setAutoExposure.mockResolvedValue(exposed(13))
    const { sheet } = screen()
    await sheet.load(ROLL)
    for (const held of [{ metaKey: true }, { ctrlKey: true }, { altKey: true }]) {
      await press('r', held)
      await press('a', held)
    }
    expect(fake.turnPhoto).not.toHaveBeenCalled()
    expect(fake.setAutoExposure).not.toHaveBeenCalled()
    await press('r')
    expect(fake.turnPhoto).toHaveBeenCalledOnce()
    await press('a')
    expect(fake.setAutoExposure).toHaveBeenCalledOnce()
  })

  it('take the layer of the overlay away, which lies on the photo as it was taken', async () => {
    byHand<EditResult>(fake.turnPhoto)
    const { sheet, overlays, drawn } = screen()
    await sheet.load(ROLL)
    overlays.layer = 'thirds' as typeof overlays.layer
    await flushPromises()
    await press('r')
    expect(overlays.layer).toBeNull()
    expect(drawn()).toEqual([PLAIN, 1])
  })
})

describe('the photo while it is turned', () => {
  it('turns at the press, and gives way to the turned picture in one step', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const { sheet, drawn, transform } = screen()
    await sheet.load(ROLL)
    expect(drawn()).toEqual([PLAIN, 0])
    await press('r')
    expect(drawn()).toEqual([PLAIN, 1])
    expect(transform()).toContain('rotate(90deg)')
    calls[0]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    // Saved, and its picture is on its way: the photo stays turned.
    expect(drawn()).toEqual([PLAIN, 1])
    expect(asked.map((each) => each.src)).toEqual([picture('t1').preview_url])
    const before = document.querySelector('img')
    asked[0]!.dispatchEvent(new Event('load'))
    await flushPromises()
    expect(drawn()).toEqual([picture('t1').preview_url, 0])
    expect(transform()).toBe('')
    // The loaded picture itself: a new address would leave the browser to ask for it once more.
    expect(document.querySelector('img')).toBe(asked[0])
    expect(before!.isConnected).toBe(false)
    expect(document.querySelectorAll('img')).toHaveLength(1)
  })

  it('never draws a turn twice, whatever comes in between', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const { sheet, drawn } = screen()
    await sheet.load(ROLL)
    await press('r')
    await press('r')
    expect(drawn()).toEqual([PLAIN, 2])
    calls[0]!.resolve(saved({ turn: 1 }, 't1'))
    await flushPromises()
    asked[0]!.dispatchEvent(new Event('load'))
    await flushPromises()
    // The picture has the first turn, so only the second one is drawn on it.
    expect(drawn()).toEqual([picture('t1').preview_url, 1])
    await press('r')
    expect(drawn()).toEqual([picture('t1').preview_url, 2])
    calls[1]!.resolve(saved({ turn: 2 }, 't2'))
    await flushPromises()
    calls[2]!.resolve(saved({ turn: 3 }, 't3'))
    await flushPromises()
    expect(drawn()).toEqual([picture('t1').preview_url, 2])
    asked.at(-1)!.dispatchEvent(new Event('load'))
    await flushPromises()
    expect(drawn()).toEqual([picture('t3').preview_url, 0])
  })

  it('goes back when the turn is refused', async () => {
    const calls = byHand<EditResult>(fake.turnPhoto)
    const { sheet, drawn } = screen()
    await sheet.load(ROLL)
    await press('r')
    calls[0]!.reject(busy())
    await flushPromises()
    expect(drawn()).toEqual([PLAIN, 0])
  })

  it('never puts one shot’s picture or turn on the next one', async () => {
    byHand<EditResult>(fake.turnPhoto)
    const { sheet, drawn } = screen()
    await sheet.load(ROLL)
    await press('r')
    sheet.move(1)
    await flushPromises()
    expect(drawn()).toEqual(['/api/shots/4/preview?size=preview', 0])
    sheet.move(-1)
    await flushPromises()
    // Back before the answer: the photo as it was taken, and the turn that is on its way.
    expect(drawn()).toEqual([PLAIN, 1])
  })

  it('stands the photo in, turned as the edit has it, when its picture is not there', async () => {
    fake.turnPhoto.mockResolvedValue(saved({ turn: 1 }, 't1'))
    const { sheet, drawn } = screen()
    await sheet.load(ROLL)
    await press('r')
    sheet.move(1)
    await flushPromises()
    vi.useFakeTimers()
    sheet.move(-1)
    vi.advanceTimersByTime(1000)
    vi.useRealTimers()
    await flushPromises()
    expect(drawn()).toEqual([PLAIN, 1])
  })

  it('stands in as it was taken for an edit that can’t be shown, as the server’s picture is', async () => {
    const problem = { code: 'raw_not_ready' as const, message: 'Not ready.', hint: '' }
    const answer = saved({ turn: 1, preset: 'Warm evening' }, 't1')
    answer.edited_pictures = { ...picture('t1'), problem }
    fake.turnPhoto.mockResolvedValue(answer)
    const sheet = await opened()
    await sheet.turnPhoto()
    expect(sheet.turnsOf(sheet.focused!)).toEqual({ drawn: 1, waiting: 0, picture: 0 })
  })

  it('holds the photo at the swap from the quick version to the exact picture', async () => {
    fake.setAutoExposure.mockResolvedValue(exposed(13))
    const { sheet, drawn } = screen()
    await sheet.load(ROLL)
    await press('a')
    expect(drawn()).toEqual([PLAIN, 0])
    asked[0]!.dispatchEvent(new Event('load'))
    await flushPromises()
    const quick = picture('e13').preview_url
    expect(drawn()).toEqual([quick, 0])
    sheet.takeEditedPictures(new Map([[PHOTO, quick]]), { [PHOTO]: picture('exact') })
    await flushPromises()
    expect(drawn()).toEqual([quick, 0])
    asked.at(-1)!.dispatchEvent(new Event('load'))
    await flushPromises()
    expect(drawn()).toEqual([picture('exact').preview_url, 0])
  })
})

describe('the tile', () => {
  it('turns with the press, and says that the version is a quick one', async () => {
    byHand<EditResult>(fake.turnPhoto)
    const sheet = await opened()
    sheet.takeEdit(PHOTO, true, { ...saved({ exposure: 5 }, 'q', true) })
    const tile = mount(ShotTile, {
      props: { shot: sheet.shot(PHOTO)!, focused: true, ranked: 3 },
    })
    asked[0]!.dispatchEvent(new Event('load'))
    await flushPromises()
    expect(tile.get('[data-tag="edited"]').text()).toBe('Quick version')
    expect(tile.get('article').attributes('aria-label')).toMatch(/, edited, quick version/)
    void sheet.turnPhoto()
    await flushPromises()
    expect(tile.get('img').attributes('data-turned')).toBe('1')
  })
})
