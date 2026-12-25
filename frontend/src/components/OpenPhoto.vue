<script setup lang="ts">
/**
 * One photo of a preset, large, while its look changes (components/DefineScreen/README.md, "One
 * photo open"): Lightroom's version at the left and image-roll's at the right, or one picture that
 * F, its button or a press switches. On a phone there is one picture, for two would be no larger
 * than the pairs.
 */
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'

import type { Preset, PresetLook } from '@/api/types'
import { usePhotoSwitch } from '@/composables/photoSwitch'
import { MAX_ZOOM, usePhotoZoom } from '@/composables/photoZoom'
import { useShortcuts } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { CAPS } from '@/lib/keymap'
import { pictureUrl } from '@/lib/presets'
import { changes, toneStyle } from '@/lib/tone'
import { usePictureTonesStore } from '@/stores/pictureTones'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import PhotoTag from './PhotoTag.vue'
import VerdictTag from './VerdictTag.vue'

const props = defineProps<{
  preset: Preset
  /** Which of its photos is open. */
  at: number
  running: boolean
  /** The look as the picture shows it. The view draws its ToneFilter. */
  look: PresetLook
  /** True while image-roll's picture shows its clipped tones. */
  clipping: boolean
  phone: boolean
  /** The photo's proportions when there is no picture of it here, if they are known. */
  ratio: number | null
}>()
/** The reader's choice of two pictures. It stays through the photos. */
const side = defineModel<boolean>('side', { required: true })
const emit = defineEmits<{ step: [by: 1 | -1]; close: []; reload: [] }>()

const P = copy.presets
const V = P.view
const D = P.define
const tones = usePictureTonesStore()

/** One picture is this wide at most, and an upright photo this tall. */
const WIDEST = 900
const TALLEST = 800
/** Between two pictures: `space-2`. */
const GAP = 8

const photo = computed(() => props.preset.photos[props.at]!)
const result = computed(() => photo.value.result)
const word = computed(() => P.photoWord(photo.value, props.running))
const count = computed(() => props.preset.photos.length)
const name = computed(() => `${photo.value.name}, ${props.preset.name ?? P.noPreset}`)

/** True once a picture of this photo did not arrive. `attempt` asks for them again. */
const failed = ref(false)
const attempt = ref(0)
const ready = computed(() => result.value !== null && !failed.value)
const two = computed(() => side.value && !props.phone)

const flip = usePhotoSwitch(() => ready.value && !two.value)
const { shown } = flip
const view = usePhotoZoom(() => ready.value)
const { zoom, moved, zoomTo } = view

const ratio = computed(() =>
  result.value === null ? (props.ratio ?? 3 / 2) : result.value.width / result.value.height,
)
const box = computed(() => {
  const tall = TALLEST * ratio.value
  const both = two.value && ready.value
  return { maxWidth: `${both ? 2 * tall + GAP : Math.min(WIDEST, tall)}px` }
})

/** Null while the photo's own tones are not read: a black or white point does nothing then. */
const ends = computed(() => tones.endsOf(result.value?.key))
const PANES = computed(() => [
  {
    kind: 'lightroom' as const,
    tag: V.lightroom,
    alt: V.lightroomAlt(name.value),
    tone: undefined,
    // It lies on image-roll's version when there is one picture, so nothing moves in a switch.
    off: !two.value && shown.value !== 'lightroom',
  },
  {
    kind: 'ours' as const,
    tag: props.clipping ? V.clipping : changes(props.look, ends.value) ? V.adjusted : V.ours,
    alt: props.clipping ? V.clippingAlt(name.value) : V.oursAlt(name.value),
    tone: toneStyle(props.look, ends.value, props.clipping),
    off: false,
  },
])

watch(
  () => result.value?.key ?? photo.value.name,
  () => {
    flip.reset()
    view.reset()
    failed.value = false
  },
)

// The clipped tones are image-roll's: whoever asks for them wants to see that version.
watch(
  () => props.clipping,
  (shows) => {
    if (shows) flip.reset()
  },
)

