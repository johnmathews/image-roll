// W11 (mockup 261217-weight-sliders, A): the scoring weights' panel, mounted with the API faked.
// One slider per signal the server lists, then the blur floor; a refused save shows why; Reset
// keeps focus in the panel.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Tuning } from '@/api/types'
import WeightsPanel from '@/components/WeightsPanel.vue'
import { useTuningStore } from '@/stores/tuning'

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

const tuning = (weights: Record<string, number> = {}): Tuning => ({
  weights: { sharpness: 0.8, exposure: 0.2, subject_sharpness: 2.4, closed_eyes: 0.1, ...weights },
  blur_floor: 0.05,
  burst_gap_seconds: 2,
  similar_distance: 8,
  look_alike_similarity: 0.951,
})

const mounted: { unmount: () => void }[] = []

async function panel(signals = ['sharpness', 'exposure', 'subject_sharpness', 'closed_eyes']) {
  fake.getTuning.mockResolvedValue({ tuning: tuning(), defaults: tuning(), signals })
  const store = useTuningStore()
  await store.load()
  store.setRoll(ROLL)
  const wrapper = mount(WeightsPanel, {
    props: { changes: [], total: 14, blurry: null, reread: async () => {} },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, store }
}

async function slide(
  wrapper: Awaited<ReturnType<typeof panel>>['wrapper'],
  id: string,
  value: string,
) {
  const input = wrapper.get<HTMLInputElement>(`#${id}`)
  input.element.value = value
  await input.trigger('input')
}

beforeEach(() => {
  setActivePinia(createPinia())
  fake.getTuning.mockReset()
  fake.saveTuning.mockReset()
  fake.previewTuning.mockReset()
  fake.previewTuning.mockImplementation((values: Tuning) =>
    Promise.resolve({ tuning: values, saved: false, groups: [], not_scored: [] }),
  )
})

afterEach(() => {
  while (mounted.length) mounted.pop()!.unmount()
})

describe('the weights panel', () => {
  it.each([
    ['placement', 'Subject placement', 'cut off by an edge lowest'],
    ['subject_size', 'Subject size', 'At 0 it scores nothing'],
    ['aesthetic', 'Aesthetic score', 'thin sample'],
    ['subject_prominence', 'Subject prominence', 'things that compete'],
    ['depth', 'Depth', 'near, middle and far'],
  ])('names the %s signal and says what moves it', async (key, name, hint) => {
    const { wrapper } = await panel(['sharpness', key])
    expect(wrapper.get(`label[for="weight-${key}"]`).text()).toBe(name)
    expect(wrapper.get(`#weight-${key}-hint`).text()).toContain(hint)
  })

  it('has one slider per signal, then the blur floor, each with its range and hint', async () => {
    const { wrapper } = await panel([
      'sharpness',
      'exposure',
      'subject_sharpness',
      'closed_eyes',
      'horizon',
    ])
    const sliders = wrapper.findAll<HTMLInputElement>('input[type="range"]')
    expect(sliders.map((each) => each.attributes('id'))).toEqual([
      'weight-sharpness',
      'weight-exposure',
      'weight-subject_sharpness',
      'weight-closed_eyes',
      'weight-horizon',
      'weight-blur-floor',
    ])
    expect(sliders[0]!.attributes()).toMatchObject({ min: '0', max: '3', step: '0.05' })
    expect(sliders[5]!.attributes()).toMatchObject({ min: '0', max: '0.5', step: '0.01' })
    expect(wrapper.get('label[for="weight-sharpness"]').text()).toBe('Sharpness, whole photo')
    // A signal with no words yet is named from its key.
    expect(wrapper.get('label[for="weight-horizon"]').text()).toBe('Horizon')
    expect(wrapper.get('#weight-sharpness-hint').text()).toContain('How crisp the whole photo')
    expect(
      wrapper.get('[data-weight="weight-subject_sharpness"] [data-part="weight-value"]').text(),
    ).toBe('2.40')
    expect(wrapper.get('legend').text()).toBe('Weight of each signal')
    expect(wrapper.get('[data-part="weights-message"] [data-part="heading"]').text()).toBe(
      'No change to the suggestions',
    )
    // Nothing to save and nothing to reset.
    expect(wrapper.get('#weights-save').attributes('disabled')).toBeDefined()
    expect(wrapper.get('#weights-reset').attributes('disabled')).toBeDefined()
  })

  it('shows the saved value beside a moved one, and says it to a screen reader', async () => {
    const { wrapper } = await panel()
    await slide(wrapper, 'weight-exposure', '0.45')
    expect(wrapper.get('[data-weight="weight-exposure"] [data-part="weight-value"]').text()).toBe(
      '0.45· was 0.20',
    )
    expect(wrapper.get('#weight-exposure').attributes('aria-valuetext')).toBe('0.45, was 0.20')
    expect(wrapper.get('#weights-save').attributes('disabled')).toBeUndefined()
  })

  it('shows why a save was refused with a 422, and keeps the sliders', async () => {
    const { wrapper } = await panel()
    await slide(wrapper, 'weight-sharpness', '0')
    fake.saveTuning.mockRejectedValue(
      new ApiError(422, 'invalid_request', 'weights.sharpness: 0 is not allowed.'),
    )
    await wrapper.get('#weights-save').trigger('click')
    await flushPromises()
    const error = wrapper.get('[data-part="error"]')
    expect(error.get('[data-part="heading"]').text()).toBe('The weights weren’t saved.')
    expect(error.findAll('[data-part="facts"] li').map((each) => each.text())).toEqual([
      'The server turned down a value.',
      'The tuning file is as it was.',
    ])
    expect(error.get('[data-part="reason"]').text()).toBe('weights.sharpness: 0 is not allowed.')
    expect(wrapper.get<HTMLInputElement>('#weight-sharpness').element.value).toBe('0')
  })

  it('shows why a save was refused with a 409 on a roll past review', async () => {
    const { wrapper } = await panel()
    await slide(wrapper, 'weight-sharpness', '1')
    fake.saveTuning.mockRejectedValue(
      new ApiError(409, 'roll_not_reviewable', 'Couldn’t re-rank the roll: it is approved.'),
    )
    await wrapper.get('#weights-save').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-part="error"] [data-part="facts"]').text()).toContain(
      'This roll is past review, so its ranking is fixed.',
    )
  })

  it('says Saved, and keeps focus in the panel when Save switches itself off', async () => {
    const { wrapper } = await panel()
    await slide(wrapper, 'weight-sharpness', '0')
    fake.saveTuning.mockResolvedValue({
      tuning: tuning({ sharpness: 0 }),
      saved: true,
      groups: new Array(14).fill(null),
      not_scored: [],
    })
    const save = wrapper.get<HTMLButtonElement>('#weights-save')
    save.element.focus()
    await save.trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-part="weights-message"] [data-part="heading"]').text()).toBe('Saved')
    expect(wrapper.get('[data-part="weights-message"]').text()).toContain(
      `14 groups on ${ROLL} were re-ranked.`,
    )
    expect(save.attributes('disabled')).toBeDefined()
    expect(document.activeElement?.id).toBe('weight-sharpness')
  })

  it('resets to the defaults, saves nothing, and keeps focus in the panel', async () => {
    fake.getTuning.mockResolvedValue({
      tuning: tuning({ closed_eyes: 1 }),
      defaults: tuning(),
      signals: ['sharpness', 'exposure', 'subject_sharpness', 'closed_eyes'],
    })
    const store = useTuningStore()
    await store.load()
    const wrapper = mount(WeightsPanel, {
      props: { changes: [], total: 14, blurry: null, reread: async () => {} },
      attachTo: document.body,
    })
    mounted.push(wrapper)
    await flushPromises()
    const reset = wrapper.get<HTMLButtonElement>('#weights-reset')
    reset.element.focus()
    await reset.trigger('click')
    await flushPromises()
    expect(store.draft?.weights.closed_eyes).toBe(0.1)
    expect(fake.saveTuning).not.toHaveBeenCalled()
    expect(reset.attributes('disabled')).toBeDefined()
    expect(document.activeElement?.id).toBe('weight-sharpness')
  })

  it('offers Retry weights when the weights did not load', async () => {
    fake.getTuning.mockRejectedValueOnce(new ApiError(0, 'unreachable', 'No answer.'))
    const store = useTuningStore()
    await store.load()
    const wrapper = mount(WeightsPanel, {
      props: { changes: [], total: 14, blurry: null, reread: async () => {} },
    })
    mounted.push(wrapper)
    expect(wrapper.get('[data-part="error"] [data-part="heading"]').text()).toBe(
      'The weights didn’t load.',
    )
    fake.getTuning.mockResolvedValue({
      tuning: tuning(),
      defaults: tuning(),
      signals: ['sharpness'],
    })
    await wrapper.get('[data-part="error"] button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('input[type="range"]')).toHaveLength(2)
  })
})
