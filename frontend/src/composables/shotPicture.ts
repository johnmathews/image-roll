/**
 * The picture of a shot: with its edit on it when it has one (docs/api.md §4.5.1), else the plain
 * photo. This is the one place that says which address a tile, the detail and the large view show.
 *
 * The server makes an edited picture when it is first asked for, one at a time and in seconds, and
 * can hold the request meanwhile. A browser has six connections to one server, so a sheet of edited
 * photos asks for two at a time: a decision then never waits behind its pictures. The plain photo
 * stands in after a moment. A picture that is not made yet answers 503, which an `<img>` gives as an
 * error, and is asked for again for as long as the photo is in view, with longer waits between.
 */
import { type ComputedRef, computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import type { Shot } from '@/api/types'

/** How long to wait before the server is asked again. The last one repeats. */
export const WAITS_MS: readonly number[] = [3000, 6000, 10_000, 15_000]
/** A picture that was made before is there sooner than this, and nothing flashes. */
export const PATIENCE_MS = 300
/** So many requests of the sheet are on their way at a time. */
const AT_ONCE = 2

type Pictured = Pick<Shot, 'thumb_url' | 'preview_url' | 'edited_pictures'>

/** The addresses that gave their picture. Each is for one edit, so what it gives never changes. */
const there = new Set<string>()
const queue: (() => void)[] = []
let going = 0
function next(): void {
  while (going < AT_ONCE && queue.length > 0) {
    going += 1
    queue.shift()!()
  }
}

/** Asks beside the page, once it is this one's turn. The answer is a way to give it up. */
function fetchPicture(address: string, hurry: boolean, ended: (came: boolean) => void): () => void {
  const picture = new Image()
  let on = false
  const over = (): void => {
    picture.onload = picture.onerror = null
    if (!on) return
    on = false
    if (hurry) return
    going -= 1
    next()
  }
  const start = (): void => {
    on = true
    picture.onload = () => {
      over()
      ended(true)
    }
    picture.onerror = () => {
      over()
      ended(false)
    }
    picture.src = address
  }
  if (hurry) start()
  else {
    queue.push(start)
    next()
  }
  return () => {
    const at = queue.indexOf(start)
    if (at >= 0) queue.splice(at, 1)
    // An address of nothing ends the request, and gives its connection back.
    if (on) picture.src = ''
    over()
  }
}

export function useShotPicture(
  shot: () => Pictured | null,
  which: 'thumb_url' | 'preview_url',
  shows: {
    /** True while the plain photo is wanted: the composition overlay lies on that one. */
    plain?: () => boolean
    /** One of many: its picture waits its turn, and is asked for only while this is in view. */
    among?: () => HTMLElement | null
    /** The server makes its picture after those of the contact sheet: a search row's. */
    behind?: boolean
  } = {},
): {
  /** Null for a moment, while an edited picture that is mostly there is fetched. */
  src: ComputedRef<string | null>
  /** The picture did not load. True when that was the edited one, and the plain one takes over. */
  missed: () => boolean
} {
  const edited = computed(() =>
    shows.plain?.() ? null : (shot()?.edited_pictures?.[which] ?? null),
  )
  /** The edited picture that can be shown, and the one that the plain photo stands in for. */
  const came = ref<string | null>(null)
  const late = ref<string | null>(null)
  const inView = ref(shows.among === undefined)

  const src = computed(() => {
    const address = edited.value
    if (address !== null && came.value === address) return address
    return address === null || late.value === address ? (shot()?.[which] ?? null) : null
  })

  let giveUp = (): void => {}
  let timer: ReturnType<typeof setTimeout> | undefined
  let patience: ReturnType<typeof setTimeout> | undefined
  function stop(): void {
    clearTimeout(timer)
    clearTimeout(patience)
    giveUp()
    giveUp = () => {}
  }
  function ask(address: string, tries: number): void {
    const asked = shows.behind ? `${address}&behind=true` : address
    giveUp = fetchPicture(asked, shows.among === undefined, (itCame) => {
      clearTimeout(patience)
      if (itCame) {
        there.add(address)
        came.value = address
        return
      }
      late.value = address
      timer = setTimeout(() => ask(address, tries + 1), WAITS_MS[tries] ?? WAITS_MS.at(-1)!)
    })
  }
  function begin(): void {
    stop()
    const address = edited.value
    if (address === null || came.value === address) return
    if (there.has(address)) {
      came.value = address
      return
    }
    if (!inView.value) return
    if (late.value !== address) patience = setTimeout(() => (late.value = address), PATIENCE_MS)
    ask(address, 0)
  }
  watch([edited, inView], begin, { immediate: true, flush: 'sync' })

  function missed(): boolean {
    const address = came.value
    if (address === null || address !== edited.value) return false
    // It was there before, and is not in the browser's own store any more.
    there.delete(address)
    came.value = null
    late.value = address
    begin()
    return true
  }

  let watching: IntersectionObserver | null = null
  onMounted(() => {
    const element = shows.among?.()
    if (!element) return
    // jsdom has none, and lays nothing out either.
    if (typeof IntersectionObserver === 'undefined') {
      inView.value = true
      return
    }
    watching = new IntersectionObserver(
      (seen) => (inView.value = seen.at(-1)?.isIntersecting ?? false),
      // The second is for a list that scrolls by itself: the first is the page's alone.
      { rootMargin: '200px', scrollMargin: '200px' },
    )
    watching.observe(element)
  })
  onBeforeUnmount(() => {
    watching?.disconnect()
    stop()
  })

  return { src, missed }
}
