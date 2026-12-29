// W11 (mockup 261217-weight-sliders, A): the scoring weights' store and rules with the API faked.
// A slider that moves asks for one preview once it rests; Reset sets the defaults and saves
// nothing; Save writes and re-reads the roll; a refused save (422, 409, 404) or one with no
// answer says why and keeps the sliders where they are.
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Tuning, TuningResult, TuningState } from '@/api/types'
import * as copy from '@/lib/copy'
import { buildSections } from '@/lib/sections'
import {
  FLOOR_RANGE,
  PREVIEW_PAUSE_MS,
  WEIGHT_RANGE,
  analysisById,
  blurryCount,
  fraction,
  onStep,
  overlaySections,
  groupsWithAChoice,
  pickChanges,
  sameValues,
  suggestedToKeep,
  summary,
  valuesOf,
} from '@/lib/tuning'
import { OPEN_KEY, useTuningStore } from '@/stores/tuning'

import { group, shot } from './fixtures'

const fake = vi.hoisted(() => ({
  getTuning: vi.fn(),
  saveTuning: vi.fn(),
  previewTuning: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const SIGNALS = ['sharpness', 'exposure', 'subject_sharpness', 'closed_eyes']

const tuning = (weights: Record<string, number> = {}, floor = 0.05): Tuning => ({
  weights: { sharpness: 0.8, exposure: 0.2, subject_sharpness: 2.4, closed_eyes: 0.1, ...weights },
  blur_floor: floor,
  burst_gap_seconds: 2,
  similar_distance: 8,
  look_alike_similarity: 0.951,
})

const state = (stored: Tuning = tuning()): TuningState => ({
  tuning: stored,
  defaults: tuning(),
  signals: SIGNALS,
})

const answer = (values: Tuning, saved = false): TuningResult => ({
  tuning: values,
  saved,
  groups: [group(0, [shot(1), shot(2)], { pick_shot_id: 2 })],
  not_scored: [],
})

/** Settles every promise the store is waiting on. */
const flush = async (): Promise<void> => {
  for (let i = 0; i < 5; i += 1) await Promise.resolve()
}

async function ready(stored: Tuning = tuning()) {
  fake.getTuning.mockResolvedValue(state(stored))
  const store = useTuningStore()
  await store.load()
  store.setRoll(ROLL)
  return store
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.useFakeTimers()
  localStorage.clear()
  fake.getTuning.mockReset()
  fake.saveTuning.mockReset()
  fake.previewTuning.mockReset()
  fake.previewTuning.mockImplementation((values: Tuning) => Promise.resolve(answer(values)))
})

afterEach(() => {
  vi.useRealTimers()
})

describe('the weights store', () => {
  it('loads the saved values, the defaults and the signals, and asks for no preview', async () => {
    const store = await ready(tuning({ sharpness: 1.5 }))
    expect(store.signals).toEqual(SIGNALS)
    expect(store.saved?.weights.sharpness).toBe(1.5)
    expect(store.draft?.weights.sharpness).toBe(1.5)
    expect(store.defaults?.weights.sharpness).toBe(0.8)
    expect(store.changed).toBe(false)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS * 4)
    expect(fake.previewTuning).not.toHaveBeenCalled()
  })

  it('asks for one preview once the sliders rest, with the newest values', async () => {
    const store = await ready()
    store.setWeight('sharpness', 0.5)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS - 10)
    store.setWeight('sharpness', 0.3)
    store.setFloor(0.1)
    expect(store.previewing).toBe(true)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS - 10)
    expect(fake.previewTuning).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(20)
    expect(fake.previewTuning).toHaveBeenCalledTimes(1)
    const [values, roll] = fake.previewTuning.mock.calls[0]!
    expect(roll).toBe(ROLL)
    expect(values).toEqual({
      weights: { sharpness: 0.3, exposure: 0.2, subject_sharpness: 2.4, closed_eyes: 0.1 },
      blur_floor: 0.1,
    })
    await flush()
    expect(store.previewing).toBe(false)
    expect(store.preview?.values.weights.sharpness).toBe(0.3)
  })

  it('drops an older preview that answers after a newer one was asked for', async () => {
    let answerOld: (value: TuningResult) => void = () => {}
    fake.previewTuning.mockImplementationOnce(
      () => new Promise<TuningResult>((resolve) => (answerOld = resolve)),
    )
    const store = await ready()
    store.setWeight('sharpness', 0.5)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    store.setWeight('sharpness', 1)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    await flush()
    answerOld(answer(tuning({ sharpness: 0.5 })))
    await flush()
    expect(store.preview?.values.weights.sharpness).toBe(1)
  })

  it('keeps an older preview off the screen while a newer one waits for its pause', async () => {
    let answerOld: (value: TuningResult) => void = () => {}
    fake.previewTuning.mockImplementationOnce(
      () => new Promise<TuningResult>((resolve) => (answerOld = resolve)),
    )
    const store = await ready()
    store.setWeight('sharpness', 0.5)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    expect(fake.previewTuning).toHaveBeenCalledTimes(1)
    // The slider moves again: the newer request waits for its pause, and the older one,
    // already sent, answers meanwhile.
    store.setWeight('sharpness', 1)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS / 2)
    answerOld(answer(tuning({ sharpness: 0.5 })))
    await flush()
    expect(fake.previewTuning).toHaveBeenCalledTimes(1)
    expect(store.preview).toBeNull()
    expect(store.previewing).toBe(true)
    // Its pause over, the newer one is sent and shown.
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS / 2)
    await flush()
    expect(fake.previewTuning).toHaveBeenCalledTimes(2)
    expect(store.preview?.values.weights.sharpness).toBe(1)
    expect(store.previewing).toBe(false)
  })

  it('keeps an older failure off the screen while a newer preview waits for its pause', async () => {
    let failOld: (error: ApiError) => void = () => {}
    fake.previewTuning.mockImplementationOnce(
      () => new Promise<TuningResult>((_resolve, reject) => (failOld = reject)),
    )
    const store = await ready()
    store.setWeight('exposure', 1)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    store.setWeight('exposure', 1.5)
    failOld(new ApiError(500, 'internal_error', 'The catalogue is locked.'))
    await flush()
    expect(store.previewError).toBeNull()
    expect(store.previewing).toBe(true)
  })

  it('drops the preview when the sliders come back to the saved values', async () => {
    const store = await ready()
    store.setWeight('exposure', 1)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    await flush()
    expect(store.preview).not.toBeNull()
    store.setWeight('exposure', 0.2)
    expect(store.changed).toBe(false)
    expect(store.preview).toBeNull()
    expect(store.previewing).toBe(false)
  })

  it('asks for no preview while the panel shows no roll', async () => {
    const store = await ready()
    store.setRoll(null)
    store.setWeight('exposure', 1)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS * 2)
    expect(fake.previewTuning).not.toHaveBeenCalled()
  })

  it('shows a failed preview and puts the saved picks back', async () => {
    fake.previewTuning.mockRejectedValueOnce(
      new ApiError(500, 'internal_error', 'The catalogue is locked.'),
    )
    const store = await ready()
    store.setWeight('exposure', 1)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    await flush()
    expect(store.preview).toBeNull()
    expect(store.previewError?.code).toBe('internal_error')
    store.setWeight('exposure', 1.2)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    await flush()
    expect(store.previewError).toBeNull()
    expect(store.preview).not.toBeNull()
  })

  it('resets the sliders to the defaults and saves nothing', async () => {
    const store = await ready(tuning({ sharpness: 2, closed_eyes: 0 }, 0.2))
    expect(store.atDefaults).toBe(false)
    store.reset()
    expect(store.draft).toEqual(valuesOf(tuning(), SIGNALS))
    expect(store.saved?.weights.sharpness).toBe(2)
    expect(store.atDefaults).toBe(true)
    expect(store.changed).toBe(true)
    expect(fake.saveTuning).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    expect(fake.previewTuning).toHaveBeenCalledTimes(1)
  })

  it('saves the sliders with the roll, reads the roll again, then drops the preview', async () => {
    const store = await ready()
    store.setWeight('sharpness', 0)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    await flush()
    const written = tuning({ sharpness: 0 })
    fake.saveTuning.mockResolvedValue(answer(written, true))
    const order: string[] = []
    const reread = vi.fn(async () => {
      order.push(store.preview === null ? 'reread without preview' : 'reread with preview')
    })
    expect(await store.save(reread)).toBe(true)
    expect(fake.saveTuning).toHaveBeenCalledWith(
      { weights: { ...written.weights }, blur_floor: 0.05 },
      ROLL,
    )
    expect(order).toEqual(['reread with preview'])
    expect(store.preview).toBeNull()
    expect(store.saved?.weights.sharpness).toBe(0)
    expect(store.changed).toBe(false)
    expect(store.savedNote).toEqual({ roll: ROLL, groups: 1 })
    expect(store.saving).toBe(false)
    // A slider that moves again forgets the save's message.
    store.setWeight('exposure', 1)
    expect(store.savedNote).toBeNull()
  })

  it('a slider moved during a save: no Saved, and the moved values are previewed', async () => {
    const store = await ready()
    store.setWeight('sharpness', 0)
    await vi.advanceTimersByTimeAsync(PREVIEW_PAUSE_MS)
    await flush()
    let finish: (value: TuningResult) => void = () => {}
    fake.saveTuning.mockReturnValue(new Promise<TuningResult>((resolve) => (finish = resolve)))
    const reread = vi.fn(async () => {})
    const saving = store.save(reread)
    // The slider moves while the save is on its way.
    store.setWeight('exposure', 1)
    finish(answer(tuning({ sharpness: 0 }), true))
    expect(await saving).toBe(true)
    expect(reread).toHaveBeenCalledTimes(1)
    expect(store.saved?.weights.sharpness).toBe(0)
    expect(store.draft?.weights.exposure).toBe(1)
    expect(store.changed).toBe(true)
    expect(store.savedNote).toBeNull()
    expect(
      summary({
        saving: store.saving,
        saved: store.savedNote,
        changed: store.changed,
        previewing: store.previewing,
        preview: null,
      }).copy.heading,
    ).not.toBe('Saved')
    // The moved values are previewed against the newly saved ones.
    await vi.advanceTimersByTimeAsync(0)
    await flush()
    const [values] = fake.previewTuning.mock.calls.at(-1)!
    expect(values.weights).toMatchObject({ sharpness: 0, exposure: 1 })
    expect(store.preview?.values.weights.exposure).toBe(1)
    expect(store.previewing).toBe(false)
  })

  it('takes no second press while a save runs', async () => {
    const store = await ready()
    store.setWeight('sharpness', 0)
    let finish: (value: TuningResult) => void = () => {}
    fake.saveTuning.mockReturnValue(new Promise<TuningResult>((resolve) => (finish = resolve)))
    const first = store.save(async () => {})
    expect(store.saving).toBe(true)
    expect(await store.save(async () => {})).toBe(false)
    finish(answer(tuning({ sharpness: 0 }), true))
    expect(await first).toBe(true)
    expect(fake.saveTuning).toHaveBeenCalledTimes(1)
  })

  it.each([
    [new ApiError(422, 'invalid_request', 'weights.sharpness: -1 is below 0.'), 'invalid'],
    [new ApiError(409, 'roll_not_reviewable', 'It is approved.'), 'past_review'],
    [new ApiError(409, 'roll_not_analysed', 'It is ingested.'), 'not_analysed'],
    [new ApiError(404, 'unknown_roll', 'No roll named x.'), 'unknown_roll'],
    [new ApiError(500, 'internal_error', 'Something broke.'), 'other'],
  ] as const)('keeps the sliders after a refused save: %s', async (error, why) => {
    const store = await ready()
    store.setWeight('sharpness', 0)
    fake.saveTuning.mockRejectedValue(error)
    const reread = vi.fn(async () => {})
    expect(await store.save(reread)).toBe(false)
    expect(reread).not.toHaveBeenCalled()
    expect(store.saveFailure?.why).toBe(why)
    expect(store.draft?.weights.sharpness).toBe(0)
    expect(store.saved?.weights.sharpness).toBe(0.8)
    expect(store.changed).toBe(true)
    // The refused values are previewed again, so the sheet keeps showing them.
    await vi.advanceTimersByTimeAsync(0)
    expect(fake.previewTuning).toHaveBeenCalled()
    // A slider that moves forgets the failure.
    store.setWeight('sharpness', 0.1)
    expect(store.saveFailure).toBeNull()
  })

  it('reads the tuning after a save with no answer: written', async () => {
    const store = await ready()
    store.setWeight('sharpness', 0)
    fake.saveTuning.mockRejectedValue(new ApiError(0, 'timeout', 'No answer in 30 seconds.'))
    fake.getTuning.mockResolvedValue(state(tuning({ sharpness: 0 })))
    const reread = vi.fn(async () => {})
    expect(await store.save(reread)).toBe(true)
    expect(reread).toHaveBeenCalledTimes(1)
    expect(store.saveFailure).toBeNull()
    expect(store.savedNote).toEqual({ roll: ROLL, groups: null })
  })

  it('reads the tuning after a save with no answer: not written', async () => {
    const store = await ready()
    store.setWeight('sharpness', 0)
    fake.saveTuning.mockRejectedValue(new ApiError(0, 'unreachable', 'No answer.'))
    expect(await store.save(async () => {})).toBe(false)
    expect(store.saveFailure?.why).toBe('not_saved')
  })

  it('says the outcome is unknown when the read fails too', async () => {
    const store = await ready()
    store.setWeight('sharpness', 0)
    fake.saveTuning.mockRejectedValue(new ApiError(0, 'timeout', 'No answer.'))
    fake.getTuning.mockRejectedValue(new ApiError(0, 'unreachable', 'No answer.'))
    expect(await store.save(async () => {})).toBe(false)
    expect(store.saveFailure?.why).toBe('unknown')
  })

  it('keeps a load failure, and a retry loads', async () => {
    fake.getTuning.mockRejectedValueOnce(new ApiError(0, 'unreachable', 'No answer.'))
    const store = useTuningStore()
    await store.load()
    expect(store.status).toBe('failed')
    expect(store.loadError?.code).toBe('unreachable')
    fake.getTuning.mockResolvedValue(state())
    await store.load()
    expect(store.status).toBe('ready')
    expect(store.loadError).toBeNull()
  })

  it('remembers in this browser whether the panel is open', () => {
    const store = useTuningStore()
    expect(store.open).toBe(false)
    store.toggle()
    expect(localStorage.getItem(OPEN_KEY)).toBe('open')
    setActivePinia(createPinia())
    expect(useTuningStore().open).toBe(true)
  })
})

