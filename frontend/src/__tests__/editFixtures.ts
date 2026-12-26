/** One photo with its files and its edit, and how far its RAW file is, for the Edit view's specs. */
import type { EditDocument, EditResult, RawFile, ShotEdit, ShotFile, ShotFull } from '@/api/types'
import type { Drawing } from '@/lib/drawing'
import { NO_EDIT } from '@/lib/edit'
import { NO_LOOK } from '@/lib/tone'

import { shot } from './fixtures'

export const ROLL = '2026-12-11_demo_01'

export const file = (
  id: number,
  kind: ShotFile['kind'],
  format: string,
  name: string,
): ShotFile => ({
  id,
  path: name,
  name,
  kind,
  format,
  size: 1000,
  stage: 'inbox',
  sha256: '',
  metadata: {
    capture_time: null,
    utc_offset_minutes: null,
    make: 'Demo',
    model: 'Demo Camera',
    width: 6000,
    height: 4000,
    duration_seconds: null,
    codec: null,
    content_identifier: null,
    extra: {},
  },
})

export const edit = (some: Partial<EditDocument> = {}): EditDocument => ({ ...NO_EDIT, ...some })

export const shotEdit = (some: Partial<ShotEdit> = {}): ShotEdit => ({
  version: null,
  document: edit(),
  reads: 1,
  presets: ['Clean sky', 'Warm evening'],
  presets_off: null,
  preset_missing: false,
  frame: { width: 6000, height: 4000 },
  ...some,
})

/** Shot 3 of the demo roll, a RAW and a JPG. */
export const photo = (its: Partial<ShotFull> = {}): ShotFull =>
  ({
    ...shot(3),
    roll: ROLL,
    make: 'Demo',
    model: 'Demo Camera',
    files: [file(1, 'rendered', 'jpeg', 'DEMO0003.JPG'), file(2, 'raw', 'dng', 'DEMO0003.DNG')],
    analysis: null,
    edit: shotEdit(),
    ...its,
  }) as ShotFull

export const raw = (its: Partial<RawFile> = {}): RawFile => ({
  state: 'waiting',
  file: 'DEMO0003.DNG',
  analysis: null,
  reason: null,
  picture: null,
  drawing: null,
  ...its,
})

const look = (preset: string | null, black_point = 0): Drawing['looks'][number] => ({
  preset,
  lut: preset === null ? null : `/api/luts/${preset}`,
  look: { ...NO_LOOK, black_point },
  stops: 0,
  contrast: 1,
})
export const RAW_READY = raw({
  state: 'ready',
  picture: { url: '/api/shots/3/raw/picture', width: 2048, height: 1365 },
  drawing: {
    tones: { light: 0, spread: 1 },
    place: { left: 0, top: 0, width: 1, height: 1 },
    looks: [look(null), look('Clean sky'), look('Warm evening', 20)],
    place_reason: null,
    looks_problem: null,
  },
})

export const answer = (document: EditDocument, version: string | null): EditResult => ({
  roll: ROLL,
  shot_id: 3,
  action: 'a1',
  edit: shotEdit({ version, document }),
  undoable: 1,
})
