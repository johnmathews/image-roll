// W14 (#81, mockup 261218-composition-overlay, A): the composition overlay. O, S and D show one
// layer at a time over the photo of the shot view and the large view, in traced lines; the layer
// stays on through L, H and the large view; a reason leads to its layer; a shot with no overlay
// shows no row, no buttons and no error. These tests mount the real screens.
//
// W16 and W17 (#81, mockup 261218-overlay-depth-fill): a box's tag names its role alone and each
// role has its own line (D37, 2b); the depth bands are shaded areas in the colours kept for the
// account (D36, D38).
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import type { Overlay, RollDetail, Shot, ShotFull } from '@/api/types'
import {
  GAP,
  type TagPlace,
  areaOf,
  boxPath,
  drawingOf,
  farToNear,
  layerOf,
  layerOfKey,
  legendOf,
  pathOf,
  photoBox,
  placeTags,
} from '@/lib/overlay'
import { useOverlayStore } from '@/stores/overlay'
import { usePreferencesStore } from '@/stores/preferences'
import { useSheetStore } from '@/stores/sheet'
import SheetView from '@/views/SheetView.vue'
import ShotView from '@/views/ShotView.vue'

import { demoRoll, group, shot, video } from './fixtures'

const fake = vi.hoisted(() => ({
  listRolls: vi.fn(),
  getRoll: vi.fn(),
  getShot: vi.fn(),
  getOverlay: vi.fn(),
  setDecision: vi.fn(),
  undo: vi.fn(),
  approve: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'

/** A street: a person, a dog beside them, a bicycle and a car competing; three bands. */
const STREET: Overlay = {
  aspect: 1.5,
  objects: [
    { left: 0.51, top: 0.36, right: 0.69, bottom: 0.8, name: 'person', role: 'subject' },
    { left: 0.66, top: 0.69, right: 0.78, bottom: 0.81, name: 'dog', role: 'supporting' },
    { left: 0.05, top: 0.47, right: 0.27, bottom: 0.8, name: 'bicycle', role: 'competing' },
    { left: 0.76, top: 0.54, right: 0.99, bottom: 0.76, name: 'diningtable', role: 'competing' },
  ],
  subject: {
    outlines: [
      [
        [0.55, 0.36],
        [0.68, 0.4],
        [0.66, 0.8],
        [0.55, 0.36],
      ],
    ],
    box: [0.51, 0.36, 1, 0.8],
    edges: [{ side: 'right', from: 0.3, to: 0.82 }],
  },
  depth: {
    lines: [
      [
        [0, 0.46],
        [1, 0.45],
      ],
      [
        [0, 0.84],
        [1, 0.82],
      ],
    ],
    bands: [
      { band: 'foreground', share: 0.17, top: 0.82, subject: false },
      { band: 'middle', share: 0.37, top: 0.455, subject: true },
      { band: 'background', share: 0.46, top: 0, subject: false },
    ],
    // Near to far, as the server sends them. The middle band has a hole where the background
    // shows through it, which `evenodd` leaves unshaded by the middle's hue.
    regions: [
      {
        band: 'foreground',
        outlines: [
          [
            [0, 0.84],
            [1, 0.82],
            [1, 1],
            [0, 1],
            [0, 0.84],
          ],
        ],
      },
      {
        band: 'middle',
        outlines: [
          [
            [0, 0.46],
            [1, 0.45],
            [1, 0.82],
            [0, 0.84],
            [0, 0.46],
          ],
          [
            [0.2, 0.5],
            [0.3, 0.5],
            [0.3, 0.6],
          ],
        ],
      },
      {
        band: 'background',
        outlines: [
          [
            [0, 0],
            [1, 0],
            [1, 0.45],
            [0, 0.46],
            [0, 0],
          ],
        ],
      },
    ],
  },
}

/** Shots 3, 4 and 7 have the street's overlay; shot 2 has none; videos never have one. */
const HAS_OVERLAY = new Set([3, 4, 7])

function roll(): RollDetail {
  return {
    ...demoRoll(),
    groups: [
      group(0, [
        shot(3, {
          analysis: { ...shot(3).analysis!, reasons: ['Subject cut off', 'Flat depth', 'Soft'] },
        }),
        shot(4),
        shot(2),
      ]),
      group(1, [shot(7)]),
      // A photo with no preview, at the end so the moves above are unchanged.
      group(2, [shot(5, { preview_url: null })]),
    ],
    // Video 19 has a poster: a preview, and still no overlay.
    not_scored: [video(18), video(19, { preview_url: '/api/shots/19/preview?size=preview' })],
  }
}

const everyShot = (detail: RollDetail): Shot[] => [
  ...detail.groups.flatMap((each) => each.shots),
  ...detail.not_scored,
]

const full = (each: Shot): ShotFull =>
  ({
    ...each,
    roll: ROLL,
    make: 'DEMO',
    model: 'Demo One',
    files: [],
    analysis: each.analysis ? { ...each.analysis, signals: [] } : null,
  }) as ShotFull

const Blank = defineComponent({ template: '<div />' })
const mounted: { unmount: () => void }[] = []

async function screen(view: 'sheet' | 'shot', shotId = 3) {
  const detail = roll()
  fake.getRoll.mockImplementation(async () => JSON.parse(JSON.stringify(detail)) as RollDetail)
  fake.getShot.mockImplementation(async (id: number) =>
    full(everyShot(detail).find((each) => each.id === id)!),
  )
  fake.getOverlay.mockImplementation(async (id: number) =>
    HAS_OVERLAY.has(id) ? structuredClone(STREET) : null,
  )
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/rolls', name: 'rolls', component: Blank },
      { path: '/rolls/:name', name: 'sheet', component: Blank },
      { path: '/rolls/:name/shots/:id', name: 'shot', component: Blank },
    ],
  })
  await router.push(view === 'sheet' ? `/rolls/${ROLL}` : `/rolls/${ROLL}/shots/${shotId}`)
  const wrapper =
    view === 'sheet'
      ? mount(SheetView, {
          props: { name: ROLL },
          global: { plugins: [router] },
          attachTo: document.body,
        })
      : mount(ShotView, {
          props: { name: ROLL, id: String(shotId) },
          global: { plugins: [router] },
          attachTo: document.body,
        })
  mounted.push(wrapper)
  await flushPromises()
  const sheet = useSheetStore()
  expect(sheet.status).toBe('ready')
  return { wrapper, sheet, router }
}

