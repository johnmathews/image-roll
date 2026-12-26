/**
 * Follows the finished photos of the roll on screen while the server makes them, and asks it to try
 * the failed ones again (docs/frontend.md §12.1, docs/api.md §4.22).
 *
 * It asks only while the server can get further with nobody's help: while a photo is being made or
 * waits, and, slowly, once a failed one is to be tried again. In the quiet hours it does not ask at
 * all, for a question wakes the disks: `waits_until` says when they end, and the next question is
 * after that. A tab in the background asks nothing either. The roll is read again when the reader
 * comes back to it.
 */
import { type Ref, computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { api, asApiError, isTimeout } from '@/api/client'
import type { FinishedPhotos } from '@/api/types'
import * as copy from '@/lib/copy'
import type { ErrorCopy } from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { awakeFrom } from '@/lib/quietHours'
import { useRollsStore } from '@/stores/rolls'
import { useSheetStore } from '@/stores/sheet'

/** A timer holds no more than 24 days. */
const LONGEST_MS = 24 * 3_600_000

/** How long to wait between two questions, in milliseconds. One photo takes a minute or more. */
export const POLL_MS = { making: 5_000, waiting: 20_000, failed: 60_000 } as const

/**
 * When the server is asked again, after an answer that came at `now`. Null when nothing changes by
 * itself. A failed photo is asked about a minute after the server tries it, and each minute from
 * then on.
 */
export function nextQuestion(photos: FinishedPhotos | null, now: number): number | null {
  if (photos === null) return null
  const awake = awakeFrom(photos.waits_until, now) ?? now
  if (copy.toCome(photos) > 0) {
    return Math.max(awake, now + (photos.making > 0 ? POLL_MS.making : POLL_MS.waiting))
  }
  const again = photos.failures.flatMap(({ next_try_at: at }) =>
    at === null ? [] : [Date.parse(at)],
  )
  if (again.length === 0) return null
  return Math.max(awake, now + POLL_MS.failed, Math.min(...again) + POLL_MS.failed)
}

export interface FollowedPhotos {
  photos: Ref<FinishedPhotos | null>
  /** True once the server has no such roll in its list any more. */
  left: Ref<boolean>
  /** What a screen reader hears, once, when the last photo has arrived. */
  said: Ref<string>
  retrying: Ref<boolean>
  /** Why the last press of "Try again" did nothing. */
  failure: Ref<ErrorCopy | null>
  retry: () => Promise<void>
}

export function useFinishedPhotos(): FollowedPhotos {
  const sheet = useSheetStore()
  const rolls = useRollsStore()

  const photos = computed(() => sheet.roll?.finished_photos ?? null)
  const left = ref(false)
  const said = ref('')
  const retrying = ref(false)
  const failure = ref<ErrorCopy | null>(null)

  let timer: ReturnType<typeof setTimeout> | undefined
  /** Bumped when the view goes or another roll comes: an answer from before is dropped. */
  let visit = 0
  let gone = false
  let asking = false
  /** When to ask next, by the clock on the wall. */
  let due: number | null = null

  /** The server answered, or did not: sets the next question. */
  function schedule(): void {
    due = nextQuestion(photos.value, Date.now())
    start()
  }
  function start(): void {
    clearTimeout(timer)
    if (gone || left.value || asking || retrying.value || document.hidden || due === null) return
    timer = setTimeout(onTime, Math.min(due - Date.now(), LONGEST_MS))
  }
  /** A timer runs early or late when the computer slept, so the clock on the wall decides. */
  function onTime(): void {
    if (due !== null && Date.now() < due) start()
    else void ask()
  }

  async function ask(): Promise<void> {
    const { roll } = sheet
    if (roll === null || asking || retrying.value) return
    clearTimeout(timer)
    const mine = visit
    asking = true
    try {
      const now = (await api.listRolls()).find((each) => each.name === roll.name)
      // The screen was read again meanwhile, or another roll is open: that is newer.
      if (mine !== visit || sheet.roll !== roll) return
      if (now === undefined) left.value = true
      else if (now.state === roll.state) sheet.takeProgress(now)
      else {
        // Closed, say: what became of each shot is in the roll itself.
        sheet.takeProgress({})
        await Promise.all([sheet.refresh(), rolls.load()])
      }
    } catch {
      // What is on screen stands, and the next answer tells the truth again.
    } finally {
      asking = false
      schedule()
    }
  }

  async function retry(): Promise<void> {
    const name = sheet.roll?.name
    if (name === undefined || retrying.value) return
    const mine = visit
    retrying.value = true
    failure.value = null
    clearTimeout(timer)
    let unknown = false
    try {
      const answer = await api.retryFinishedPhotos(name)
      if (mine !== visit) return
      sheet.takeProgress({ finished_photos: answer.finished_photos })
      sheet.say(copy.finished.retried(answer.retried), false)
    } catch (thrown) {
      if (mine !== visit) return
      const error = asApiError(thrown)
      const reason = serverSays(error)
      unknown = isTimeout(error)
      failure.value = copy.finished.notRetried(
        unknown ? 'late' : reason === null ? 'silent' : { serverSays: reason },
      )
    } finally {
      if (mine === visit) {
        retrying.value = false
        if (unknown) void ask()
        else schedule()
      }
    }
  }

  // Each answer, each read of the roll and each new roll sets the next question.
  watch(photos, (now, before) => {
    if (now && before && copy.toCome(before) > 0 && copy.toCome(now) === 0 && now.failed === 0) {
      said.value = copy.finished.allThere(now.in_immich)
    }
    if (now === null || now.failed === 0) failure.value = null
    schedule()
  })
  watch(
    () => sheet.name,
    () => {
      visit += 1
      left.value = false
      said.value = ''
      retrying.value = false
    },
  )

  /** Back in this tab: a failed photo may have been tried again since, and others made. */
  function onVisible(): void {
    if (document.hidden) return clearTimeout(timer)
    if (due === null || left.value) return
    if (photos.value?.waits_until) onTime()
    else void ask()
  }

  onMounted(() => {
    document.addEventListener('visibilitychange', onVisible)
    void nextTick(schedule)
  })
  onBeforeUnmount(() => {
    gone = true
    visit += 1
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', onVisible)
  })

  return { photos, left, said, retrying, failure, retry }
}
