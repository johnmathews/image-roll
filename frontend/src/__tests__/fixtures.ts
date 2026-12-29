import type { Group, ProgressRun, RollDetail, RollHead, Shot } from '@/api/types'

let nextGroupId = 100

export function shot(id: number, overrides: Partial<Shot> = {}): Shot {
  return {
    id,
    key: `DCIM/100DEMO/DEMO${String(id).padStart(4, '0')}`,
    name: `DEMO${String(id).padStart(4, '0')}`,
    frame: id,
    shape: 'raw+rendered',
    decision: 'undecided',
    rating: null,
    viewed: overrides.decision === 'keep',
    outcome: null,
    capture_time: '2026-12-11T13:35:00.600000',
    format_label: 'RAW+JPG',
    formats: [
      { kind: 'rendered', format: 'jpeg' },
      { kind: 'raw', format: 'dng' },
    ],
    duration_seconds: null,
    resolution: null,
    analysis: {
      position: 0,
      rank: 1,
      score: 90,
      reasons: [],
      suggestion: 'none',
      suggestion_reason: null,
      has_preview: true,
      no_preview_reason: null,
    },
    thumb_url: `/api/shots/${id}/preview?size=thumb`,
    preview_url: `/api/shots/${id}/preview?size=preview`,
    ...overrides,
  }
}

export function video(id: number, overrides: Partial<Shot> = {}): Shot {
  return shot(id, {
    shape: 'video',
    format_label: 'MOV',
    formats: [{ kind: 'video', format: 'mov' }],
    duration_seconds: 42,
    analysis: null,
    thumb_url: null,
    preview_url: null,
    ...overrides,
  })
}

export function group(position: number, shots: Shot[], overrides: Partial<Group> = {}): Group {
  return {
    id: nextGroupId++,
    position,
    kind: shots.length === 1 ? 'single' : 'burst',
    capture_time: '2026-12-11T14:02:00',
    pick_shot_id: null,
    shots,
    ...overrides,
  }
}

export function rollHead(overrides: Partial<RollHead> = {}): RollHead {
  return {
    name: '2026-12-11_demo_01',
    source: 'demo',
    state: 'analysed',
    reviewable: true,
    created_at: '2026-12-12T00:41:07.123456+00:00',
    counts: { shots: 0, kept: 0, not_kept: 0, not_viewed: 0, deleted: 0, videos: 0 },
    upload: { status: 'none', reason: null },
    closed: false,
    retention_days: 14,
    set_aside: null,
    not_in_immich: null,
    undoable: 0,
    ...overrides,
  }
}

/**
 * A roll of three groups and two videos. In reading order the shots are
 * 3, 4, 2 (a burst, best first), 7 (a single), 10, 11 (similar), then the videos 18 and 38.
 */
export function demoRoll(overrides: Partial<RollHead> = {}): RollDetail {
  return {
    roll: rollHead({
      counts: { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 },
      ...overrides,
    }),
    groups: [
      group(0, [shot(3), shot(4), shot(2)]),
      group(1, [shot(7)]),
      group(2, [shot(10), shot(11)], { kind: 'similar' }),
    ],
    not_scored: [video(18), video(38)],
  }
}

/** A running ingest of the card of 2026-12-13, copying: GET /api/progress's shape. */
export function ingestRun(overrides: Partial<ProgressRun> = {}): ProgressRun {
  return {
    run_id: '20261213T095000Z-ingest-3f2a1c',
    kind: 'ingest',
    source_label: 'card-sdb1',
    source_path: '/run/image-roll/card-sdb1',
    roll: null,
    started_at: '2026-12-13T09:50:00+00:00',
    updated_at: '2026-12-13T09:59:59+00:00',
    ended_at: null,
    phase: 'copying',
    files_done: 81,
    files_total: 1844,
    bytes_done: 4_800_000_000,
    bytes_total: 109_000_000_000,
    later_files: 1844,
    later_bytes: 0,
    bytes_per_second: 85_000_000,
    files_per_second: 1.4,
    error: null,
    stalled: false,
    eta_seconds: 1318,
    card_removable: false,
    card_unmounts: true,
    ...overrides,
  }
}

/** A running analysis: shots in `files_*`, and nothing about a card. */
export function analysisRun(overrides: Partial<ProgressRun> = {}): ProgressRun {
  return {
    ...ingestRun(),
    run_id: '20261213T100200Z-analysis-9b1d0e',
    kind: 'analysis',
    source_label: null,
    source_path: null,
    started_at: '2026-12-13T10:02:00+00:00',
    updated_at: '2026-12-13T10:03:00+00:00',
    phase: 'analysing',
    files_done: 412,
    files_total: 936,
    bytes_done: null,
    bytes_total: null,
    later_files: 0,
    bytes_per_second: null,
    files_per_second: 1.56,
    eta_seconds: 336,
    card_removable: null,
    card_unmounts: null,
    ...overrides,
  }
}