async function press(key: string, init: KeyboardEventInit = {}): Promise<KeyboardEvent> {
  const target = document.activeElement ?? document.body
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  target.dispatchEvent(event)
  await flushPromises()
  return event
}

const row = (): HTMLElement | null => document.querySelector('[data-part="overlay-row"]')
const drawn = (): HTMLElement | null =>
  document.querySelector('[data-part="detail-photo"] [data-part="overlay"]')
const largeDrawn = (): HTMLElement | null =>
  document.querySelector('[data-part="large-photo"] [data-part="overlay"]')
const layerButton = (layer: string): HTMLButtonElement =>
  document.querySelector<HTMLButtonElement>(`[data-part="overlay-row"] [data-layer="${layer}"]`)!
const pressed = (): string[] =>
  [...document.querySelectorAll('[data-part="overlay-row"] button[aria-pressed="true"]')].map(
    (button) => button.getAttribute('data-layer')!,
  )
const tags = (where: HTMLElement | null): string[] =>
  [...(where?.querySelectorAll('[data-part="overlay-tag"]') ?? [])].map(
    (tag) => tag.textContent?.trim() ?? '',
  )
const said = (where: HTMLElement | null): string[] =>
  [...(where?.querySelectorAll('[data-part="overlay-said"] li') ?? [])].map(
    (line) => line.textContent ?? '',
  )
const legend = (): string =>
  document.querySelector('[data-part="overlay-legend"]')?.textContent ?? ''
const reasonButtons = (): HTMLButtonElement[] => [
  ...document.querySelectorAll<HTMLButtonElement>('[data-part="reason-layer"]'),
]

beforeEach(() => {
  setActivePinia(createPinia())
  for (const call of Object.values(fake)) call.mockReset()
  fake.listRolls.mockResolvedValue([])
  Element.prototype.scrollIntoView = vi.fn()
})

afterEach(() => {
  for (const each of mounted.splice(0)) each.unmount()
  document.body.innerHTML = ''
})

