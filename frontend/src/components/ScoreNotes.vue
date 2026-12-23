<script setup lang="ts">
/**
 * What the scores leave out, or what they mean (components/PresetsScreen/README.md). Both are
 * the same for every preset.
 */
import FactList from '@/components/FactList.vue'
import * as copy from '@/lib/copy'

defineProps<{ about: 'left-out' | 'means' }>()

const { leftOut, means } = copy.presets
</script>

<template>
  <section class="grid max-w-[60ch] content-start gap-1" :data-part="`scores-${about}`">
    <template v-if="about === 'left-out'">
      <h3 class="label">{{ leftOut.heading }}</h3>
      <FactList :items="leftOut.items" :closing="leftOut.closing" />
    </template>
    <template v-else>
      <h3 class="label">{{ means.heading }}</h3>
      <p>{{ means.lead }}</p>
      <dl class="grid gap-0.5">
        <div
          v-for="[score, words] in means.scale"
          :key="score"
          class="grid grid-cols-[56px_1fr] gap-2"
        >
          <dt class="code">{{ score }}</dt>
          <dd>{{ words }}</dd>
        </div>
      </dl>
      <p class="mt-0.5">{{ means.when }}</p>
      <FactList :items="means.items" />
      <p class="caption text-ink-secondary">{{ means.measure }}</p>
    </template>
  </section>
</template>
