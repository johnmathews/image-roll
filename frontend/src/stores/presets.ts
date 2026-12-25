/**
 * The last preset check, and the preset and photo of it on screen (docs/frontend.md §16).
 *
 * The page asks when it opens, when the reader comes back to it and when the button is pressed.
 * While a check runs it asks every 5 seconds, so a result shows soon after it is found. With
 * no check running it never asks by itself: the results lie on disks that sleep at night
 * (docs/runbook.md §2).
 *
 * The place on screen lives here, so a visit to a roll and back returns to the same photo.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'

import { api, asApiError, type ApiError } from '@/api/client'
import type { PresetCheck, PresetSliders } from '@/api/types'
import { firstPlace, hasResult, photoIn, type Place, samePlace } from '@/lib/presets'

/** How long to wait between two questions while a check runs, in milliseconds. */
export const CHECK_POLL_MS = 5_000

export const usePresetsStore = defineStore('presets', () => {
  const check = shallowRef<PresetCheck | null>(null)
  const status = ref<'loading' | 'ready' | 'failed'>('loading')
  const error = shallowRef<ApiError | null>(null)
  const place = ref<Place>({ preset: 0, photo: 0 })
  /**
   * What the button found, until the next press or visit. It is a line above the photo, so
   * going to another photo leaves it: "Next photo" would move from under a thumb.
   */
  const found = ref<'new' | 'none' | null>(null)
  const checking = ref(false)
  /** True when the reader came from the view that defines a preset: its button has the focus. */
  const fromDefine = ref(false)

  /** Whether the reader went to a preset or a photo. From then on the page never moves by itself. */
  let chosen = false
  let open = false
  let timer: ReturnType<typeof setTimeout> | undefined
  /** Bumped by every question and by stop, so only the newest answer counts. */
  let asked = 0

  const preset = computed(() => check.value?.presets[place.value.preset] ?? null)
  const photo = computed(() => preset.value?.photos[place.value.photo] ?? null)

  function schedule(): void {
    clearTimeout(timer)
    if (open && check.value?.running != null) timer = setTimeout(() => void load(), CHECK_POLL_MS)
  }

  /**
   * The same photo as before. While a check runs and nobody chose it, a preset with nothing to
   * see gives way to the first result, as soon as there is one.
   */
  function nextPlace(now: PresetCheck): Place {
    if (check.value === null) return firstPlace(now)
    const same = samePlace(check.value, place.value, now)
    if (chosen || now.running === null) return same
    const had = hasResult(check.value.presets[place.value.preset])
    if (had && hasResult(now.presets[same.preset])) return same
    const first = firstPlace(now)
    return hasResult(now.presets[first.preset]) ? first : same
  }

  /** Asks once. A failure keeps the results on screen and says that they may be old. */
  async function load(): Promise<void> {
    const mine = (asked += 1)
    clearTimeout(timer)
    try {
      const now = await api.getPresets()
      if (mine !== asked) return
      place.value = nextPlace(now)
      check.value = now
      error.value = null
      status.value = 'ready'
    } catch (failed) {
      if (mine !== asked) return
      error.value = asApiError(failed)
      status.value = 'failed'
    }
    schedule()
  }

  /**
   * The sliders a preset was saved with. An answer on its way may have left before that, so it
   * is dropped, and a running check is asked about again.
   */
  function setSliders(id: string, sliders: PresetSliders): void {
    if (check.value === null) return
    asked += 1
    const presets = check.value.presets.map((each) =>
      each.id === id ? { ...each, sliders } : each,
    )
    check.value = { ...check.value, presets }
    schedule()
  }

  /** What the check found. The sliders are the reader's own, and saving them is no result. */
  const results = (): string =>
    JSON.stringify(check.value, (name, value: unknown) => (name === 'sliders' ? undefined : value))

  /** The button's question, which says whether anything changed. */
  async function look(): Promise<void> {
    if (checking.value) return
    checking.value = true
    found.value = null
    const before = results()
    try {
      await load()
      if (error.value === null) {
        found.value = results() === before ? 'none' : 'new'
      }
    } finally {
      checking.value = false
    }
  }

  function start(): void {
    open = true
    found.value = null
    void load()
  }

  function stop(): void {
    open = false
    asked += 1
    clearTimeout(timer)
  }

  function toPreset(at: number): void {
    const next = check.value?.presets[at]
    if (!next) return
    chosen = true
    place.value = { preset: at, photo: photoIn(next, photo.value?.name) }
  }

  function toPhoto(at: number): void {
    if (!preset.value?.photos[at]) return
    chosen = true
    place.value = { ...place.value, photo: at }
  }

  return {
    check,
    status,
    error,
    place,
    found,
    checking,
    fromDefine,
    preset,
    photo,
    load,
    look,
    setSliders,
    start,
    stop,
    toPreset,
    toPhoto,
  }
})