describe('the overlay in the shot view', () => {
  it('opens clean, with the row of three layer buttons, none pressed, and asks once', async () => {
    await screen('shot')

    expect(fake.getOverlay).toHaveBeenCalledExactlyOnceWith(3)
    expect(drawn()).toBeNull()
    expect(row()?.getAttribute('role')).toBe('group')
    expect(row()?.getAttribute('aria-label')).toBe('Overlay')
    expect(row()?.textContent).toContain('Overlay')
    expect(
      [...row()!.querySelectorAll('button')].map((button) => button.textContent?.trim()),
    ).toEqual(['ObjectsO', 'Subject maskS', 'DepthD'])
    expect(pressed()).toEqual([])
    expect(legend()).toBe('')
  })

  it('shows the objects on O: a box each, a line per role, and a tag that names the role alone', async () => {
    await screen('shot')

    await press('o')

    const layer = drawn()!
    expect(layer.dataset.layer).toBe('objects')
    const inks = [...layer.querySelectorAll('path.ink')]
    expect(inks.map((path) => path.getAttribute('class'))).toEqual([
      'ink solid',
      'ink supports',
      'ink competes',
      'ink competes',
    ])
    expect(layer.querySelectorAll('path.halo')).toHaveLength(4)
    // No class name anywhere: the detector misnames everyday things (D33).
    expect(tags(layer)).toEqual(['Subject', 'Supports', 'Competes', 'Competes'])
    expect(said(layer)).toEqual(['Subject: 1 box.', 'Supports: 1 box.', 'Competes: 2 boxes.'])
    expect(layer.textContent).not.toMatch(/person|dog|bicycle|dining/i)
    expect(layer.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true')
    expect(layer.querySelector('[data-part="overlay-fills"]')).toBeNull()
    expect(pressed()).toEqual(['objects'])
    expect(legend()).toContain('Objects')
    expect(legend()).toContain('Subject')
    expect(legend()).toContain('Supports the subject')
    expect(legend()).toContain('Competes with the subject')
    expect(legend()).toContain('2 objects compete with the subject.')
    expect(legend()).toContain('Only what the detector knows has a box.')
    expect(legend()).toContain('The overlay explains the score. It keeps and skips nothing.')
    const samples = [...document.querySelectorAll('[data-part="overlay-legend"] path.ink')]
    expect(samples.map((path) => path.getAttribute('class'))).toEqual([
      'ink solid',
      'ink supports',
      'ink competes',
    ])
  })

  it('shows one layer at a time: S takes the place of O, and the same key hides it', async () => {
    await screen('shot')

    await press('o')
    await press('s')
    expect(drawn()?.dataset.layer).toBe('mask')
    expect(pressed()).toEqual(['mask'])
    expect(document.querySelectorAll('[data-part="overlay"]')).toHaveLength(1)

    await press('s')
    expect(drawn()).toBeNull()
    expect(pressed()).toEqual([])
    expect(legend()).toBe('')
  })

  it('draws the subject mask with the heavier line where it meets the edge, cut off with the reason', async () => {
    await screen('shot')

    await press('s')

    const layer = drawn()!
    expect(layer.querySelectorAll('path.ink')).toHaveLength(2)
    expect(layer.querySelector('path.ink.edge')?.getAttribute('d')).toBe('M997 300 V820')
    expect(tags(layer)).toEqual(['Subject', 'Cut off at the right edge'])
    expect(said(layer)).toEqual(['The subject mask. Cut off at the right edge.'])
    expect(legend()).toContain('Where it meets the edge of the photo')
    expect(legend()).toContain('The subject is cut off.')
  })

  it('names an edge without "cut off" on a shot that does not carry the reason', async () => {
    await screen('shot', 4)

    await press('s')

    expect(tags(drawn())).toEqual(['Subject', 'At the right edge'])
    expect(legend()).toContain('The subject meets the edge of the photo.')
  })

  it('shades the depth bands in three hues, far to near, with no line, each named with its chip', async () => {
    await screen('shot')

    await press('d')

    const layer = drawn()!
    expect(layer.dataset.depthColours).toBe('hues')
    const fills = [...layer.querySelectorAll('[data-part="overlay-fills"] path')]
    expect(fills.map((fill) => fill.getAttribute('data-band'))).toEqual([
      'background',
      'middle',
      'foreground',
    ])
    expect(fills.every((fill) => fill.getAttribute('fill-rule') === 'evenodd')).toBe(true)
    // The middle band's hole is a second closed path in the same area.
    expect(fills[1]!.getAttribute('d')).toBe(
      'M0 460 L1000 450 L1000 820 L0 840 Z M200 500 L300 500 L300 600 Z',
    )
    // With three hues the change of hue is the edge: no line.
    expect(layer.querySelectorAll('path.ink')).toHaveLength(0)
    expect(tags(layer)).toEqual(['Background 46%', 'Middle 37% · subject', 'Foreground 17%'])
    const chips = [...layer.querySelectorAll('[data-part="overlay-tag"] .band-chip')]
    expect(chips.map((chip) => chip.getAttribute('data-band'))).toEqual([
      'background',
      'middle',
      'foreground',
    ])
    expect(said(layer)).toEqual([
      'Background: 46% of the photo.',
      'Middle: 37% of the photo, with the subject.',
      'Foreground: 17% of the photo.',
    ])
    const bands = [...document.querySelectorAll('[data-part="overlay-band"]')]
    expect(bands.map((band) => band.textContent?.replace(/\s+/g, ' ').trim())).toEqual([
      'Background 46%',
      'Middle 37%, with the subject',
      'Foreground 17%',
    ])
    const legendElement = document.querySelector<HTMLElement>('[data-part="overlay-legend"]')!
    expect(legendElement.dataset.depthColours).toBe('hues')
    expect(legend()).toContain('The subject is in the middle band.')
    expect(legend()).toContain('Colours: three hues. Change them in Settings.')
  })

  it('shades the bands pale to deep, with the line between them, when the account chose it', async () => {
    await screen('shot')
    usePreferencesStore().depthColours = 'ramp'

    await press('d')

    const layer = drawn()!
    expect(layer.dataset.depthColours).toBe('ramp')
    expect(layer.querySelectorAll('[data-part="overlay-fills"] path')).toHaveLength(3)
    const inks = [...layer.querySelectorAll('path.ink')]
    expect(inks).toHaveLength(2)
    expect(inks.every((path) => path.classList.contains('band'))).toBe(true)
    expect(legend()).toContain('Colours: pale to deep. Change them in Settings.')

    // A change in Settings shows at once, with no reload.
    usePreferencesStore().depthColours = 'hues'
    await flushPromises()
    expect(drawn()?.dataset.depthColours).toBe('hues')
    expect(drawn()?.querySelectorAll('path.ink')).toHaveLength(0)
  })

  it('works the buttons as the keys do', async () => {
    await screen('shot')

    layerButton('depth').click()
    await flushPromises()
    expect(drawn()?.dataset.layer).toBe('depth')
    layerButton('depth').click()
    await flushPromises()
    expect(drawn()).toBeNull()
  })

  it('keeps the layer through L and H, and draws it on each shot that has an overlay', async () => {
    const { sheet, wrapper } = await screen('shot')
    // The address follows focus; here the test moves the screen's prop as the route would.
    const move = async (key: string): Promise<void> => {
      await press(key)
      await wrapper.setProps({ id: String(sheet.focusedId) })
      await flushPromises()
    }
    await press('d')

    await move('l')
    expect(sheet.focusedId).toBe(4)
    expect(drawn()?.dataset.layer).toBe('depth')

    // Shot 2 has no overlay: no row and nothing drawn, and no error. The layer waits.
    await move('l')
    expect(sheet.focusedId).toBe(2)
    expect(row()).toBeNull()
    expect(drawn()).toBeNull()
    expect(document.querySelector('[data-part="error"]')).toBeNull()

    await move('h')
    expect(sheet.focusedId).toBe(4)
    expect(drawn()?.dataset.layer).toBe('depth')
  })

  it('leads from a reason to its layer, and says Show or Hide', async () => {
    await screen('shot')

    const buttons = reasonButtons()
    expect(buttons.map((button) => button.getAttribute('aria-label'))).toEqual([
      'Subject cut off, show the subject mask',
      'Flat depth, show the depth',
    ])
    expect(buttons[0]!.textContent).toContain('Show')
    // "Soft" no layer explains: it stays a line of text.
    expect(document.querySelector('aside')?.textContent).toContain('Soft')

    buttons[0]!.click()
    await flushPromises()
    expect(drawn()?.dataset.layer).toBe('mask')
    expect(reasonButtons()[0]!.getAttribute('aria-label')).toBe(
      'Subject cut off, hide the subject mask',
    )
    expect(reasonButtons()[0]!.textContent).toContain('Hide')

    reasonButtons()[1]!.click()
    await flushPromises()
    expect(drawn()?.dataset.layer).toBe('depth')
  })

  // W15 (#81): any layer key shows its layer in place of the one shown, and M is no key.
  it('switches straight from any layer to any other, and M does nothing', async () => {
    await screen('shot')
    const keys = { o: 'objects', s: 'mask', d: 'depth' } as const
    for (const from of ['o', 's', 'd'] as const) {
      for (const to of ['o', 's', 'd'] as const) {
        if (from === to) continue
        await press(from)
        expect(drawn()?.dataset.layer).toBe(keys[from])
        await press(to)
        expect(drawn()?.dataset.layer).toBe(keys[to])
        expect(pressed()).toEqual([keys[to]])
        await press(to)
        expect(drawn()).toBeNull()
      }
    }

    const event = await press('m')
    expect(event.defaultPrevented).toBe(false)
    expect(useOverlayStore().layer).toBeNull()
  })

  // W15 (#81): with Depth on, O pressed on the next shot before its overlay had come did nothing.
  it('takes a layer key pressed while the shot’s overlay loads, and draws it when it comes', async () => {
    const { sheet, wrapper } = await screen('shot')
    await press('d')
    expect(drawn()?.dataset.layer).toBe('depth')
    let arrive!: (overlay: Overlay) => void
    fake.getOverlay.mockImplementationOnce(() => new Promise<Overlay>((done) => (arrive = done)))

    await press('l')
    await wrapper.setProps({ id: String(sheet.focusedId) })
    await flushPromises()
    expect(sheet.focusedId).toBe(4)
    expect(row()).toBeNull()
    const event = await press('o')
    expect(event.defaultPrevented).toBe(true)

    arrive(structuredClone(STREET))
    await flushPromises()
    expect(drawn()?.dataset.layer).toBe('objects')
    expect(pressed()).toEqual(['objects'])
  })

  it('shows no row, no reason buttons and takes no key on a shot with no overlay', async () => {
    await screen('shot', 2)

    expect(fake.getOverlay).toHaveBeenCalledWith(2)
    expect(row()).toBeNull()
    expect(reasonButtons()).toEqual([])
    const event = await press('o')
    expect(event.defaultPrevented).toBe(false)
    expect(useOverlayStore().layer).toBeNull()
  })

  // Review of W15: a failed request is no overlay, not one still on its way.
  it('takes no key on a shot whose overlay request failed', async () => {
    // A value queued once comes before the implementation `screen` sets.
    fake.getOverlay.mockRejectedValueOnce(new ApiError(500, 'internal_error', 'It broke.'))
    await screen('shot')
    expect(fake.getOverlay).toHaveBeenCalledWith(3)

    for (const key of ['o', 's', 'd']) {
      const event = await press(key)
      expect(event.defaultPrevented).toBe(false)
    }
    expect(useOverlayStore().layer).toBeNull()
    expect(row()).toBeNull()
  })

  for (const [what, id] of [
    ['a video', 18],
    ['a video with a poster', 19],
    ['a photo with no preview', 5],
  ] as const) {
    it(`takes no key on ${what}, and never asks for its overlay`, async () => {
      await screen('shot', id)

      for (const key of ['o', 's', 'd']) {
        const event = await press(key)
        expect(event.defaultPrevented).toBe(false)
      }
      expect(useOverlayStore().layer).toBeNull()
      expect(fake.getOverlay).not.toHaveBeenCalledWith(id)
      expect(row()).toBeNull()
    })
  }

  it('never asks for a video, which has no row', async () => {
    await screen('shot', 18)

    expect(fake.getOverlay).not.toHaveBeenCalled()
    expect(row()).toBeNull()
  })

  it('shows no overlay and says nothing when the request fails', async () => {
    fake.getOverlay.mockRejectedValue(new ApiError(500, 'internal_error', 'It broke.'))
    const detail = roll()
    fake.getRoll.mockResolvedValue(detail)
    fake.getShot.mockImplementation(async (id: number) =>
      full(everyShot(detail).find((each) => each.id === id)!),
    )
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:p(.*)', name: 'shot', component: Blank }],
    })
    await router.push(`/rolls/${ROLL}/shots/3`)
    mounted.push(
      mount(ShotView, {
        props: { name: ROLL, id: '3' },
        global: { plugins: [router] },
        attachTo: document.body,
      }),
    )
    await flushPromises()

    expect(row()).toBeNull()
    expect(document.body.textContent).not.toContain('It broke.')
  })

  it('turns the layer off when the screen goes', async () => {
    const { wrapper } = await screen('shot')
    await press('o')
    expect(useOverlayStore().layer).toBe('objects')

    wrapper.unmount()
    mounted.splice(0)

    expect(useOverlayStore().layer).toBeNull()
  })
})

