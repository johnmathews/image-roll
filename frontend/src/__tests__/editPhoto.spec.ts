// Which file the Edit view's photo is drawn from, with how much of the edit, and where it lies
// (docs/frontend.md §18.3). The drawing itself is a stand-in: e2e/drawing.spec.ts holds the real one.
import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type EffectScope, effectScope, nextTick, ref, shallowRef } from 'vue'

import type { EditDocument, RawFile, ShotFile, ShotFull } from '@/api/types'
import type { DrawingState, Material, Size, Wanted } from '@/composables/drawing'
import { useEditPhoto } from '@/composables/editPhoto'
import { DrawingError } from '@/lib/drawingError'
import { useEditStore } from '@/stores/edit'

import { RAW_READY, edit, file, photo, raw, shotEdit } from './editFixtures'

const fake = vi.hoisted(() => ({ getShot: vi.fn(), getRaw: vi.fn() }))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

/** One `useDrawing`: what it was given, and what the test makes it say. */
interface Stand {
  material: () => Material | null
  wanted: (size: Size) => Wanted | null
  state: { value: DrawingState }
  size: { value: Size | null }
  small: ReturnType<typeof vi.fn>
}
const drawings = vi.hoisted(() => [] as unknown[])
vi.mock('@/composables/drawing', () => ({
  useDrawing: (_canvas: unknown, material: Stand['material'], wanted: Stand['wanted']) => {
    const stand = {
      material,
      wanted,
      state: shallowRef<DrawingState>({ name: 'ready' }),
      size: shallowRef<Size | null>(null),
      tones: shallowRef(null),
      canvasKey: ref(0),
      retry: vi.fn(),
      small: vi.fn(async () => ({ width: 1, height: 1 })),
    }
    drawings.push(stand)
    return stand
  },
}))

const CROP = { left: 0.25, top: 0.25, width: 0.5, height: 0.5 }
const LOOK = edit({ preset: 'Clean sky', exposure: 9, crop: CROP, straighten: 5 })
const ROOM = { width: 900, height: 600 }
const room = shallowRef<Size>(ROOM)

const sized = (of: ShotFile, width: number, height: number): ShotFile => ({
  ...of,
  metadata: { ...of.metadata!, width, height },
})
const JPG = file(1, 'rendered', 'jpeg', 'DEMO0003.JPG')
const DNG = file(2, 'raw', 'dng', 'DEMO0003.DNG')
const drawingWith = (place: { left: number; top: number; width: number; height: number } | null) =>
  raw({ ...RAW_READY, drawing: { ...RAW_READY.drawing!, place } })

let scope: EffectScope
const shows = { original: ref(false), clipping: ref(false), presets: ref(false) }

async function drawn(shot: ShotFull, how: RawFile) {
  fake.getShot.mockResolvedValue(shot)
  fake.getRaw.mockResolvedValue(how)
  const store = useEditStore()
  await store.open(3)
  await flushPromises()
  const its = scope.run(() =>
    useEditPhoto(
      () => null,
      () => room.value,
      {
        original: () => shows.original.value,
        clipping: () => shows.clipping.value,
        counting: () => false,
        presets: () => shows.presets.value,
      },
    ),
  )!
  const [main, small] = drawings.splice(0) as [Stand, Stand]
  return { store, its, main, small }
}

beforeEach(() => {
  setActivePinia(createPinia())
  sessionStorage.clear()
  drawings.length = 0
  room.value = ROOM
  scope = effectScope()
  for (const each of Object.values(shows)) each.value = false
})
afterEach(() => scope.stop())

