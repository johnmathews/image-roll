/**
 * Swaps quick versions for the exact pictures (docs/frontend.md §18.6, docs/api.md §4.25). A photo
 * whose RAW file is not ready shows its edits on the JPG. The sheet and the shot view ask the server
 * where the pictures of those shots are now, until none is quick any more.
 *
 * The server says when to ask again. After its `null` nothing comes soon, and each question could keep
 * the disks awake, so the next one waits until the quick versions on the page are other ones. A hidden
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

/** The quick versions that no exact picture comes for soon. It holds on the next screen too. */
const useRestStore = defineStore('quickPictures', () => ({
  of: shallowRef<ReadonlySet<string>>(new Set()),
}))

const isQuick = (shot: Shot): boolean => shot.edited_pictures?.quick === true

export function useQuickPictures(): void {
  const sheet = useSheetStore()
  const rest = useRestStore()

  const quick = computed(() => (sheet.status === 'ready' ? sheet.all.filter(isQuick) : []))
  /** Which quick versions the page has, by their addresses. Each is of one edit of one shot. */
  const which = computed(() => quick.value.map((shot) => shot.edited_pictures!.preview_url))
  const all = (among: ReadonlySet<string>): boolean =>
    which.value.every((address) => among.has(address))

  let timer: ReturnType<typeof setTimeout> | undefined
  /** Bumped as the page goes: what was asked before is no answer then. */
  let visit = 0
  let asking = false
  let failures = 0
  /** Those of the last question that are quick still. */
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
    const asked = new Map(quick.value.map((shot) => [shot.id, shot.edited_pictures!.preview_url]))
    const ids = [...asked.keys()]
    const waits: number[] = []
    known = new Set(which.value)
    asking = true
    let failed = false
    try {
      for (let at = 0; at < ids.length; at += MOST_AT_ONCE) {
        const now = await api.getEditedPictures(roll, ids.slice(at, at + MOST_AT_ONCE))
        if (mine !== visit || sheet.name !== roll) break
        if (now.ask_again_after !== null) waits.push(now.ask_again_after)
        sheet.takeEditedPictures(asked, now.edited_pictures)
      }
    } catch {
      // The quick versions stay, and say what they are.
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
    if (waits.length > 0) return next(Math.min(...waits) * 1000)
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