describe('the overlay in the large view', () => {
  it('draws the layer over the large photo too, and keeps it when the view closes over the shot view', async () => {
    const { sheet } = await screen('shot')
    await press('s')

    await press('e')
    expect(sheet.large).toBe(true)
    expect(largeDrawn()?.dataset.layer).toBe('mask')

    await press('d')
    expect(largeDrawn()?.dataset.layer).toBe('depth')
    await press('l')
    expect(largeDrawn()?.dataset.layer).toBe('depth')

    await press('e')
    expect(sheet.large).toBe(false)
    expect(drawn()?.dataset.layer).toBe('depth')
  })

  it('takes O, S and D over the contact sheet only while the view is open, and turns off as it closes', async () => {
    const { sheet } = await screen('sheet')
    const overlays = useOverlayStore()

    await press('o')
    expect(overlays.layer).toBeNull()

    await press('e')
    await flushPromises()
    expect(sheet.large).toBe(true)
    expect(fake.getOverlay).toHaveBeenCalledWith(3)
    await press('o')
    expect(largeDrawn()?.dataset.layer).toBe('objects')

    await press('e')
    expect(sheet.large).toBe(false)
    expect(overlays.layer).toBeNull()
    // The sheet is never drawn over.
    expect(document.querySelector('[data-part="overlay"]')).toBeNull()
  })
  it('takes no key over the contact sheet on a video, a photo with no preview, or a failed request', async () => {
    const { sheet } = await screen('sheet')
    const overlays = useOverlayStore()
    await press('e')
    expect(sheet.large).toBe(true)

    for (const id of [18, 19, 5]) {
      sheet.focus(id)
      await flushPromises()
      for (const key of ['o', 's', 'd']) {
        const event = await press(key)
        expect(event.defaultPrevented).toBe(false)
      }
      expect(overlays.layer).toBeNull()
    }

    fake.getOverlay.mockRejectedValueOnce(new ApiError(500, 'internal_error', 'It broke.'))
    sheet.focus(7)
    await flushPromises()
    expect(fake.getOverlay).toHaveBeenCalledWith(7)
    const event = await press('o')
    expect(event.defaultPrevented).toBe(false)
    expect(overlays.layer).toBeNull()
  })

  it('takes a layer key over the contact sheet while the shot’s overlay loads', async () => {
    const { sheet } = await screen('sheet')
    await press('e')
    await press('d')
    expect(largeDrawn()?.dataset.layer).toBe('depth')
    let arrive!: (overlay: Overlay) => void
    fake.getOverlay.mockImplementationOnce(() => new Promise<Overlay>((done) => (arrive = done)))

    await press('l')
    expect(sheet.focusedId).toBe(4)
    expect(largeDrawn()).toBeNull()
    await press('o')
    arrive(structuredClone(STREET))
    await flushPromises()
    expect(largeDrawn()?.dataset.layer).toBe('objects')
  })
})

