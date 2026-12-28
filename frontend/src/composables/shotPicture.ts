/**
 * The picture of a shot: with its edit on it when it has one (docs/api.md §4.5.1), else the plain
 * photo. This is the one place that says which address a tile, the detail and the large view show.
 *
 * The server makes an edited picture when it is first asked for, one at a time and in seconds, and
 * can hold the request meanwhile. A browser has six connections to one server, so a sheet of edited
 * photos asks for two at a time: a decision then never waits behind its pictures. The plain photo
 * stands in after a moment. A picture that is not made yet answers 503, which an `<img>` gives as an
 * error, and is asked for again for as long as the photo is in view, with longer waits between.
 *
 * When the picture of a shot becomes another one, the picture on screen stays until the next one has
 * loaded, so nothing flashes. R turns the photo at the press: the picture on screen is drawn turned by
 * what it lacks, and gives way to the server's turned one in the same frame as that turn ends.
 */
import {
  type CSSProperties,
  type ComputedRef,
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from 'vue'

import type { Shot } from '@/api/types'
import type { PhotoTurns } from '@/stores/sheet'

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
function fetchPicture(
  address: string,
  hurry: boolean,
  ended: (came: boolean, picture: HTMLImageElement) => void,
): () => void {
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
      ended(true, picture)
    }
    picture.onerror = () => {
      over()
      ended(false, picture)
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

/**
 * The pictures that were fetched last. While the page holds one, the browser has it at hand, and an
 * `<img>` that gets its address shows it in the same frame. A picture and its turn then change as one.
 */
const held = new Map<string, HTMLImageElement>()
const HELD = 40
function hold(address: string, picture: HTMLImageElement): void {
  held.delete(address)
  held.set(address, picture)
  if (held.size > HELD) held.delete(held.keys().next().value!)
}

const within4 = (quarters: number): number => ((quarters % 4) + 4) % 4

/**
 * A picture turned by so many quarters in its box of 3:2. Lying on its side it gets a box of 2:3 that
 * is as wide as the first is high, so it is fitted whole as the server's own turned picture will be.
 */
function turnedStyle(quarters: number): CSSProperties | undefined {
  if (quarters === 0) return undefined
  const side = quarters % 2 === 1
  return {
    position: 'absolute',
    inset: 'auto',
    top: '50%',
    left: '50%',
    width: side ? `${200 / 3}%` : '100%',
    height: side ? '150%' : '100%',
    maxWidth: 'none',
    transform: `translate(-50%, -50%) rotate(${quarters * 90}deg)`,
  }
}

export interface ShotPicture {
  /** Null for a moment, while the first picture of a shot is fetched. */
  src: ComputedRef<string | null>
  /** What the `<img>` gets: the address, and the turn that the picture lacks. */
  image: ComputedRef<{
    src: string | undefined
    decoding: 'async' | 'sync'
    style: CSSProperties | undefined
    'data-turned': number | undefined
  }>
  /** The picture did not load. True when that was the edited one, and the plain one takes over. */
  missed: () => boolean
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
    /**
     * Which shot it is and how its photo is turned. The picture on screen then stays, turned as it
     * should be, until the next one of the same shot is there. Without it nothing stays.
     */
    turns?: () => ({ id: number } & PhotoTurns) | null
  } = {},
): ShotPicture {
  const taken = computed(() => shot()?.[which] ?? null)
  const plain = computed(() => shows.plain?.() ?? false)
  const edited = computed(() => (plain.value ? null : (shot()?.edited_pictures?.[which] ?? null)))
  const wanted = computed(() => edited.value ?? taken.value)
  const of = computed(() => shows.turns?.()?.id ?? null)

  /**
   * The picture on screen, and the quarters it is turned by at no press of R. Each press is one more,
   * so it follows every press by itself.
   */
  const shown = shallowRef<{ address: string; from: number } | null>(null)
  /** True once a picture took the place of another one. */
  const swapped = ref(false)
  const inView = ref(shows.among === undefined)

  const quarters = computed(() =>
    shown.value === null || plain.value
      ? 0
      : within4(shown.value.from + (shows.turns?.()?.drawn ?? 0)),
  )
  const src = computed(() => shown.value?.address ?? null)
  const image = computed(() => ({
    src: src.value ?? undefined,
    // Else the browser may paint the new turn a moment before the new picture.
    decoding: swapped.value ? ('sync' as const) : ('async' as const),
    style: turnedStyle(quarters.value),
    'data-turned': quarters.value || undefined,
  }))

  /** Shows the picture that the server has now: it lacks only the turns that are on their way. */
  function show(address: string): void {
    const { drawn = 0, waiting = 0 } = shows.turns?.() ?? {}
    if (shown.value !== null && shown.value.address !== address) swapped.value = true
    shown.value = { address, from: waiting - drawn }
  }
  /** The photo as it was taken stands in for the edited one, turned as far as that is known. */
  function standIn(): void {
    const address = taken.value
    const { drawn = 0, waiting = 0, picture = null } = shows.turns?.() ?? {}
    shown.value = address === null ? null : { address, from: (picture ?? 0) + waiting - drawn }
  }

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
    giveUp = fetchPicture(asked, shows.among === undefined, (came, picture) => {
      clearTimeout(patience)
      if (came) {
        there.add(address)
        hold(address, picture)
        return show(address)
      }
      // One of the photo as it was taken: the `<img>` tries it itself, and says so when it fails.
      if (edited.value === null) return show(address)
      if (shown.value === null) standIn()
      timer = setTimeout(() => ask(address, tries + 1), WAITS_MS[tries] ?? WAITS_MS.at(-1)!)
    })
  }
  function begin(): void {
    stop()
    const address = wanted.value
    if (address === null) {
      shown.value = null
      return
    }
    // The first picture of a photo without edits needs no fetching beside the page.
    if (edited.value === null && (shown.value === null || plain.value)) return show(address)
    if (shown.value?.address === address) return show(address)
    if (there.has(address) && (shown.value === null || held.has(address))) return show(address)
    if (!inView.value) return
    if (shown.value === null) patience = setTimeout(standIn, PATIENCE_MS)
    ask(address, 0)
  }
  watch(
    [wanted, of, plain, inView],
    (_, [, before, wasPlain]) => {
      // Another shot's picture never stays, and neither does one that lay under the overlay.
      if (of.value === null || of.value !== before || wasPlain) {
        shown.value = null
        swapped.value = false
      }
      begin()
    },
    { immediate: true, flush: 'sync' },
  )

  function missed(): boolean {
    const now = shown.value
    if (now === null || now.address === taken.value) return false
    // It was there before, and is not in the browser's own store any more.
    there.delete(now.address)
    held.delete(now.address)
    standIn()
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

  return { src, image, missed }
}
