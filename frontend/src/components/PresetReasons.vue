<script setup lang="ts">
/**
 * Why the preset on screen passes or fails, or why it has no verdict
 * (components/PresetsScreen/README.md): the reasons as a list, what decides it first, then what
 * the check remarks on its chart. "No preset" is not judged as one, so it only says what is
 * wrong with it. The reason, the hint and the remarks are the server's words.
 */
import { computed } from 'vue'

import type { Preset, PresetCheck, PresetPhoto } from '@/api/types'
import * as copy from '@/lib/copy'
import { tallyOf } from '@/lib/presets'

import FactList from './FactList.vue'

const props = defineProps<{ check: PresetCheck; preset: Preset }>()

/** How many bad photos are named. The row of photos shows the rest. */
const NAMED = 3

const { reasons: R, score, why } = copy.presets

function fault(photo: PresetPhoto): string[] {
  const { result } = photo
  if (result === null) return []
  const { badly } = props.check.limits
  return result.typical > badly.typical
    ? [R.badly(photo.name, score.typical, result.typical.toFixed(1), badly.typical)]
    : [R.badly(photo.name, score.worst, result.worst.toFixed(1), badly.worst)]
}

function reasonsOf(preset: Preset): string[] {
  const { failing, uncompared, missing, waiting, badly } = tallyOf(preset)
  const { count, not_passing: out, may_fail } = preset
  const soFar = waiting > 0
  const may = R.may(may_fail, count)
  const items: string[] = []
  if (soFar) items.push(R.done(count - waiting, count))
  if (badly.length > 0) {
    items.push(...badly.slice(0, NAMED).flatMap(fault))
    if (badly.length > NAMED) items.push(R.moreBadly(badly.length - NAMED))
    items.push(R.noneMay)
  }
  if (uncompared + missing > 0) {
    if (failing > 0) items.push(R.failing(failing, soFar))
    if (uncompared > 0) items.push(R.uncompared(uncompared))
    if (missing > 0) items.push(R.missing(missing))
    items.push(`${R.makes(out)} ${may}`)
  } else if (failing > badly.length || badly.length === 0 || out > may_fail) {
    items.push(`${R.failing(failing, soFar)} ${may}`)
  }
  if (badly.length === 0) items.push(R.noneBadly(soFar))
  return items
}

const says = computed((): copy.ListCopy | null => {
  const { preset, check } = props
  const name = preset.name ?? copy.presets.noPreset
  const list = (heading: string, items: (string | null)[], closing?: string | null) => ({
    heading,
    items: [...items.filter((item) => item !== null), ...preset.remarks],
    closing: closing ?? undefined,
  })
  if (preset.photos.length === 0) {
    if (preset.state !== 'waiting') return list(why.noPhotos(name), [preset.reason], preset.hint)
    return check.running
      ? list(why.nothingYet, [why.step[check.running]], why.renderingDo)
      : list(why.nothingYet, [], why.waitingDo)
  }
  if (preset.reason !== null) return list(R.none(name), [preset.reason], preset.hint)
  if (preset.name === null) return null
  const heading = preset.verdict === null ? R.notYet(name) : R[preset.verdict](name)
  return list(heading, reasonsOf(preset))
})
</script>

<template>
  <section
    v-if="says"
    class="grid max-w-[60ch] content-start gap-1 wrap-anywhere"
    data-part="reasons"
  >
    <h3 class="label">{{ says.heading }}</h3>
    <FactList :items="says.items" :closing="says.closing" />
  </section>
</template>
