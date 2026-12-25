<script setup lang="ts">
/**
 * A preset's photos as one row of small pictures, each with its name and its result
 * (components/PhotoRow/README.md, mockup 261225-preset-verdict, B). What doesn't fit scrolls
 * sideways, and the photo on screen is always scrolled into view.
 */
import { onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'

import type { Preset, PresetState } from '@/api/types'
import * as copy from '@/lib/copy'
import { pictureUrl } from '@/lib/presets'
import { toneStyle } from '@/lib/tone'
import { usePictureTonesStore } from '@/stores/pictureTones'

import VerdictTag from './VerdictTag.vue'

const props = defineProps<{
  preset: Preset
  /** Which photo is on screen. */
  at: number
  running: boolean
}>()
const emit = defineEmits<{ photo: [at: number] }>()

const tones = usePictureTonesStore()

/**
 * The results whose small picture didn't load, by key: they get the empty place. A new result has
 * a new key, so its picture is asked for. The others get one more try when the check ends, and not
 * with each answer of a running one, which comes every 5 seconds.
 */
const lost = ref(new Set<string>())
watch(
  () => props.running,
  (running) => {
    if (!running) lost.value.clear()
  },
)

/** What needs no second look is quiet. The other words count as failing. */
const QUIET: readonly PresetState[] = ['passes', 'waiting']

const row = useTemplateRef<HTMLElement>('row')

/** At once and not smoothly: whoever steps through the photos would wait for it every time. */
function bring(one: HTMLElement | null | undefined): void {
  const box = row.value
  if (!box || !one) return
  const { offsetLeft: left, offsetWidth: width } = one
  if (left < box.scrollLeft || left + width > box.scrollLeft + box.clientWidth) {
    box.scrollLeft = left - (box.clientWidth - width) / 2
  }
}

const show = (): void => bring(row.value?.querySelector<HTMLElement>('[aria-pressed="true"]'))

/**
 * By Tab, a browser leaves a photo that is cut off at the edge where it is. A pointer's press
 * focuses too, and moving the photo under it would lose the click.
 */
function focused(event: FocusEvent): void {
  const one = (event.target as HTMLElement).closest('button')
  if (one?.matches(':focus-visible')) bring(one)
}

// By what is shown, and not by the answer: a running check brings a new one every 5 seconds,
// which must not take the row from under a hand that scrolls it.
watch(() => [props.preset.id, props.at, props.preset.photos[props.at]?.name].join('/'), show, {
  flush: 'post',
})

let width = 0
/** A phone that is turned. Its address bar comes and goes too, and changes the height alone. */
function resized(): void {
  if (window.innerWidth === width) return
  width = window.innerWidth
  show()
}
onMounted(() => {
  width = window.innerWidth
  show()
  window.addEventListener('resize', resized)
})
onBeforeUnmount(() => window.removeEventListener('resize', resized))
</script>

<template>
  <!-- The padding keeps the focus ring of a photo inside what the row shows. -->
  <div
    ref="row"
    class="relative -mx-1 flex min-w-0 gap-1 overflow-x-auto p-1 [scrollbar-width:thin] max-sm:[scrollbar-width:none]"
    role="group"
    :aria-label="copy.presets.photos"
    data-part="photo-row"
    @focusin="focused"
  >
    <button
      v-for="(photo, index) in preset.photos"
      :key="index"
      type="button"
      class="hover:bg-tile aria-pressed:bg-tile aria-pressed:border-control-border grid flex-none cursor-pointer justify-items-center gap-0.5 rounded-sm border border-transparent p-1"
      :aria-pressed="index === at ? 'true' : 'false'"
      data-part="photo"
      @click="emit('photo', index)"
    >
      <span
        class="block h-14 w-21 overflow-hidden rounded-xs"
        :class="{
          'border-control-border border': !photo.result || lost.has(photo.result.key),
        }"
        data-part="small"
      >
        <!-- By key, so that a photo never shows the picture of another while its own loads. -->
        <img
          v-if="photo.result && !lost.has(photo.result.key)"
          :key="photo.result.key"
          class="block size-full object-contain"
          :style="toneStyle(preset.look, tones.endsOf(photo.result.key))"
          :src="pictureUrl(photo.result.key, 'small')"
          alt=""
          draggable="false"
          @error="lost.add(photo.result.key)"
        />
      </span>
      <span class="code-small max-w-21 truncate">{{ photo.name }}</span>{{ ' ' }}
      <span class="flex h-4.5 items-center">
        <VerdictTag
          v-if="photo.state === 'fails'"
          :state="photo.state"
          :word="copy.presets.photoWord(photo, running)"
        />
        <span
          v-else
          class="caption whitespace-nowrap"
          :class="QUIET.includes(photo.state) ? 'text-ink-secondary' : 'text-ink'"
          data-part="verdict"
          >{{ copy.presets.photoWord(photo, running) }}</span
        >
      </span>
    </button>
  </div>
</template>
