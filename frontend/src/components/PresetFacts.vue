<script setup lang="ts">
/**
 * What the check found in one photo: its two scores against their limits, the same photo with
 * no preset, and the kinds of colour that differ, or, with no scores, why there are none
 * (components/PresetsScreen/README.md). The reason and the hint are the server's words.
 */
import { computed } from 'vue'

import type { Preset, PresetCheck, PresetPhoto } from '@/api/types'
import * as copy from '@/lib/copy'
import { sentenceCase } from '@/lib/format'
import { passes, plainResult } from '@/lib/presets'

import ScoreMeter from './ScoreMeter.vue'

const props = defineProps<{ check: PresetCheck; preset: Preset; photo: PresetPhoto }>()

/** How many kinds of colour are named: the furthest off come first. */
const KINDS = 4

const { score, where, why } = copy.presets

const plain = computed(() => {
  if (props.preset.name === null || !props.photo.result) return null
  const result = plainResult(props.check, props.photo)
  if (result === null) return null
  const fine = passes(result, props.check.limits)
  const line = score.plain(result.typical.toFixed(1), result.worst.toFixed(1), fine)
  return fine && props.photo.state === 'fails' ? `${line} ${score.presetIsCause}` : line
})

const kinds = computed(() => (props.photo.result?.kinds ?? []).slice(0, KINDS))

/**
 * Why there are no scores: what is so, the server's reason, and what to do. Null when the reason
 * is the preset's: PresetReasons has said it.
 */
const missing = computed(() => {
  const { photo, preset } = props
  const { running } = props.check
  const says = (heading: string, fact: string | null, closing: string) => ({
    heading,
    fact: photo.reason ?? fact,
    closing: photo.hint ?? closing,
  })
  const shared = photo.reason === null ? photo.state === 'chart_missing' : true
  if (shared && preset.reason !== null && (photo.reason ?? preset.reason) === preset.reason) {
    return null
  }
  switch (photo.state) {
    case 'photo_missing':
      return says(why.photoMissing(photo.name, preset.name), null, why.photoMissingDo)
    case 'chart_missing':
      return says(why.chartMissing(preset.name), null, why.chartMissingDo)
    case 'waiting':
      return running
        ? says(why.rendering(photo.name), why.step[running], why.renderingDo)
        : says(why.waiting(photo.name), null, why.waitingDo)
    default:
      return says(why.notCompared(photo.name), null, '')
  }
})
</script>

<template>
  <template v-if="photo.result">
    <section class="grid max-w-[60ch] content-start gap-2" data-part="scores">
      <h3 class="caption text-ink-secondary">{{ score.heading }}</h3>
      <ScoreMeter
        :name="score.typical"
        :score="photo.result.typical"
        :limit="check.limits.typical"
        :badly="check.limits.badly.typical"
        :covers="score.typicalCovers"
      />
      <ScoreMeter
        :name="score.worst"
        :score="photo.result.worst"
        :limit="check.limits.worst"
        :badly="check.limits.badly.worst"
        :covers="score.worstCovers"
      />
      <p v-if="plain" class="caption text-ink-secondary" data-part="plain">{{ plain }}</p>
    </section>
    <section class="grid max-w-[60ch] content-start gap-2" data-part="where">
      <h3 class="caption text-ink-secondary">{{ where.heading }}</h3>
      <dl class="grid gap-1">
        <div v-for="kind in kinds" :key="kind.name">
          <dt>{{ sentenceCase(kind.name) }}</dt>
          <dd class="flex justify-between gap-2">
            <span class="caption text-ink-secondary">{{
              kind.typical >= 1 && kind.direction ? where.way(kind.direction) : ''
            }}</span><span class="code">{{ kind.typical.toFixed(1) }}</span>
          </dd>
        </div>
      </dl>
      <p class="caption text-ink-secondary">{{ where.note }}</p>
    </section>
  </template>
  <section
    v-else-if="missing"
    class="grid max-w-[60ch] content-start gap-1 wrap-anywhere"
    data-part="why"
  >
    <h3 class="label">{{ missing.heading }}</h3>
    <p v-if="missing.fact" data-part="reason">{{ missing.fact }}</p>
    <p v-if="missing.closing" data-part="hint">{{ missing.closing }}</p>
  </section>
</template>
