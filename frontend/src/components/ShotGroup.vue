<script setup lang="ts">
/**
 * One group of shots on a band of film, under a one-line header
 * (components/ShotGroup/README.md). The band and its sprocket holes are drawn in
 * styles/main.css (.shot-group) and never named on screen. While the kept photos show alone there is
 * no group: `loose` takes its name away, and the stylesheet its band and its header.
 */
import type { Section } from '@/lib/sections'
import type { ShotNote } from '@/stores/sheet'

import ShotTile from './ShotTile.vue'

defineProps<{
  section: Section
  focusedId: number | null
  notes?: ReadonlyMap<number, ShotNote>
  loose?: boolean
}>()
const emit = defineEmits<{ pick: [id: number]; open: [id: number]; retry: [id: number] }>()
</script>

<template>
  <section
    class="shot-group"
    :style="{ '--n': section.shots.length }"
    :aria-labelledby="loose ? undefined : section.key"
  >
    <header class="col-[1/-1] flex flex-wrap items-baseline gap-x-2">
      <h2 :id="section.key" class="title-3">{{ section.title }}</h2>
      <span class="caption text-ink-secondary">{{ section.meta }}</span>
      <!-- The scoring weights' preview: the suggestion this group would get, before any save. -->
      <span v-if="section.move" class="caption text-ink" data-part="pick-move">{{
        section.move
      }}</span>
    </header>
    <ShotTile
      v-for="shot in section.shots"
      :key="shot.id"
      :shot="shot"
      :ranked="section.ranked"
      :alone="section.alone"
      :focused="shot.id === focusedId"
      :refused="notes?.get(shot.id)?.refused"
      :set-aside="notes?.get(shot.id)?.setAside"
      :deleted="notes?.get(shot.id)?.deleted"
      @pick="emit('pick', $event)"
      @open="emit('open', $event)"
      @retry="emit('retry', $event)"
    />
  </section>
</template>
