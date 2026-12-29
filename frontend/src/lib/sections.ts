/** The contact sheet's groups as it draws them: the analysis groups, then what analysis left out. */
import type { Group, Shot } from '@/api/types'

import * as copy from './copy'
import { clock } from './format'
import { isVideo } from './navigation'

export interface Section {
  key: string
  title: string
  meta: string
  shots: Shot[]
  /** How many of its shots have a rank: the "5" in "2 of 5". */
  ranked: number
  /** True for a group of one shot, whatever part of a group shows: that shot is not "Suggested". */
  alone: boolean
  /** The middle of the detail view's "Group 8 · Similar · shot 1 of 4". Null where there is none. */
  kind: string | null
  /** When the group's first shot was taken: "14:02". Null where there is none. */
  time: string | null
  /**
   * While the scoring weights' preview moves the group's suggestion: "The suggestion moves from
   * shot 3 to shot 2" (lib/tuning.ts). Absent otherwise.
   */
  move?: string
}

/**
 * The sections with only the shots that pass `only`, and without the sections left empty. Each
 * says how many of its shots show: "Burst · 3 of 6 shots · 14:02". A rank stays "4 of 6".
 */
export function onlyShots(sections: readonly Section[], only: (shot: Shot) => boolean): Section[] {
  return sections
    .map((section) => {
      const shots = section.shots.filter(only)
      return {
        ...section,
        shots,
        meta: copy.group.metaShowing(
          section.kind,
          shots.length,
          section.shots.length,
          section.time,
        ),
      }
    })
    .filter((section) => section.shots.length > 0)
}

export function buildSections(groups: readonly Group[], notScored: readonly Shot[]): Section[] {
  const sections: Section[] = groups.map((group) => ({
    key: `group-${group.id}`,
    title: copy.group.name(group.position),
    meta: copy.group.meta(group.kind, group.shots.length, clock(group.capture_time)),
    shots: group.shots,
    ranked: group.shots.filter((shot) => shot.analysis?.rank != null).length,
    alone: group.shots.length === 1,
    kind: copy.group.kind(group.kind),
    time: clock(group.capture_time),
  }))
  const waiting = notScored.filter((shot) => !isVideo(shot))
  if (waiting.length > 0) {
    sections.push({
      key: 'waiting',
      title: copy.group.waiting,
      meta: copy.group.waitingMeta(waiting.length),
      shots: waiting,
      ranked: 0,
      alone: false,
      kind: null,
      time: null,
    })
  }
  const videos = notScored.filter(isVideo)
  if (videos.length > 0) {
    sections.push({
      key: 'videos',
      title: copy.group.videos,
      meta: copy.group.videosMeta(videos.length),
      shots: videos,
      ranked: 0,
      alone: false,
      kind: null,
      time: null,
    })
  }
  return sections
}
