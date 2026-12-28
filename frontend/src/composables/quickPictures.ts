/**
 * Swaps quick versions for the exact pictures (docs/frontend.md §18.6, docs/api.md §4.25). A photo
 * whose RAW file is not ready shows its edits on the JPG, or none of them when it has a preset. The
 * sheet and the shot view ask the server where the pictures of those shots are now, until none waits
 * for its RAW file any more.
 *
 * The server says when to ask again. After its `null` nothing comes soon, and each question could keep
 * the disks awake, so the next one waits until other pictures on the page wait. A hidden
 * page asks nothing. The large view lies over both screens and shows the same shots.
 */
import { defineStore } from 'pinia'
import { computed, onBeforeUnmount, onMounted, shallowRef, watch } from 'vue'

import { api } from '@/api/client'
import type { Shot } from '@/api/types'
import { useSheetStore } from '@/stores/sheet'

/** The most shots that one question takes. */
export const MOST_AT_ONCE = 500
/** After a change on the page, so that a run of them asks once. */
export const AFTER_CHANGE_MS = 1000
/** After a question that failed, for so many in a row. */
export const AFTER_FAILURE_MS = 60_000
const FAILURES = 3

/** The pictures that no better one comes for soon. It holds on the next screen too. */
const useRestStore = defineStore('quickPictures', () => ({
  of: shallowRef<ReadonlySet<string>>(new Set()),
}))

/** A quick version, or "Edit not shown" for an edit with a preset. */
const waits = ({ edited_pictures: now }: Shot): boolean =>
  now?.quick === true || now?.problem?.code === 'raw_not_ready'

export function useQuickPictures(): void {
  const sheet = useSheetStore()
  const rest = useRestStore()

  const waiting = computed(() => (sheet.status === 'ready' ? sheet.all.filter(waits) : []))
  /** Which of them the page has, by their addresses. Each is of one edit of one shot. */
  const which = computed(() => waiting.value.map((shot) => shot.edited_pictures!.preview_url))
  const all = (among: ReadonlySet<string>): boolean =>
    which.value.every((address) => among.has(address))

  let timer: ReturnType<typeof setTimeout> | undefined
  /** Bumped as the page goes: what was asked before is no answer then. */
  let visit = 0
  let asking = false
  let failures = 0
  /** Those of the last question that wait still. */
  let known: ReadonlySet<string> = new Set()

  function next(wait: number): void {
    clearTimeout(timer)
    if (asking || document.hidden || all(rest.of)) return
    timer = setTimeout(() => void ask(), wait)
  }

  async function ask(): Promise<void> {
    const roll = sheet.name
    if (roll === null || which.value.length === 0) return
    const mine = visit
    const asked = new Map(waiting.value.map((shot) => [shot.id, shot.edited_pictures!.preview_url]))
    const ids = [...asked.keys()]
    const pauses: number[] = []
    known = new Set(which.value)
    asking = true
    let failed = false
    try {
      for (let at = 0; at < ids.length; at += MOST_AT_ONCE) {
        const now = await api.getEditedPictures(roll, ids.slice(at, at + MOST_AT_ONCE))
        if (mine !== visit || sheet.name !== roll) break
        if (now.ask_again_after !== null) pauses.push(now.ask_again_after)
        sheet.takeEditedPictures(asked, now.edited_pictures)
      }
    } catch {
      // The pictures stay, and say what they are.
      failed = true
    }
    if (mine !== visit) return
    asking = false
    failures = failed ? failures + 1 : 0
    if (failed) {
      if (failures < FAILURES) next(AFTER_FAILURE_MS)
      return
    }
    // What changed while the question was out is not in its answer.
    if (!all(known)) return next(AFTER_CHANGE_MS)
    if (pauses.length > 0) return next(Math.min(...pauses) * 1000)
    rest.of = new Set(which.value)
  }

  function onVisible(): void {
    if (document.hidden) clearTimeout(timer)
    else next(0)
  }

  watch(which, (now, before) => {
    // One that went leaves nothing new to ask about.
    if (all(known)) known = new Set(now)
    else {
      failures = 0
      next(before.length === 0 ? 0 : AFTER_CHANGE_MS)
    }
  })
  onMounted(() => {
    document.addEventListener('visibilitychange', onVisible)
    next(0)
  })
  onBeforeUnmount(() => {
    visit += 1
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', onVisible)
  })
}
