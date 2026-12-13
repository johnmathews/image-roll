/**
 * The card copies the server reports (docs/api.md §4.11), for the band at the top of every
 * screen (docs/frontend.md §11).
 *
 * While the shell is on screen the store asks `GET /api/progress` every few seconds, and counts
 * the time left down each second between two answers. Each answer replaces the count with the
 * server's own figure. A poll that fails changes nothing on screen: the band is a view of work
 * the server does, and the next poll tells the truth again.
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '@/api/client'
import type { ProgressRun } from '@/api/types'
import { analysingRolls, cardView, isActive } from '@/lib/card'

/**
 * How long to wait between two polls, in milliseconds. `active` while a run is under way or an
 * ingest waits for its analysis, so a step and the card's release show within 3 seconds.
 * `idle` otherwise, so a new card shows within 15 seconds.
 */
export const POLL_MS = { active: 3_000, idle: 15_000 } as const

/** Where the dismissed copies are remembered, for the browser tab's session. */
export const DISMISSED_KEY = 'image-roll-dismissed-runs'

const TICK_MS = 1_000

function remembered(): Set<string> {
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem(DISMISSED_KEY) ?? '[]')
    return new Set(Array.isArray(stored) ? stored.filter((id) => typeof id === 'string') : [])
  } catch {
    return new Set()
  }
}

export const useProgressStore = defineStore('progress', () => {
  const runs = ref<ProgressRun[]>([])
  const dismissed = ref<Set<string>>(remembered())
  /** When the last answer arrived, on the browser's steady clock. */
  const receivedAt = ref(0)
  /** The steady clock and the wall clock at the last tick. The count reads them. */
  const now = ref(0)
  const wall = ref(0)

  let running = false
  let pollTimer: ReturnType<typeof setTimeout> | undefined
  let tickTimer: ReturnType<typeof setInterval> | undefined
  /** Bumped by start and stop, so an answer from before a stop is dropped. */
  let generation = 0

  const view = computed(() => {
    const found = cardView(runs.value)
    return found === null || dismissed.value.has(found.runId) ? null : found
  })

  /** The whole seconds left now: the server's figure, less the seconds since it came. */
  const secondsLeft = computed<number | null>(() => {
    const shown = view.value
    if (shown === null || !('eta' in shown) || shown.eta === null) return null
    return Math.max(0, shown.eta - Math.floor((now.value - receivedAt.value) / 1000))
  })

  /** How long a stalled run's record has not changed, in whole minutes, never below 1. */
  const stalledMinutes = computed(() => {
    const shown = view.value
    if (shown === null || !('updatedAt' in shown)) return 1
    return Math.max(1, Math.floor((wall.value - Date.parse(shown.updatedAt)) / 60_000))
  })

  const analysing = computed(() => analysingRolls(runs.value))

  function tick(): void {
    now.value = performance.now()
    wall.value = Date.now()
  }

  function schedule(): void {
    clearTimeout(pollTimer)
    if (!running) return
    pollTimer = setTimeout(() => void poll(), isActive(runs.value) ? POLL_MS.active : POLL_MS.idle)
  }

  /** Asks the server once, then schedules the next poll at the pace the runs call for. */
  async function poll(): Promise<void> {
    const asked = generation
    clearTimeout(pollTimer)
    try {
      const answer = await api.getProgress()
      if (asked !== generation) return
      runs.value = answer
      tick()
      receivedAt.value = now.value
    } catch {
      // The band keeps its last state. A 401 has already sent the app to the login screen.
      if (asked !== generation) return
    }
    schedule()
  }

  function start(): void {
    if (running) return
    running = true
    generation += 1
    tick()
    tickTimer = setInterval(tick, TICK_MS)
    void poll()
  }

  function stop(): void {
    running = false
    generation += 1
    clearTimeout(pollTimer)
    clearInterval(tickTimer)
    pollTimer = undefined
    tickTimer = undefined
  }

  /** Takes a copy's band away, for this tab's session. */
  function dismiss(runId: string): void {
    dismissed.value = new Set([...dismissed.value, runId])
    try {
      sessionStorage.setItem(DISMISSED_KEY, JSON.stringify([...dismissed.value]))
    } catch {
      // A browser that keeps nothing still hides the band until the page is loaded again.
    }
  }

  return { runs, view, secondsLeft, stalledMinutes, analysing, start, stop, poll, dismiss }
})
