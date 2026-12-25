<script setup lang="ts">
/**
 * All photos of a preset, each as a pair: Lightroom's version above image-roll's with the changes
 * (components/PhotoPairs/README.md, mockup 261225-preset-sliders, B). The server makes these
 * pictures smaller: 15 whole ones of each version would be some 45 MB.
 */
import { ref, useTemplateRef, watch } from 'vue'

import type { PresetLook, PresetPhoto } from '@/api/types'
import * as copy from '@/lib/copy'
import { pictureUrl } from '@/lib/presets'
import { toneStyle } from '@/lib/tone'
import { usePictureTonesStore } from '@/stores/pictureTones'

import VerdictTag from './VerdictTag.vue'

const props = defineProps<{
  photos: PresetPhoto[]
  running: boolean
  /** The look as the pictures show it. The view draws its ToneFilter. */
  look: PresetLook
  /** True while image-roll's pictures show their clipped tones. */
  clipping: boolean
}>()
const emit = defineEmits<{ open: [at: number] }>()

const P = copy.presets
const tones = usePictureTonesStore()
const KINDS = ['lightroom-reduced', 'ours-reduced'] as const

/** The results with a picture that didn't load, by key. They are asked for again as a check ends. */
const lost = ref(new Set<string>())
watch(
  () => props.running,
  (running) => {
    if (!running) lost.value.clear()
  },
)

const group = useTemplateRef<HTMLElement>('group')
defineExpose({
  /** The way back from an open photo: the focus is on its pair, in view. */
  focus: (at: number): void =>
    group.value?.querySelectorAll<HTMLElement>('[data-part="pair"]')[at]?.focus(),
})
</script>

<template>
  <div
    ref="group"
    class="grid grid-cols-2 gap-1 sm:gap-2 min-[1024px]:grid-cols-3"
    role="group"
    :aria-label="P.photos"
    data-part="pairs"
  >
    <button
      v-for="(photo, at) in photos"
      :key="at"
      type="button"
      class="hover:bg-tile grid min-w-0 cursor-pointer content-start gap-0.5 rounded-sm border border-transparent p-1 text-left"
      :aria-label="P.define.pair(photo.name, P.photoWord(photo, running))"
      data-part="pair"
      @click="emit('open', at)"
    >
      <span
        v-for="kind in KINDS"
        :key="kind"
        class="block aspect-3/2 w-full overflow-hidden rounded-xs"
        :class="{ 'border-control-border border': !photo.result || lost.has(photo.result.key) }"
        data-part="pair-picture"
      >
        <!-- By key, so that a photo never shows the picture of another while its own loads. -->
        <img
          v-if="photo.result && !lost.has(photo.result.key)"
          :key="photo.result.key"
          class="block size-full object-contain"
          :style="
            kind === 'ours-reduced'
              ? toneStyle(look, tones.endsOf(photo.result.key), clipping)
              : undefined
          "
          :src="pictureUrl(photo.result.key, kind)"
          alt=""
          loading="lazy"
          decoding="async"
          draggable="false"
          @error="lost.add(photo.result.key)"
        />
      </span>
      <span class="flex min-h-5 flex-wrap items-center justify-between gap-x-1 gap-y-0.5">
        <span class="code-small min-w-0 truncate">{{ photo.name }}</span>{{ ' ' }}
        <VerdictTag
          v-if="photo.state === 'fails'"
          :state="photo.state"
          :word="P.photoWord(photo, running)"
        />
        <span
          v-else
          class="caption"
          :class="photo.state === 'passes' || photo.state === 'waiting' ? 'text-ink-secondary' : ''"
          data-part="verdict"
          >{{ P.photoWord(photo, running) }}</span
        >
      </span>
    </button>
  </div>
</template>