function toggleSide(): void {
  if (!ready.value || props.phone) return
  flip.reset()
  side.value = !side.value
}

function pointerDown(event: PointerEvent): void {
  if (event.button !== 0) return
  if (zoom.value > 1) view.startDrag(event)
  else flip.press()
}

/** A picture can be gone because a newer check took its place, so the page asks for that too. */
function retry(): void {
  failed.value = false
  attempt.value += 1
  emit('reload')
}

const step = (by: 1 | -1) => (event: KeyboardEvent) => {
  if (event.shiftKey) return
  event.preventDefault()
  if (props.preset.photos[props.at + by]) emit('step', by)
}
useShortcuts({
  l: step(1),
  h: step(-1),
  s: toggleSide,
  f: flip.press,
  ...view.keys,
  // ⇧ and an arrow move a zoomed photo, an arrow alone goes to the next one.
  ArrowRight: (event) => (event.shiftKey ? view.keys.ArrowRight!(event) : step(1)(event)),
  ArrowLeft: (event) => (event.shiftKey ? view.keys.ArrowLeft!(event) : step(-1)(event)),
})

const root = useTemplateRef<HTMLElement>('root')
/** A button that turns off while it has focus hands it to the nearest one that is on. */
watch([two, zoom, ready, () => props.at], async () => {
  const active = document.activeElement
  await nextTick()
  if (!(active instanceof HTMLButtonElement) || !active.disabled) return
  const group = active.closest('[data-part="view-tools"], [data-part="photo-nav"]')
  if (!group || !root.value?.contains(group)) return
  const all = [...group.querySelectorAll('button')]
  const from = all.indexOf(active)
  const next = [...all.slice(from + 1), ...all.slice(0, from).reverse()].find(
    (each) => !each.disabled,
  )
  next?.focus({ preventScroll: true })
})

const title = useTemplateRef<HTMLElement>('title')
defineExpose({ focus: (): void => title.value?.focus({ preventScroll: true }) })
</script>

