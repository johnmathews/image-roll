import type { Group, RollDetail, RollHead, Shot } from '@/api/types'

let nextGroupId = 100

export function shot(id: number, overrides: Partial<Shot> = {}): Shot {
  return {
    id,
    key: `DCIM/100DEMO/DEMO${String(id).padStart(4, '0')}`,
    name: `DEMO${String(id).padStart(4, '0')}`,
    frame: id,
    shape: 'raw+rendered',
    decision: 'undecided',
    outcome: null,
    capture_time: '2026-12-11T13:35:00.600000',
    format_label: 'RAW+JPG',
    formats: [
      { kind: 'rendered', format: 'jpeg' },
      { kind: 'raw', format: 'dng' },
    ],
    duration_seconds: null,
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
    counts: { shots: 0, kept: 0, not_kept: 0, deleted: 0, videos: 0 },
    upload: { status: 'none', reason: null },
    closed: false,
    retention_days: 14,
    set_aside: null,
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
      counts: { shots: 8, kept: 0, not_kept: 8, deleted: 0, videos: 2 },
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
