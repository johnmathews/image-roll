<script setup lang="ts">
/**
 * The filters that draw a preset's look on its pictures (ADR-0039, ADR-0041, ADR-0042). A page has
 * this once, for the preset on screen, and each picture points at its own with `toneStyle`
 * (lib/tone.ts). Without a black or a white point all photos share one filter. With one each
 * photo has its own, for it starts from the photo's own tones. It is moved out of sight and never
 * `display: none`, with which some browsers leave the picture out too.
 *
 * With `clipping` a filter shows the clipped tones in the photo's place: pure black, pure white,
 * and between two greys all that is not clipped (components/ClippingControls/README.md). A pixel
 * that keeps any of its three colours is not black, and only one with all three at the top is
 * white, so each is a sum of the three with 0 and 1 as its ends.
 */
import { computed } from 'vue'

import type { PresetLook } from '@/api/types'
import { MATRICES, clippingTables } from '@/lib/clipping'
import { type Ends, changes, clippingId, filterId, tableOf } from '@/lib/tone'

const props = withDefaults(
  defineProps<{
    look: PresetLook | null
    /** Where the tones of each photo on screen end, and null for one that is not read. */
    ends?: readonly (Ends | null)[]
    clipping?: boolean
  }>(),
  { ends: () => [null], clipping: false },
)

/** One for each look a photo has here: photos with the same filter share it. */
const filters = computed(() => {
  const { look, clipping } = props
  const made = new Map<string, { id: string; values: string; kept: string; white: string }>()
  if (look === null) return []
  for (const ends of props.ends) {
    const id = clipping ? clippingId(look, ends) : filterId(look, ends)
    if (made.has(id) || !(clipping || changes(look, ends))) continue
    const tables = clipping ? clippingTables(look, ends) : { kept: '', white: '' }
    made.set(id, { id, values: tableOf(look, ends), ...tables })
  }
  return [...made.values()]
})
const COLOURS = ['feFuncR', 'feFuncG', 'feFuncB'] as const
</script>

<template>
  <svg width="0" height="0" class="absolute" aria-hidden="true" focusable="false">
    <defs>
      <filter
        v-for="(each, at) in filters"
        :id="each.id"
        :key="at"
        x="0"
        y="0"
        width="100%"
        height="100%"
        color-interpolation-filters="sRGB"
      >
        <feComponentTransfer result="after">
          <component
            :is="colour"
            v-for="colour in COLOURS"
            :key="colour"
            type="table"
            :tableValues="each.values"
          />
        </feComponentTransfer>
        <template v-if="clipping">
          <feColorMatrix in="after" :values="MATRICES.grey" result="grey" />
          <feComponentTransfer in="SourceGraphic">
            <component
              :is="colour"
              v-for="colour in COLOURS"
              :key="colour"
              type="table"
              :tableValues="each.kept"
            />
          </feComponentTransfer>
          <feColorMatrix :values="MATRICES.any" result="kept" />
          <feComponentTransfer in="SourceGraphic">
            <component
              :is="colour"
              v-for="colour in COLOURS"
              :key="colour"
              type="table"
              :tableValues="each.white"
            />
          </feComponentTransfer>
          <feColorMatrix :values="MATRICES.all" result="white" />
          <feComposite in="grey" in2="kept" operator="arithmetic" k1="1" result="cut" />
          <feComposite in="cut" in2="white" operator="arithmetic" k2="1" k3="1" />
        </template>
      </filter>
    </defs>
  </svg>
</template>