describe('the photo that is drawn', () => {
  const saved = () => photo({ edit: shotEdit({ version: 'v1', document: LOOK }) })

  it('is the JPG with the crop alone while a saved look waits for the RAW', async () => {
    const { main } = await drawn(saved(), raw({ state: 'preparing' }))
    expect(main.material()?.kind).toBe('photo')
    const { document } = main.wanted({ width: 2048, height: 1365 })!
    expect(document).toEqual(edit({ crop: CROP, straighten: 5 }))
  })

  it('is the RAW with all of it once that is ready', async () => {
    const { main } = await drawn(saved(), RAW_READY)
    expect(main.material()?.kind).toBe('raw')
    expect(main.wanted({ width: 2048, height: 1365 })!.document).toEqual(LOOK)
  })

  it('is the JPG again for a crop alone, whatever is ready', async () => {
    const cropped = shotEdit({ document: edit({ crop: CROP }) })
    const { main } = await drawn(photo({ edit: cropped }), RAW_READY)
    expect(main.material()?.kind).toBe('photo')
  })
})

describe('where it lies', () => {
  const place = { left: -0.02, top: -0.03, width: 1.04, height: 1.06 }

  it('is where the server measured the RAW, so that a crop keeps its part of the scene', async () => {
    const { its, main } = await drawn(
      photo({ edit: shotEdit({ document: LOOK }) }),
      drawingWith(place),
    )
    main.size.value = { width: 2048, height: 1365 }
    expect(its.lies.value?.place).toEqual(place)
  })

  it('is the whole frame when the two files could not be lined up', async () => {
    const { its, main } = await drawn(
      photo({ edit: shotEdit({ document: LOOK }) }),
      drawingWith(null),
    )
    main.size.value = { width: 2048, height: 1365 }
    expect(its.lies.value?.place).toEqual({ left: 0, top: 0, width: 1, height: 1 })
  })
})

describe('a photo that was turned', () => {
  // The camera cut a 16:9 JPG out of the RAW's 3:2.
  const wide = (some: Partial<EditDocument>) =>
    photo({
      files: [sized(JPG, 6000, 3375), sized(DNG, 6000, 4000)],
      edit: shotEdit({ document: edit(some) }),
    })
  const SIZE = { width: 1600, height: 900 }

  it('is drawn on its side, as large as the room allows', async () => {
    const { its, main } = await drawn(wide({ turn: 1 }), RAW_READY)
    main.size.value = SIZE
    const { laid } = main.wanted(SIZE)!
    expect([laid.width, laid.height]).toEqual([900, 1600])
    expect(its.placing.value!.box).toEqual({ width: (600 * 9) / 16, height: 600 })
    // Where the file lies in the shot's frame is told before the turn, for all who ask.
    expect(its.lies.value!.frame).toMatchObject({ width: 6000, height: 4000 })
  })

  it('has in crop mode the turned file on the canvas, and the crop as it is seen', async () => {
    const crop = { left: 0.2, top: 0.1, width: 0.5, height: 0.6 }
    const { store, its, main } = await drawn(wide({ turn: 1, crop, ratio: 'free' }), RAW_READY)
    main.size.value = SIZE
    store.beginCrop()
    const { laid, width, height } = main.wanted(SIZE)!
    expect([laid.width, laid.height]).toEqual([900, 1600])
    expect(width / height).toBeCloseTo(9 / 16, 2)
    const { frame, crop: at } = its.cropPlacing.value!
    expect(frame.width / frame.height).toBeCloseTo(4000 / 6000, 6)
    // The JPG has 84% of the frame's width now, and the box shows that part alone.
    const missing = (1 - 3375 / 4000) / 2
    expect(at.left).toBeCloseTo((0.2 - missing) / (1 - 2 * missing), 4)
    expect(at.top).toBeCloseTo(0.1, 6)
    expect(at.height).toBeCloseTo(0.6, 6)
  })

  it('stands on its side under each preset too', async () => {
    const { store, small } = await drawn(wide({}), RAW_READY)
    small.size.value = { width: 1500, height: 1000 }
    shows.presets.value = true
    await flushPromises()
    const last = () => small.small.mock.lastCall![0].laid
    expect(last().width / last().height).toBeCloseTo(3 / 2, 2)
    const calls = small.small.mock.calls.length
    store.change({ turn: 1 }, 'press')
    await flushPromises()
    expect(small.small.mock.calls.length).toBeGreaterThan(calls)
    // Still 3:2, for the place on the panel is: a band across the photo as it stands now.
    expect(last().width / last().height).toBeCloseTo(3 / 2, 2)
    expect(Math.abs(last().matrix[0])).toBeLessThan(1e-9)
  })
})

