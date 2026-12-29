/**
 * How the contact sheet shows (docs/frontend.md §5.2; mockup 261229-rows-and-picks): the photo size and
 * whether each group has a row of its own. Both are kept in this browser, for every roll.
 */
import { computed, readonly, ref } from 'vue'

/** The least width of the sheet's columns, in pixels, smallest first. */
export const PHOTO_SIZES = [150, 180, 220, 270, 330, 420] as const
export type PhotoSize = (typeof PHOTO_SIZES)[number]

export const SIZE_KEY = 'image-roll-photo-size'
export const ROWS_KEY = 'image-roll-group-rows'
const DEFAULT_SIZE: PhotoSize = 220

const size = ref<PhotoSize>(DEFAULT_SIZE)
const rows = ref(true)
/** False below 640px, where the sheet has two columns and every group its own row. */
const wide = ref(true)

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null // storage is off
  }
}
function store(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Storage is off: the choice holds until the page is closed.
  }
}

/** Reads what this browser keeps. Anything it can't have written counts as nothing. */
export function readSheetLayout(): void {
  size.value = PHOTO_SIZES.find((each) => String(each) === stored(SIZE_KEY)) ?? DEFAULT_SIZE
  rows.value = stored(ROWS_KEY) !== 'off'
}
readSheetLayout()

// jsdom has no matchMedia: a window that cannot say is taken as a wide one.
if (typeof window.matchMedia === 'function') {
  const query = window.matchMedia('(min-width: 640px)')
  wide.value = query.matches
  query.addEventListener('change', () => (wide.value = query.matches))
}

/**
 * True in a window from 640px wide and under 560px high, as at 200% zoom: the header scrolls with the
 * photos there. The variant `low` in styles/main.css says the same.
 */
export const isLow = (): boolean => window.innerWidth >= 640 && window.innerHeight < 560

const at = computed(() => PHOTO_SIZES.indexOf(size.value))
const canGrow = computed(() => wide.value && at.value < PHOTO_SIZES.length - 1)
const canShrink = computed(() => wide.value && at.value > 0)

function resize(by: 1 | -1): void {
  const next = PHOTO_SIZES[at.value + by]
  if (!wide.value || next === undefined) return
  size.value = next
  store(SIZE_KEY, String(next))
}
function toggleRows(): void {
  if (!wide.value) return
  rows.value = !rows.value
  store(ROWS_KEY, rows.value ? 'on' : 'off')
}

export function useSheetLayout() {
  return {
    size: readonly(size),
    rows: readonly(rows),
    wide: readonly(wide),
    canGrow,
    canShrink,
    grow: (): void => resize(1),
    shrink: (): void => resize(-1),
    toggleRows,
  }
}