describe('the overlay’s drawing', () => {
  it('maps each reason a layer explains to it, and only those', () => {
    expect(layerOf('Cluttered')).toBe('objects')
    expect(layerOf('Subject cut off')).toBe('mask')
    expect(layerOf('Flat depth')).toBe('depth')
    expect(layerOf('Subject in a softer layer')).toBe('depth')
    expect(layerOf('Soft')).toBeNull()
    expect(layerOfKey('o')).toBe('objects')
    expect(layerOfKey('s')).toBe('mask')
    // M was the mask's key until John moved it to S (call 93).
    expect(layerOfKey('m')).toBeNull()
    expect(layerOfKey('d')).toBe('depth')
    expect(layerOfKey('x')).toBeNull()
  })

  it('writes a traced line as a path, closed when it ends where it began', () => {
    expect(
      pathOf([
        [0, 0.5],
        [0.25, 0.5],
        [1, 0.123],
      ]),
    ).toBe('M0 500 L250 500 L1000 123')
    expect(
      pathOf([
        [0.1, 0.1],
        [0.2, 0.1],
        [0.2, 0.2],
        [0.1, 0.1],
      ]),
    ).toBe('M100 100 L200 100 L200 200 Z')
    expect(pathOf([[0, 0]])).toBe('')
    expect(boxPath(0.1, 0.2, 0.3, 0.4)).toBe('M100 200 H300 V400 H100 Z')
  })

  it('writes a band’s area as closed paths, closing an outline that does not end where it began', () => {
    expect(
      areaOf([
        [
          [0, 0],
          [1, 0],
          [1, 0.5],
        ],
        [
          [0.1, 0.1],
          [0.2, 0.1],
          [0.2, 0.2],
          [0.1, 0.1],
        ],
        [[0.5, 0.5]],
      ]),
    ).toBe('M0 0 L1000 0 L1000 500 Z M100 100 L200 100 L200 200 Z')
    // A region with no outline draws nothing, and is left out.
    const empty: Overlay = {
      ...STREET,
      depth: { ...STREET.depth!, regions: [{ band: 'middle', outlines: [] }] },
    }
    expect(drawingOf(empty, 'depth', []).fills).toEqual([])
  })

  it('places the tags where the objects and the bands want them', () => {
    const { tags: wanted } = drawingOf(STREET, 'objects', [])
    expect(wanted.map((tag) => tag.place)).toEqual([
      { kind: 'box', box: [0.51, 0.36, 0.69, 0.8] },
      { kind: 'box', box: [0.66, 0.69, 0.78, 0.81] },
      { kind: 'box', box: [0.05, 0.47, 0.27, 0.8] },
      { kind: 'box', box: [0.76, 0.54, 0.99, 0.76] },
    ])
    expect(wanted.every((tag) => tag.chip === null)).toBe(true)
    const { tags: bands } = drawingOf(STREET, 'depth', [])
    expect(bands.map((tag) => tag.place)).toEqual([
      { kind: 'band', top: 0 },
      { kind: 'band', top: 0.455 },
      { kind: 'band', top: 0.82 },
    ])
  })

  describe('placing the tags (mockup 261218-overlay-depth-fill, 2b)', () => {
    const W = 600
    const H = 400
    const box = (left: number, top: number, right: number, bottom: number): TagPlace => ({
      kind: 'box',
      box: [left, top, right, bottom],
    })
    const tag = (place: TagPlace, w = 60) => ({ place, w, h: 18 })
    const overlaps = (
      a: { x: number; y: number },
      b: { x: number; y: number },
      w = 60,
      h = 18,
    ): boolean => a.x < b.x + w && b.x < a.x + w && a.y < b.y + h && b.y < a.y + h

    it('sets a box’s tag above it, from its left edge', () => {
      expect(placeTags(W, H, [tag(box(0.25, 0.5, 0.5, 0.75))])).toEqual([
        { x: 150, y: 200 - 18 - GAP },
      ])
    })

    it('ends a tag at the box’s right edge where it would run off the photo', () => {
      const [spot] = placeTags(W, H, [tag(box(0.95, 0.5, 1, 0.75))])
      expect(spot).toEqual({ x: W - GAP - 60, y: 200 - 18 - GAP })
    })

    it('tries inside the top, then below, then inside the bottom, when there is no room', () => {
      // At the top of the photo: inside the box at its top.
      expect(placeTags(W, H, [tag(box(0.25, 0, 0.5, 0.5))])).toEqual([{ x: 150 + GAP, y: GAP }])
      // The space inside the top is taken by another tag: below the box.
      const taken = [{ x: 150, y: 0, w: 100, h: 30 }]
      expect(placeTags(W, H, [tag(box(0.25, 0, 0.5, 0.5))], taken)).toEqual([
        { x: 150, y: 200 + GAP },
      ])
      // A box down to the bottom edge with its top taken too: inside at its bottom.
      expect(placeTags(W, H, [tag(box(0.25, 0, 0.5, 1))], taken)).toEqual([
        { x: 150 + GAP, y: H - 18 - GAP },
      ])
    })

    it('keeps three overlapping boxes of one role apart, a tag each, all on the photo', () => {
      // The kitchen: three "Subject" boxes that overlap, and a towel in the bottom-right corner.
      const spots = placeTags(W, H, [
        tag(box(104 / 300, 13 / 200, 172 / 300, 101 / 200)),
        tag(box(149 / 300, 68 / 200, 189 / 300, 128 / 200)),
        tag(box(162 / 300, 106 / 200, 217 / 300, 133 / 200)),
        tag(box(249 / 300, 146 / 200, 1, 1)),
      ])
      for (const [index, spot] of spots.entries()) {
        expect(spot.x).toBeGreaterThanOrEqual(GAP)
        expect(spot.y).toBeGreaterThanOrEqual(GAP)
        expect(spot.x + 60).toBeLessThanOrEqual(W - GAP)
        expect(spot.y + 18).toBeLessThanOrEqual(H - GAP)
        for (const other of spots.slice(index + 1)) expect(overlaps(spot, other)).toBe(false)
      }
    })

    it('never covers the formats tag', () => {
      const formats = { x: 8, y: H - 26, w: 64, h: 18 }
      const [spot] = placeTags(W, H, [tag(box(0, 0.5, 0.2, 1))], [formats])
      expect(overlaps(spot!, formats, 64)).toBe(false)
    })

    it('sets a band’s tag at the right, at its top, moved down past a tag in its way', () => {
      const spots = placeTags(W, H, [
        tag({ kind: 'band', top: 0 }, 100),
        tag({ kind: 'band', top: 0.01 }, 100),
      ])
      expect(spots[0]).toEqual({ x: W - GAP - 2 - 100, y: GAP })
      expect(spots[1]).toEqual({ x: W - GAP - 2 - 100, y: 0.01 * H + GAP + 18 + 2 })
    })

    /** Every tag inside the photo, 4px from each edge. */
    const inside = (spots: { x: number; y: number }[], w: number, h: number, sizes: number[]) =>
      spots.every(
        (spot, index) =>
          spot.x >= GAP &&
          spot.y >= GAP &&
          spot.x + sizes[index]! <= w - GAP &&
          spot.y + 18 <= h - GAP,
      )

    it('never moves a band’s tag down off the photo: it goes up past the one in its way', () => {
      // A phone's 3:2 photo, 390px less its margins: the middle and the foreground both start
      // near the bottom, so the second tag has no room below the first.
      const w = 366
      const h = 244
      const spots = placeTags(w, h, [
        tag({ kind: 'band', top: 0.9 }, 150),
        tag({ kind: 'band', top: 0.92 }, 150),
      ])
      expect(inside(spots, w, h, [150, 150])).toBe(true)
      expect(spots[0]).toEqual({ x: w - GAP - 2 - 150, y: h - GAP - 18 })
      expect(spots[1]).toEqual({ x: w - GAP - 2 - 150, y: h - GAP - 18 - 18 - 2 })
      expect(overlaps(spots[0]!, spots[1]!, 150)).toBe(false)
    })

    it('keeps a box’s tag on the photo when every place round the box is taken', () => {
      // A box at the very bottom, as wide as the photo, with tags already in all four places.
      const taken = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19].map(
        (row) => ({ x: 0, y: H - 20 - row * 20, w: W, h: 18 }),
      )
      const spots = placeTags(W, H, [tag(box(0, 0.95, 1, 1))], taken)
      expect(inside(spots, W, H, [60])).toBe(true)
      // With no free place it stays inside the photo and covers a tag, rather than leave it.
      expect(spots[0]!.y + 18).toBeLessThanOrEqual(H - GAP)
    })

    it('keeps every tag inside the photo however many bands and boxes crowd it', () => {
      const w = 160
      const h = 120
      const tags = [
        tag({ kind: 'band', top: 0 }, 100),
        tag({ kind: 'band', top: 0.5 }, 100),
        tag({ kind: 'band', top: 0.95 }, 100),
        tag(box(0.1, 0.9, 0.9, 1)),
        tag(box(0.1, 0.92, 0.9, 1)),
        tag(box(0, 0, 1, 1)),
      ]
      const spots = placeTags(w, h, tags)
      expect(inside(spots, w, h, [100, 100, 100, 60, 60, 60])).toBe(true)
    })

    it('keeps a band’s tag as wide as the photo allows 4px inside it', () => {
      // On a narrow photo the tag wraps to the photo's width less 4px each side.
      expect(placeTags(160, H, [tag({ kind: 'band', top: 0 }, 160 - 2 * GAP)])).toEqual([
        { x: GAP, y: GAP },
      ])
    })

    it('sets an edge’s tag by its line first, so the Subject tag goes under the top edge’s', () => {
      const spots = placeTags(W, H, [
        tag(box(0.4, 0, 0.6, 1)),
        tag({ kind: 'edge', side: 'top', from: 0.4, to: 0.6 }, 100),
        tag({ kind: 'edge', side: 'bottom', from: 0.4, to: 0.6 }, 100),
      ])
      expect(spots[1]).toEqual({ x: 240, y: GAP + 3 })
      expect(spots[2]).toEqual({ x: 240, y: H - GAP - 3 - 18 })
      expect(spots[0]!.y).toBeGreaterThan(GAP + 3 + 18)
      expect(overlaps(spots[0]!, spots[1]!)).toBe(false)
      expect(overlaps(spots[0]!, spots[2]!)).toBe(false)
    })

    it('sets a right or left edge’s tag under the end of its line', () => {
      expect(
        placeTags(W, H, [tag({ kind: 'edge', side: 'right', from: 0.3, to: 0.5 }, 100)]),
      ).toEqual([{ x: W - GAP - 100, y: 200 + GAP }])
      expect(placeTags(W, H, [tag({ kind: 'edge', side: 'left', from: 0.3, to: 1 }, 100)])).toEqual(
        [{ x: GAP, y: H - GAP - 18 }],
      )
    })
  })

  it('says why a layer has nothing to draw, in the legend and to screen readers', () => {
    const none: Overlay = { aspect: 1.5, objects: [], subject: null, depth: null }
    expect(drawingOf(none, 'objects', []).said).toEqual(['No subject was found in this shot.'])
    expect(legendOf(none, 'objects', []).facts).toEqual([
      'No subject was found in this shot.',
      'Only what the detector knows has a box.',
    ])
    expect(legendOf({ ...none, objects: null }, 'objects', []).facts).toEqual([
      'No objects were read for this shot.',
    ])
    expect(drawingOf(none, 'mask', []).strokes).toEqual([])
    expect(legendOf(none, 'mask', []).facts).toEqual(['No subject was found in this shot.'])
    expect(
      legendOf({ ...none, subject: { outlines: [], box: null, edges: [] } }, 'mask', []).facts,
    ).toEqual(['No subject was found in this shot.'])
    expect(drawingOf(none, 'depth', []).said).toEqual(['No depth was read for this shot.'])
    // No band: no chips, and no colours to name.
    expect(legendOf(none, 'depth', []).facts).toEqual(['No depth was read for this shot.'])
    expect(legendOf(none, 'depth', []).bands).toEqual([])
    const lone = { ...STREET, objects: STREET.objects!.slice(0, 2) }
    expect(legendOf(lone, 'objects', []).facts).toContain('Nothing competes with the subject.')
    // A legend line only for a role that has a box.
    expect(legendOf(lone, 'objects', []).lines.map((line) => line.kind)).toEqual([
      'solid',
      'supports',
    ])
    const one = { ...STREET, objects: STREET.objects!.slice(0, 3) }
    expect(legendOf(one, 'objects', []).facts).toContain('1 object competes with the subject.')
  })

  it('says a subject that meets no edge, and a band that holds no subject', () => {
    const inside: Overlay = {
      ...STREET,
      subject: { ...STREET.subject!, edges: [] },
      depth: {
        ...STREET.depth!,
        bands: STREET.depth!.bands.map((each) => ({ ...each, subject: false })),
      },
    }
    expect(drawingOf(inside, 'mask', []).said).toEqual(['The subject mask. It meets no edge.'])
    expect(legendOf(inside, 'mask', []).facts).toEqual(['The subject meets no edge.'])
    expect(legendOf(inside, 'mask', []).lines).toHaveLength(1)
    expect(legendOf(inside, 'depth', [], 'ramp').facts).toEqual([
      'No band holds the subject.',
      'Colours: pale to deep. Change them in Settings.',
    ])
  })

  it('counts the boxes on the subject when there are several, each drawn as found', () => {
    const kitchen: Overlay = {
      ...STREET,
      objects: [
        { left: 0.35, top: 0.07, right: 0.57, bottom: 0.5, name: 'person', role: 'subject' },
        { left: 0.5, top: 0.34, right: 0.63, bottom: 0.64, name: 'toaster', role: 'subject' },
        { left: 0.54, top: 0.53, right: 0.72, bottom: 0.66, name: 'bowl', role: 'subject' },
        { left: 0.83, top: 0.73, right: 1, bottom: 1, name: 'chair', role: 'supporting' },
      ],
    }
    const drawing = drawingOf(kitchen, 'objects', [])
    expect(drawing.strokes).toHaveLength(4)
    expect(drawing.tags.map((tag) => tag.text)).toEqual([
      'Subject',
      'Subject',
      'Subject',
      'Supports',
    ])
    expect(drawing.said).toEqual(['Subject: 3 boxes.', 'Supports: 1 box.'])
    expect(legendOf(kitchen, 'objects', []).facts).toEqual([
      '3 boxes mark the subject.',
      'Nothing competes with the subject.',
      'Only what the detector knows has a box.',
    ])
  })

  it('lists the bands far to near', () => {
    expect(farToNear(STREET.depth!.bands).map((each) => each.band)).toEqual([
      'background',
      'middle',
      'foreground',
    ])
  })

  it('lays the overlay on the photo, not on the bands round it', () => {
    expect(photoBox(1.5)).toEqual({ left: '0', width: '100%', top: '0%', height: '100%' })
    expect(photoBox(2)).toEqual({ left: '0', width: '100%', top: '12.5%', height: '75%' })
    expect(photoBox(2 / 3)).toEqual({
      top: '0',
      height: '100%',
      left: '27.78%',
      width: '44.44%',
    })
    expect(photoBox(null)).toEqual({ inset: '0' })
  })
})
