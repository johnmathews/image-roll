<script setup lang="ts">
/**
 * This photo under every preset, to choose one by looking (components/PresetChoice/README.md). The
 * pictures come from the view, which draws them. An empty place stands for one that is not there
 * yet, and while the RAW file is not ready every choice is off.
 */
import { computed, nextTick, onMounted, useTemplateRef, watch } from 'vue'

import * as copy from '@/lib/copy'
import { radioStep } from '@/lib/radio'

const props = defineProps<{
  /** The presets by name, after "No preset", which is null. */
  presets: readonly (string | null)[]
  chosen: string | null
  /** The small pictures: drawn ones, or the address of the camera's own. */
  pictures: ReadonlyMap<string | null, ImageData | string>
  /** The photo's quarter turns. A drawn picture has them, and the camera's own gets them here. */
  turn: number
  off: boolean
}>()
const emit = defineEmits<{ choose: [preset: string | null] }>()

/** The one that Tab reaches: the chosen one, or the first when the chosen one is gone. */
const stop = computed(() =>
  props.presets.includes(props.chosen) ? props.chosen : (props.presets[0] ?? null),
)

const group = useTemplateRef<HTMLElement>('group')
const chosenOne = (): HTMLElement | null =>
  group.value?.querySelector<HTMLElement>('[aria-checked="true"]') ?? null

/** Puts a drawn picture on its canvas. `Element` is null when the canvas goes. */
function paint(canvas: unknown, picture: ImageData): void {
  if (!(canvas instanceof HTMLCanvasElement) || painted.get(canvas) === picture) return
  painted.set(canvas, picture)
  canvas.width = picture.width
  canvas.height = picture.height
  canvas.getContext('2d')?.putImageData(picture, 0, 0)
}
const painted = new WeakMap<HTMLCanvasElement, ImageData>()
const drawn = (preset: string | null): ImageData | null => {
  const picture = props.pictures.get(preset)
  return picture === undefined || typeof picture === 'string' ? null : picture
}
const address = (preset: string | null): string | null => {
  const picture = props.pictures.get(preset)
  return typeof picture === 'string' ? picture : null
}

/** On its side, a picture that fills the 3:2 place has the place's height for its width. */
const upTurned = computed(() => ({
  rotate: `${props.turn * 90}deg`,
  ...(props.turn % 2 === 1 ? { width: `${200 / 3}%`, height: '150%' } : {}),
}))

function onKeydown(event: KeyboardEvent): void {
  if (props.off) return
  const to = radioStep(event, props.presets.indexOf(props.chosen), props.presets.length)
  if (to === null) return
  event.preventDefault()
  emit('choose', props.presets[to]!)
  void nextTick(() => chosenOne()?.focus({ preventScroll: true }))
}

const show = (): void => chosenOne()?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
onMounted(show)
watch(() => props.chosen, show, { flush: 'post' })
</script>

<template>
  <!-- eslint-disable-next-line vuejs-accessibility/interactive-supports-focus -->
  <div
    ref="group"
    class="grid grid-cols-2 gap-1 p-1 max-sm:auto-cols-[106px] max-sm:grid-flow-col max-sm:grid-cols-none max-sm:overflow-x-auto max-sm:overflow-y-hidden max-sm:[scrollbar-width:none]"
    role="radiogroup"
    :aria-label="copy.edit.preset"
    data-part="presets"
    @keydown="onKeydown"
  >
    <button
      v-for="preset in presets"
      :key="preset ?? ''"
      type="button"
      role="radio"
      class="group aria-checked:border-ink aria-checked:bg-tile enabled:hover:bg-tile text-ink grid min-w-0 cursor-pointer gap-0.5 rounded-sm border border-transparent bg-transparent p-1 text-left disabled:cursor-not-allowed"
      :aria-checked="preset === chosen ? 'true' : 'false'"
      :tabindex="preset === stop ? 0 : -1"
      :disabled="off"
      data-part="preset"
      :data-preset="preset ?? ''"
      @click="emit('choose', preset)"
    >
      <span
        class="grid aspect-3/2 place-items-center overflow-hidden rounded-xs"
        :class="pictures.has(preset) ? '' : 'shadow-[inset_0_0_0_1px_var(--line)]'"
        data-part="preset-photo"
      >
        <img
          v-if="address(preset)"
          :src="address(preset)!"
          alt=""
          draggable="false"
          class="block size-full max-w-none object-cover"
          :style="turn === 0 ? undefined : upTurned"
        />
        <canvas
          v-else-if="drawn(preset)"
          :ref="(canvas) => paint(canvas, drawn(preset)!)"
          class="block size-full"
          aria-hidden="true"
        ></canvas>
      </span>
      <span class="caption truncate group-disabled:opacity-40">{{
        preset ?? copy.edit.noPreset
      }}</span>
    </button>
  </div>
</template>