describe('the camera’s own picture', () => {
  const wide = (preset: string | null) =>
    photo({
      preview_url: '/api/shots/3/preview',
      files: [sized(JPG, 6000, 3375), sized(DNG, 6000, 4000)],
      edit: shotEdit({ document: edit({ preset }) }),
    })

  it('lies over the RAW while the original is on show, in its own proportions', async () => {
    const { its, main } = await drawn(wide('Clean sky'), drawingWith(null))
    main.size.value = { width: 2048, height: 1365 }
    expect(its.camera.value).toBeNull()
    shows.original.value = true
    expect(its.camera.value?.url).toBe('/api/shots/3/preview')
    const { width, height } = its.camera.value!.box
    expect(width / height).toBeCloseTo(6000 / 3375, 3)
    expect(width).toBeLessThanOrEqual(ROOM.width)
    expect(height).toBeLessThanOrEqual(ROOM.height)
  })

  it('is not needed over a drawing of itself', async () => {
    const { its, main } = await drawn(wide(null), RAW_READY)
    main.size.value = { width: 2048, height: 1152 }
    shows.original.value = true
    expect(its.camera.value).toBeNull()
  })

  it('stands in for a drawing that failed, in crop mode too, and goes when it works', async () => {
    const { store, its, main } = await drawn(wide('Clean sky'), RAW_READY)
    main.state.value = { name: 'failed', error: new DrawingError('no_webgl', 'No.') }
    expect(its.camera.value?.url).toBe('/api/shots/3/preview')
    store.beginCrop()
    expect(its.camera.value).not.toBeNull()
    main.state.value = { name: 'ready' }
    expect(its.camera.value).toBeNull()
  })

  it('leaves the size of a failed drawing alone, for another one would draw it again', async () => {
    const { its, main } = await drawn(wide('Clean sky'), RAW_READY)
    main.size.value = { width: 2048, height: 1365 }
    const wanted = (): number => main.wanted({ width: 2048, height: 1365 })!.height
    const before = wanted()
    main.state.value = { name: 'failed', error: new DrawingError('not_loaded', 'No.') }
    // The notice in the panel takes a part of the stage.
    room.value = { width: 900, height: 300 }
    expect(wanted()).toBe(before)
    expect(its.camera.value!.box.height).toBeLessThanOrEqual(300)
    main.state.value = { name: 'loading', what: 'preset' }
    expect(wanted()).toBe(300)
  })

  it('is none for a photo without a preview', async () => {
    const { its, main } = await drawn(photo({ preview_url: null }), RAW_READY)
    main.state.value = { name: 'failed', error: new DrawingError('no_webgl', 'No.') }
    expect(its.camera.value).toBeNull()
  })
})

describe('the presets’ pictures', () => {
  it('are drawn while their tab is on show, and not again for a look at another tab', async () => {
    const { store, small } = await drawn(photo(), RAW_READY)
    small.size.value = { width: 2048, height: 1365 }
    await flushPromises()
    expect(small.small).not.toHaveBeenCalled()

    shows.presets.value = true
    await flushPromises()
    // "No preset" is the camera's own small picture.
    expect(small.small).toHaveBeenCalledTimes(2)
    shows.presets.value = false
    await nextTick()
    shows.presets.value = true
    await flushPromises()
    expect(small.small).toHaveBeenCalledTimes(2)

    store.change({ exposure: 5 }, 'press')
    await flushPromises()
    expect(small.small).toHaveBeenCalledTimes(5)
  })
})