describe('the weights rules', () => {
  it('puts a value on its step with no float noise', () => {
    expect(onStep(0.35000000000000003, WEIGHT_RANGE)).toBe(0.35)
    expect(onStep(0.123, WEIGHT_RANGE)).toBe(0.1)
    expect(onStep(0.077, FLOOR_RANGE)).toBe(0.08)
    expect(onStep(-1, WEIGHT_RANGE)).toBe(0)
    expect(onStep(Number.NaN, WEIGHT_RANGE)).toBe(0)
    // A stored weight past the slider's end stays as it is.
    expect(onStep(4.5, WEIGHT_RANGE)).toBe(4.5)
  })

  it('runs every weight 0 to 3 and the floor 0 to 0.5', () => {
    expect([WEIGHT_RANGE.min, WEIGHT_RANGE.max]).toEqual([0, 3])
    expect([FLOOR_RANGE.min, FLOOR_RANGE.max]).toEqual([0, 0.5])
    expect(fraction(2.4, WEIGHT_RANGE)).toBeCloseTo(0.8)
    expect(fraction(9, WEIGHT_RANGE)).toBe(1)
  })

  it('compares values with every signal and the floor', () => {
    const one = valuesOf(tuning(), SIGNALS)
    expect(sameValues(one, valuesOf(tuning(), SIGNALS))).toBe(true)
    expect(sameValues(one, valuesOf(tuning({ closed_eyes: 0.15 }), SIGNALS))).toBe(false)
    expect(sameValues(one, valuesOf(tuning({}, 0.06), SIGNALS))).toBe(false)
  })

  it.each(['placement', 'subject_size', 'aesthetic', 'subject_prominence', 'depth'])(
    'counts the %s signal among the values',
    (key) => {
      const signals = [...SIGNALS, key]
      const one = valuesOf(tuning({ [key]: 0.2 }), signals)
      expect(sameValues(one, valuesOf(tuning({ [key]: 0.2 }), signals))).toBe(true)
      expect(sameValues(one, valuesOf(tuning({ [key]: 0.3 }), signals))).toBe(false)
    },
  )

  it('names the groups whose pick moves, by the shots’ numbers', () => {
    const a = [shot(1, { frame: 3 }), shot(2, { frame: 4 })]
    const b = [shot(5), shot(6)]
    const c = [shot(7), shot(8)]
    const current = [
      group(0, a, { id: 1, pick_shot_id: 1 }),
      group(1, b, { id: 2, pick_shot_id: 5 }),
      group(2, c, { id: 3, pick_shot_id: null }),
    ]
    const previewed = [
      group(0, a, { id: 1, pick_shot_id: 2 }),
      group(1, b, { id: 2, pick_shot_id: 5 }),
      group(2, c, { id: 3, pick_shot_id: 7 }),
    ]
    expect(pickChanges(current, previewed)).toEqual([
      { groupId: 1, name: 'Group 1', from: 3, to: 4 },
      { groupId: 3, name: 'Group 3', from: null, to: 7 },
    ])
    expect(copy.weights.move(3, 4)).toBe('The suggestion moves from shot 3 to shot 4')
    expect(copy.weights.move(null, 7)).toBe('Shot 7 becomes the suggestion')
    expect(copy.weights.move(7, null)).toBe('Shot 7 is no longer the suggestion')
  })

  it('leaves out a photo alone in its group, which shows no “Suggested” (call 195)', () => {
    const current = [
      group(0, [shot(1)], { id: 1, pick_shot_id: 1 }),
      group(1, [shot(2), shot(3)], { id: 2, pick_shot_id: 2 }),
    ]
    const previewed = [
      group(0, [shot(1)], { id: 1, pick_shot_id: null }),
      group(1, [shot(2), shot(3)], { id: 2, pick_shot_id: 3 }),
    ]
    expect(pickChanges(current, previewed).map((change) => change.groupId)).toEqual([2])
    expect(groupsWithAChoice(current)).toBe(1)
  })

  it('lays the preview over the sheet without moving a tile', () => {
    const analysed = (id: number, suggestion: 'pick' | 'none', rank: number) =>
      shot(id, {
        analysis: { ...shot(id).analysis!, suggestion, rank, reasons: rank > 1 ? ['Blurry'] : [] },
      })
    const sheet = [
      group(0, [analysed(1, 'pick', 1), analysed(2, 'none', 2)], { id: 9, pick_shot_id: 1 }),
    ]
    const preview = [
      group(0, [analysed(2, 'pick', 1), analysed(1, 'none', 2)], { id: 9, pick_shot_id: 2 }),
    ]
    const changes = pickChanges(sheet, preview)
    const sections = overlaySections(
      buildSections(sheet, []),
      analysisById({ groups: preview, not_scored: [] }),
      changes,
    )
    expect(sections[0]!.shots.map((each) => each.id)).toEqual([1, 2])
    expect(sections[0]!.shots.map((each) => each.analysis?.suggestion)).toEqual(['none', 'pick'])
    expect(sections[0]!.move).toBe('The suggestion moves from shot 1 to shot 2')
    expect(blurryCount({ groups: preview, not_scored: [] })).toBe(1)
    // The sheet's own shots are untouched.
    expect(sheet[0]!.shots[0]!.analysis?.suggestion).toBe('pick')
  })

  it('keeps the photos that the sliders on screen suggest, not the saved ones', () => {
    const analysed = (id: number, suggestion: 'pick' | 'none', keep = false) =>
      shot(id, {
        decision: keep ? 'keep' : 'undecided',
        analysis: { ...shot(id).analysis!, suggestion },
      })
    const shots = [analysed(1, 'pick'), analysed(2, 'none'), analysed(3, 'pick', true)]
    const preview = {
      groups: [
        group(0, [analysed(2, 'pick'), analysed(1, 'none')]),
        group(1, [analysed(3, 'pick')]),
      ],
      not_scored: [],
    }
    expect(suggestedToKeep(shots, null)).toEqual([1])
    // 3 is kept on the sheet, whatever the preview's own copy says.
    expect(suggestedToKeep(shots, preview)).toEqual([2])
  })

  it('words the panel’s message as a heading and a list', () => {
    const base = { saving: false, saved: null, changed: true, previewing: false, preview: null }
    expect(summary({ ...base, changed: false }).copy).toEqual(copy.weights.unchanged)
    expect(summary(base)).toEqual({ copy: copy.weights.checking, busy: true })
    const shown = summary({ ...base, preview: { changes: 12, total: 139, blurry: null } })
    expect(shown.copy.heading).toBe('Suggestions change in 12 of 139 groups')
    expect(shown.copy.items).toEqual([
      '127 groups keep their suggested photo.',
      'Your keeps stay as they are.',
    ])
    expect(shown.copy.closing).toBe('A suggestion is a hint. You decide each shot.')
    const blurry = summary({
      ...base,
      previewing: true,
      preview: { changes: 1, total: 2, blurry: { now: 12, was: 6, shots: 936 } },
    })
    expect(blurry.busy).toBe(true)
    expect(blurry.copy.items).toContain('1 group keeps its suggested photo.')
    expect(blurry.copy.items).toContain('Blurry photos: 12 of 936, was 6.')
    expect(summary({ ...base, preview: { changes: 0, total: 5, blurry: null } }).copy.heading).toBe(
      'No change to the suggestions',
    )
    expect(summary({ ...base, saving: true }).copy.heading).toBe('Saving the weights…')
    const saved = summary({ ...base, saved: { roll: ROLL, groups: 14 } }).copy
    expect(saved.heading).toBe('Saved')
    expect(saved.items).toContain(`14 groups on ${ROLL} were re-ranked.`)
    expect(saved.items).toContain('Your keeps did not change.')
  })

  it('says why a save failed, and that the tuning file is as it was', () => {
    expect(copy.weights.saveFailed('invalid', 'weights.sharpness: -1 is below 0.')).toEqual({
      failed: 'The weights weren’t saved.',
      items: ['The server turned down a value.', 'The tuning file is as it was.'],
      reason: 'weights.sharpness: -1 is below 0.',
    })
    expect(copy.weights.saveFailed('past_review', null).items[0]).toBe(
      'This roll is past review, so its ranking is fixed.',
    )
    expect(copy.weights.saveFailed('unknown', null).closing).toBe(
      'Save weights again: the same values write the same file.',
    )
  })
})
