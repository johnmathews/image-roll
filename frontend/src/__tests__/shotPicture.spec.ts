// The picture of a photo with a saved edit (docs/api.md §4.5.1): on the tile, in the detail and in
// the large view, and what stands in for it while the server makes it.
import { enableAutoUnmount, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { EditedPictures } from '@/api/types'
import SearchThumb from '@/components/SearchThumb.vue'
import ShotTile from '@/components/ShotTile.vue'
import { PATIENCE_MS, WAITS_MS } from '@/composables/shotPicture'
import { editFiles } from '@/lib/edit'
import { editRows } from '@/lib/editRows'

import { edit, file, shotEdit } from './editFixtures'
import { shot } from './fixtures'

const EDITED: EditedPictures = {
  thumb_url: '/api/shots/3/preview?size=thumb&edit=abc',
  preview_url: '/api/shots/3/preview?size=preview&edit=abc',
  problem: null,
}
const PLAIN = '/api/shots/3/preview?size=thumb'

/** The pictures that the page asks for beside itself, and how each ends. */
const asked: HTMLImageElement[] = []
/** A picture that the test lets come or fail. It is a real element, for the page puts it in. */
function FakeImage(): HTMLImageElement {
  const image = document.createElement('img')
  let src = ''
  Object.defineProperty(image, 'src', {
    get: () => src,
    set: (to: string) => {
      src = to
      image.setAttribute('src', to)
      if (to !== '') asked.push(image)
    },
  })
  return image
}

const tile = (its = {}) =>
  mount(ShotTile, { props: { shot: shot(3, its), focused: false, ranked: 3 } })
const src = (wrapper: ReturnType<typeof tile>) => wrapper.get('img').attributes('src')

enableAutoUnmount(afterEach)
beforeEach(() => {
  setActivePinia(createPinia())
  vi.useFakeTimers()
  vi.stubGlobal('Image', FakeImage)
  asked.length = 0
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('a tile of a photo with an edit', () => {
  /** Each test has an address of its own: one that came once is known to be there. */
  let made = 0
  const edited = () => {
    made += 1
    return { ...EDITED, thumb_url: `${EDITED.thumb_url}${made}` }
  }

  it('shows the edited picture with its tag, and says so in its name', async () => {
    const pictures = edited()
    const wrapper = tile({ edited: true, edited_pictures: pictures })
    expect(wrapper.get('[data-tag="edited"]').text()).toBe('Edited')
    expect(wrapper.get('article').attributes('aria-label')).toMatch(/, edited/)
    // One that is there comes at once, so no plain photo flashes before it.
    expect(src(wrapper)).toBeUndefined()
    asked[0]!.dispatchEvent(new Event('load'))
    await wrapper.vm.$nextTick()
    expect(src(wrapper)).toBe(pictures.thumb_url)
    // Drawn anew, it asks no more.
    expect(src(tile({ edited: true, edited_pictures: pictures }))).toBe(pictures.thumb_url)
    expect(asked).toHaveLength(1)
  })

  it('shows the photo as it is without one, and from a server that says nothing of it', () => {
    const wrapper = tile()
    expect(src(wrapper)).toBe(PLAIN)
    expect(asked).toHaveLength(0)
    expect(wrapper.find('[data-tag="edited"]').exists()).toBe(false)
    expect(wrapper.get('article').attributes('aria-label')).not.toMatch(/edited/)
  })

  it('shows the photo as it is while the server makes it, and asks on with longer waits', async () => {
    const pictures = edited()
    const wrapper = tile({ edited: true, edited_pictures: pictures })
    vi.advanceTimersByTime(PATIENCE_MS)
    await wrapper.vm.$nextTick()
    expect(src(wrapper)).toBe(PLAIN)
    // It is on its way, so the tag stands.
    expect(wrapper.get('[data-tag="edited"]').text()).toBe('Edited')

    for (const wait of [...WAITS_MS, WAITS_MS.at(-1)!, WAITS_MS.at(-1)!]) {
      const before = asked.length
      asked.at(-1)!.dispatchEvent(new Event('error'))
      vi.advanceTimersByTime(wait - 1)
      expect(asked).toHaveLength(before)
      vi.advanceTimersByTime(1)
      expect(asked).toHaveLength(before + 1)
    }
    asked.at(-1)!.dispatchEvent(new Event('load'))
    await wrapper.vm.$nextTick()
    expect(src(wrapper)).toBe(pictures.thumb_url)
  })

  it('starts afresh with another edit', async () => {
    const wrapper = tile({ edited: true, edited_pictures: edited() })
    asked[0]!.dispatchEvent(new Event('error'))
    const other = edited()
    await wrapper.setProps({ shot: shot(3, { edited: true, edited_pictures: other }) })
    expect(asked.at(-1)!.src).toBe(other.thumb_url)
    vi.advanceTimersByTime(60_000)
    expect(asked).toHaveLength(2)
  })

  it('asks for two at a time, so the other requests have their connections', () => {
    const tiles = [1, 2, 3, 4].map(() => tile({ edited: true, edited_pictures: edited() }))
    expect(asked).toHaveLength(2)
    asked[0]!.dispatchEvent(new Event('load'))
    expect(asked).toHaveLength(3)
    asked[1]!.dispatchEvent(new Event('error'))
    expect(asked).toHaveLength(4)
    for (const each of tiles) each.unmount()
  })

  it('asks no more once it is gone', () => {
    const wrapper = tile({ edited: true, edited_pictures: edited() })
    asked[0]!.dispatchEvent(new Event('error'))
    wrapper.unmount()
    vi.advanceTimersByTime(60_000)
    expect(asked).toHaveLength(1)
  })

  it('asks only while the photo is in view', () => {
    let see: (now: boolean) => void = () => {}
    vi.stubGlobal(
      'IntersectionObserver',
      class {
        constructor(tell: (seen: { isIntersecting: boolean }[]) => void) {
          see = (now) => tell([{ isIntersecting: now }])
        }
        observe = (): void => {}
        disconnect = (): void => {}
      },
    )
    const wrapper = tile({ edited: true, edited_pictures: edited() })
    expect(asked).toHaveLength(0)
    see(true)
    expect(asked).toHaveLength(1)
    asked[0]!.dispatchEvent(new Event('error'))
    see(false)
    vi.advanceTimersByTime(60_000)
    expect(asked).toHaveLength(1)
    see(true)
    expect(asked).toHaveLength(2)
    wrapper.unmount()
  })
})

describe('the photo of a search row', () => {
  const row = (edited_pictures: EditedPictures | null, thumb_url: string | null = PLAIN) =>
    mount(SearchThumb, { props: { shot: { thumb_url, edited_pictures }, none: 'No preview' } })
  const shown = (wrapper: ReturnType<typeof row>) => wrapper.get('img').attributes('src')
  const edited = (name: string) => ({ ...EDITED, thumb_url: `${EDITED.thumb_url}-${name}` })

  it('has its edit, and one that the sheet has shown is there at once', async () => {
    const pictures = edited('sheet')
    tile({ edited: true, edited_pictures: pictures })
    asked[0]!.dispatchEvent(new Event('load'))
    expect(shown(row(pictures))).toBe(pictures.thumb_url)
    expect(asked).toHaveLength(1)

    const other = edited('search')
    const wrapper = row(other)
    // Behind the sheet's own on the server. What is shown then is the sheet's address.
    expect(asked.at(-1)!.src).toBe(`${other.thumb_url}&behind=true`)
    expect(shown(wrapper)).toBeUndefined()
    asked.at(-1)!.dispatchEvent(new Event('load'))
    await wrapper.vm.$nextTick()
    expect(shown(wrapper)).toBe(other.thumb_url)
    // The next search finds it again, and the sheet has it too. Neither asks for it.
    const now = asked.length
    expect(shown(row(other))).toBe(other.thumb_url)
    expect(src(tile({ edited: true, edited_pictures: other }))).toBe(other.thumb_url)
    expect(asked).toHaveLength(now)
  })

  it('is asked for shortly before it scrolls into view, in the panel’s own list too', () => {
    const watched = vi.fn<(options?: IntersectionObserverInit) => void>()
    vi.stubGlobal(
      'IntersectionObserver',
      class {
        constructor(_seen: unknown, options?: IntersectionObserverInit) {
          watched(options)
        }
        observe(): void {}
        disconnect(): void {}
      },
    )
    row(edited('below'))
    // `rootMargin` alone stops at the edge of a list that scrolls by itself.
    expect(watched).toHaveBeenCalledWith({ rootMargin: '200px', scrollMargin: '200px' })
    expect(asked).toHaveLength(0)
  })

  it('is the plain one while the server makes it, and is asked for again', async () => {
    const pictures = edited('later')
    const wrapper = row(pictures)
    vi.advanceTimersByTime(PATIENCE_MS)
    await wrapper.vm.$nextTick()
    expect(shown(wrapper)).toBe(PLAIN)
    asked[0]!.dispatchEvent(new Event('error'))
    vi.advanceTimersByTime(WAITS_MS[0]!)
    expect(asked).toHaveLength(2)
    asked[1]!.dispatchEvent(new Event('load'))
    await wrapper.vm.$nextTick()
    expect(shown(wrapper)).toBe(pictures.thumb_url)
  })

  it('takes its turn with the tiles, and gives it up when other words are searched', () => {
    tile({ edited: true, edited_pictures: edited('a') })
    const rows = ['b', 'c', 'd'].map((name) => row(edited(name)))
    expect(asked).toHaveLength(2)
    for (const each of rows) each.unmount()
    // What is still on its way: the rows' are ended, and their turns are over.
    const going = () => asked.map((each) => each.src).filter((src) => src !== '')
    expect(going()).toEqual([edited('a').thumb_url])
    tile({ edited: true, edited_pictures: edited('e') })
    expect(going()).toEqual([edited('a').thumb_url, edited('e').thumb_url])
  })

  it('is the new shot’s when its row is used for another one', async () => {
    const [first, second] = [edited('one'), edited('two')]
    const wrapper = row(first)
    asked[0]!.dispatchEvent(new Event('load'))
    await wrapper.vm.$nextTick()
    await wrapper.setProps({ shot: { thumb_url: PLAIN, edited_pictures: second } })
    expect(shown(wrapper)).toBeUndefined()
    asked[1]!.dispatchEvent(new Event('load'))
    await wrapper.vm.$nextTick()
    expect(shown(wrapper)).toBe(second.thumb_url)
    await wrapper.setProps({ shot: { thumb_url: `${PLAIN}&x`, edited_pictures: null } })
    expect(shown(wrapper)).toBe(`${PLAIN}&x`)
  })

  it('is the plain one when the edited one does not load after all', async () => {
    const wrapper = row(edited('lost'))
    asked[0]!.dispatchEvent(new Event('load'))
    await wrapper.vm.$nextTick()
    await wrapper.get('img').trigger('error')
    expect(shown(wrapper)).toBe(PLAIN)
    expect(asked).toHaveLength(2)
  })

  it('is the plain one without an edit, and never from another address', () => {
    expect(shown(row(null))).toBe(PLAIN)
    const elsewhere = { ...EDITED, thumb_url: 'https://example.com/a.jpg' }
    expect(shown(row(elsewhere))).toBe(PLAIN)
    const none = row(elsewhere, 'https://example.com/b.jpg')
    expect(none.find('img').exists()).toBe(false)
    expect(none.text()).toBe('No preview')
    expect(row(edited('gone'), null).text()).toBe('No preview')
    expect(asked).toHaveLength(0)
  })
})

describe('the list of edits in the shot detail', () => {
  const FILES = editFiles([file(1, 'rendered', 'jpeg', 'a.JPG'), file(2, 'raw', 'dng', 'a.DNG')])
  const rows = (some: Parameters<typeof edit>[0]) =>
    editRows(shotEdit({ document: edit(some) }), FILES).map((row) => [row.name, row.value])

  it('has only what is set', () => {
    expect(rows({})).toEqual([])
    expect(rows({ exposure: 7, shadows: -12 })).toEqual([
      ['Exposure', '+0.7 EV'],
      ['Shadows', '−12'],
    ])
  })

  it('has the preset, the points of the curve, the black point and the crop', () => {
    expect(
      rows({
        preset: 'Warm evening',
        points: [
          [60, 50],
          [180, 200],
        ],
        black_point: 45,
        crop: { left: 0, top: 0, width: 0.5, height: 0.5 },
        ratio: '3:2',
      }),
    ).toEqual([
      ['Preset', 'Warm evening'],
      ['Curve', '2 points'],
      ['Black point', '45'],
      ['Crop', '3:2 · 3000 × 2000'],
    ])
  })

  it('has the quarter turns first, and the crop as the turned photo has it', () => {
    expect(rows({ turn: 1 })).toEqual([['Turned', '90°']])
    expect(rows({ exposure: 7, ratio: '16:9' }).at(-1)).toEqual(['Crop', '16:9 · 5998 × 3374'])
    expect(rows({ turn: 3, exposure: 7, ratio: '16:9' })).toEqual([
      ['Turned', '270°'],
      ['Exposure', '+0.7 EV'],
      ['Crop', '9:16 · 3374 × 5998'],
    ])
  })

  // The app stored such a crop before PR 115, and the document stays as it is (docs/edit.md §1.1).
  it('leaves out a crop of the whole photo with one file, and has it beside a RAW', () => {
    const [jpg, dng] = [FILES.camera!, FILES.raw!]
    const whole = { crop: { left: 0, top: 0, width: 1, height: 1 }, ratio: 'free' as const }
    const listed = (some: Parameters<typeof edit>[0], files = [jpg]) =>
      editRows(shotEdit({ document: edit(some), frame: null }), editFiles(files)).map(
        ({ name, value }) => [name, value],
      )
    expect(listed(whole)).toEqual([])
    expect(listed(whole, [dng])).toEqual([])
    expect(listed({ ...whole, exposure: 7 })).toEqual([['Exposure', '+0.7 EV']])
    // A turn is one, and it is listed as it is without that crop.
    expect(listed({ ...whole, straighten: 20 })).toHaveLength(1)
    expect(listed({ ...whole, straighten: 20 })).toEqual(listed({ ratio: 'free', straighten: 20 }))
    expect(listed(whole, [jpg, dng])).toEqual([['Crop', 'Free · 6000 × 4000']])
  })
})
