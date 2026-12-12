/** The contact sheet's groups as it draws them: the analysis groups, then what analysis left out. */
import type { Group, Shot } from '@/api/types'

import * as copy from './copy'
import { clock } from './format'
import { isVideo } from './navigation'

/** The most columns a group spans. The sheet has five. */
export const MAX_SPAN = 5

export interface Section {
  key: string
  title: string
  meta: string
  shots: Shot[]
  /** How many of the sheet's columns the group spans on a wide screen. */
  span: number
  /** How many of its shots have a rank: the "5" in "2 of 5". */
  ranked: number
  /** The middle of the detail view's "Group 8 · Similar · shot 1 of 4". Null where there is none. */
  kind: string | null
}

const span = (shots: readonly Shot[]): number => Math.max(1, Math.min(MAX_SPAN, shots.length))

export function buildSections(groups: readonly Group[], notScored: readonly Shot[]): Section[] {
  const sections: Section[] = groups.map((group) => ({
    key: `group-${group.id}`,
    title: copy.group.name(group.position),
    meta: copy.group.meta(group.kind, group.shots.length, clock(group.capture_time)),
    shots: group.shots,
    span: span(group.shots),
    ranked: group.shots.filter((shot) => shot.analysis?.rank != null).length,
    kind: copy.group.kind(group.kind),
  }))
  const waiting = notScored.filter((shot) => !isVideo(shot))
  if (waiting.length > 0) {
    sections.push({
      key: 'waiting',
      title: copy.group.waiting,
      meta: copy.group.waitingMeta(waiting.length),
      shots: waiting,
      span: span(waiting),
      ranked: 0,
      kind: null,
    })
  }
  const videos = notScored.filter(isVideo)
  if (videos.length > 0) {
    sections.push({
      key: 'videos',
      title: copy.group.videos,
      meta: copy.group.videosMeta(videos.length),
      shots: videos,
      span: span(videos),
      ranked: 0,
      kind: null,
    })
  }
  return sections
}