<template>
  <div ref="root" class="grid min-w-0 gap-3" data-part="open">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <AppButton size="tool" class="px-3!" @click="emit('close')">{{ D.all }}</AppButton>
      <h2
        ref="title"
        class="flex min-h-5 min-w-0 flex-wrap items-center gap-2 outline-none"
        tabindex="-1"
        data-part="open-title"
      >
        <span class="code min-w-0 wrap-anywhere">{{ photo.name }}</span>{{ ' '
        }}<VerdictTag :state="photo.state" :word="word" />
      </h2>
      <div v-if="!phone" class="flex items-center gap-2" data-part="photo-nav">
        <AppButton :disabled="at === 0" @click="emit('step', -1)">{{ V.previous }}</AppButton>
        <span class="caption text-ink-secondary">{{ V.place(at + 1, count) }}</span>
        <AppButton :disabled="at === count - 1" @click="emit('step', 1)">{{ V.next }}</AppButton>
      </div>
    </div>

    <div class="grid w-full gap-1" :style="box">
      <!-- The buttons below do the same by keyboard: the photo is only a larger place to press. -->
      <div
        v-if="ready && result"
        :key="`${result.key}-${attempt}`"
        class="grid gap-2"
        :class="{ 'grid-cols-2': two }"
        data-part="panes"
        :data-shows="two ? 'both' : shown"
      >
        <!-- Lightroom's comes first for who hears the page, and lies on top of the other. -->
        <figure
          v-for="pane in PANES"
          :key="pane.kind"
          class="bg-canvas relative overflow-hidden rounded-xs select-none [-webkit-touch-callout:none]"
          :class="[
            zoom > 1 ? 'cursor-grab touch-none' : 'touch-pan-y',
            { 'cursor-pointer': zoom === 1 && !two, 'col-start-1 row-start-1': !two },
            { 'z-1': pane.kind === 'lightroom' && !two },
          ]"
          :style="{ aspectRatio: String(ratio), visibility: pane.off ? 'hidden' : undefined }"
          :aria-hidden="pane.kind === 'ours' && !two && shown === 'lightroom' ? 'true' : undefined"
          data-part="pane"
          @touchstart="view.touch"
          @pointerdown="pointerDown"
          @pointermove="view.drag"
          @contextmenu.prevent
        >
          <div class="pointer-events-none size-full" :style="moved">
            <img
              class="block size-full"
              :style="pane.tone"
              :src="pictureUrl(result.key, pane.kind)"
              :alt="pane.alt"
              decoding="sync"
              draggable="false"
              :data-version="pane.kind"
              @error="failed = true"
            />
          </div>
          <figcaption class="pointer-events-none absolute bottom-2 left-2 flex">
            <PhotoTag>{{ pane.tag }}</PhotoTag>
          </figcaption>
        </figure>
      </div>
      <div
        v-else
        class="border-line text-ink-secondary grid place-content-center gap-1 rounded-xs border p-3 text-center"
        :style="{ aspectRatio: String(ratio) }"
        data-part="no-photo"
      >
        <p :role="failed ? 'alert' : undefined">
          {{ failed ? V.failed : P.noPicture(photo.state, true, running) }}
        </p>
        <p v-if="!failed && photo.reason" class="caption max-w-[60ch]">{{ photo.reason }}</p>
      </div>
      <div v-if="phone && count > 1" class="mt-2 flex items-center gap-2" data-part="photo-nav">
        <AppButton class="flex-1" size="tool" :disabled="at === 0" @click="emit('step', -1)">
          {{ V.previous }}
        </AppButton>
        <span class="caption text-ink-secondary">{{ V.place(at + 1, count) }}</span>
        <AppButton class="flex-1" size="tool" :disabled="at === count - 1" @click="emit('step', 1)">
          {{ V.next }}
        </AppButton>
      </div>
      <AppButton v-if="failed" class="justify-self-start" reach @click="retry">
        {{ V.retry }}
      </AppButton>
    </div>

    <div
      class="flex flex-wrap items-center gap-x-2 gap-y-2 sm:gap-y-1.5"
      role="group"
      :aria-label="V.group"
      data-part="view-tools"
    >
      <AppButton
        v-if="!phone"
        size="tool"
        :disabled="!ready"
        :aria-pressed="side ? 'true' : 'false'"
        data-act="side"
        @click="toggleSide"
      >
        {{ D.side }}<KeyCap :k="CAPS.s.k" />
      </AppButton>
      <AppButton
        size="tool"
        class="max-sm:px-3!"
        :disabled="!ready || two"
        :aria-pressed="shown === 'lightroom' ? 'true' : 'false'"
        data-act="flip"
        @pointerdown="flip.pressButton"
        @click="flip.click"
      >
        {{ V.showLightroom }}<KeyCap class="max-sm:hidden" :k="CAPS.f.k" />
      </AppButton>
      <span class="inline-flex flex-wrap items-center gap-1">
        <AppButton
          kind="quiet"
          size="tool"
          :disabled="!ready || zoom >= MAX_ZOOM"
          data-act="in"
          @click="zoomTo(zoom * 2)"
        >
          {{ V.zoomIn }}<KeyCap class="max-sm:hidden" :k="CAPS.plus.k" :name="CAPS.plus.name" />
        </AppButton>
        <AppButton
          kind="quiet"
          size="tool"
          :disabled="!ready || zoom <= 1"
          data-act="out"
          @click="zoomTo(zoom / 2)"
        >
          {{ V.zoomOut }}<KeyCap class="max-sm:hidden" :k="CAPS.minus.k" :name="CAPS.minus.name" />
        </AppButton>
        <AppButton
          kind="quiet"
          size="tool"
          :disabled="!ready || zoom === 1"
          data-act="fit"
          @click="zoomTo(1)"
        >
          {{ V.fit }}<KeyCap class="max-sm:hidden" :k="CAPS.zero.k" />
        </AppButton>
        <span class="caption text-ink-secondary" role="status" data-part="zoom">{{
          V.zoom(zoom)
        }}</span>
      </span>
    </div>
  </div>
</template>
