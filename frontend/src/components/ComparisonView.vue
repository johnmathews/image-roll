<script setup lang="ts">
/**
 * One photo in one place (components/ComparisonView/README.md, mockup
 * 261223-preset-comparison, C): image-roll's version, Lightroom's over it when asked, a split
 * line between the two, or a map of where they differ. The two pictures have one size and
 * share one box, so nothing moves when they change places.
 *
 * The switch is `usePhotoSwitch`'s and the zoom `usePhotoZoom`'s, as in the define view. An
 * adjusted preset's look is on image-roll's version, and never in the map: the check
 * compared the photo without them (ADR-0039).
 */
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'

import type { PresetLimits, PresetLook, PresetPicture, PresetResult } from '@/api/types'
import { usePhotoSwitch } from '@/composables/photoSwitch'
import { MAX_ZOOM, usePhotoZoom } from '@/composables/photoZoom'
import { useShortcuts } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { CAPS } from '@/lib/keymap'
import { pictureUrl, wholeShares } from '@/lib/presets'
import { changes, isPlain, toneStyle } from '@/lib/tone'
import { usePictureTonesStore } from '@/stores/pictureTones'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import PhotoTag from './PhotoTag.vue'

const props = defineProps<{
  /** The photo's result, or null when there is no picture to show. */
  result: PresetResult | null
  /** What the map's steps were drawn by. */
  limits: PresetLimits
  /** The photo and its preset, for the pictures' descriptions. */
  name: string
  /** Why there is no picture, said in its place. */
  none: string
  /** The photo's proportions when there is no picture of it here, if they are known. */
  ratio?: number | null
  /** The preset's saved look. The page draws its ToneFilter. */
  look?: PresetLook | null
}>()
const emit = defineEmits<{ reload: [] }>()

const SPOT_ZOOM = 4
/** The box: 900px wide at most, and an upright photo 800px tall at most. */
const WIDEST = 900
const TALLEST = 800

const V = copy.presets.view
const tones = usePictureTonesStore()

const split = ref(false)
const splitAt = ref(50)
const map = ref(false)
/** True once a picture of this photo did not arrive. `attempt` asks for them again. */
const failed = ref(false)
const attempt = ref(0)

const ready = computed(() => props.result !== null && !failed.value)

const flip = usePhotoSwitch(() => ready.value && !split.value)
const { shown } = flip
const view = usePhotoZoom(() => ready.value)
const { zoom, moved, zoomTo } = view

const box = computed(() => {
  const { result } = props
  const ratio = result === null ? (props.ratio ?? 3 / 2) : result.width / result.height
  return { aspectRatio: String(ratio), maxWidth: `${Math.min(WIDEST, TALLEST * ratio)}px` }
})

const lightroomBox = computed(() => {
  if (split.value) return { clipPath: `inset(0 ${100 - splitAt.value}% 0 0)` }
  return { visibility: shown.value === 'lightroom' ? ('visible' as const) : ('hidden' as const) }
})

const adjusted = computed(() => !isPlain(props.look))
/** Where the photo's own tones end. Null while they are not read, and then it gets no point. */
const ends = computed(() => tones.endsOf(props.result?.key))
/** By what is on the picture: a point alone changes nothing on a photo that can't be read. */
const oursTag = computed(() =>
  props.look && changes(props.look, ends.value) ? V.adjusted : V.ours,
)
const tag = computed(() => {
  if (shown.value === 'lightroom') return V.lightroom
  if (!map.value) return oursTag.value
  return adjusted.value ? V.mapWithout : V.map
})

const url = (kind: PresetPicture): string =>
  props.result === null ? '' : pictureUrl(props.result.key, kind)
const mask = (kind: 'seen' | 'over') => ({ maskImage: `url("${url(kind)}")` })

const legend = computed(() => {
  if (props.result === null) return []
  const shares = wholeShares(props.result)
  return (['within', 'seen', 'over'] as const).map((step) => ({
    step,
    says: V.legend[step](props.limits, V.share(shares[step])),
  }))
})
const CHIP = { within: 'bg-canvas', seen: 'bg-control-border', over: 'bg-ink' } as const

// Another photo starts whole and with image-roll's version. The split and the map stay on, so
// one thing can be checked through a preset, until a photo has nothing to split.
watch(
  () => props.result?.key ?? props.name,
  () => {
    flip.reset()
    view.reset()
    failed.value = false
    if (props.result === null) split.value = map.value = false
  },
)

// ---- The split and the map -----------------------------------------------------------------

function toggleSplit(): void {
  if (!ready.value) return
  flip.reset()
  map.value = false
  split.value = !split.value
}

function toggleMap(): void {
  if (!ready.value) return
  flip.reset()
  split.value = false
  map.value = !map.value
}

const slide = (event: Event): void => {
  splitAt.value = Number((event.target as HTMLInputElement).value)
}

function toSpot(): void {
  if (!ready.value || props.result === null) return
  zoom.value = SPOT_ZOOM
  view.lookAt(props.result.spot.across, props.result.spot.down)
}

// ---- The pointer on the photo --------------------------------------------------------------

const photo = useTemplateRef<HTMLElement>('photo')

/** True while a pointer moves the split line. */
let splitting = false

function toSplit(event: PointerEvent): void {
  const at = photo.value?.getBoundingClientRect()
  if (!at || at.width === 0) return
  const share = ((event.clientX - at.left) / at.width) * 100
  splitAt.value = Math.round(Math.min(100, Math.max(0, share)))
}

function pointerDown(event: PointerEvent): void {
  if (event.button !== 0 || !ready.value) return
  if (zoom.value === 1 && !split.value) return flip.press()
  view.startDrag(event)
  splitting = zoom.value === 1
  if (splitting) toSplit(event)
}

function pointerMove(event: PointerEvent): void {
  if (splitting && split.value) toSplit(event)
  else view.drag(event)
}
const endSplitting = (): void => {
  splitting = false
}

// ---- The keys and the buttons --------------------------------------------------------------

useShortcuts({
  f: flip.press,
  s: toggleSplit,
  d: toggleMap,
  w: toSpot,
  ...view.keys,
})

/**
 * A button that turns off while it has focus hands it to the nearest one that is on, and the
 * slider hands it to the button whose press took the slider away.
 */
const tools = useTemplateRef<HTMLElement>('tools')
const slider = useTemplateRef<HTMLElement>('slider')
watch([split, zoom, ready], async () => {
  const active = document.activeElement
  const onSlider = active !== null && active === slider.value
  await nextTick()
  if (onSlider && !split.value) {
    const act = map.value ? 'map' : 'split'
    tools.value
      ?.querySelector<HTMLElement>(`[data-act="${act}"]:not(:disabled)`)
      ?.focus({ preventScroll: true })
    return
  }
  if (!(active instanceof HTMLButtonElement) || !active.disabled) return
  const all = [...(tools.value?.querySelectorAll('button') ?? [])]
  const at = all.indexOf(active)
  if (at === -1) return
  const next = [...all.slice(at + 1), ...all.slice(0, at).reverse()].find((each) => !each.disabled)
  next?.focus({ preventScroll: true })
})

/** A picture can be gone because a newer check took its place, so the page asks for that too. */
function retry(): void {
  failed.value = false
  attempt.value += 1
  emit('reload')
}
</script>

<template>
  <div class="grid min-w-0 gap-3" data-part="comparison">
    <div class="grid w-full gap-1" :style="{ maxWidth: box.maxWidth }">
      <!-- The buttons below do the same by keyboard: the photo is only a larger place to press. -->
      <figure
        v-if="ready && result"
        ref="photo"
        :key="`${result.key}-${attempt}`"
        class="bg-canvas relative overflow-hidden rounded-xs select-none [-webkit-touch-callout:none]"
        :class="[
          zoom > 1 ? 'cursor-grab touch-none' : 'touch-pan-y',
          { 'cursor-pointer': zoom === 1 && !split, 'cursor-ew-resize': zoom === 1 && split },
        ]"
        :style="{ aspectRatio: box.aspectRatio }"
        data-part="photo-box"
        :data-shows="split ? 'split' : shown === 'lightroom' ? 'lightroom' : map ? 'map' : 'ours'"
        @touchstart="view.touch"
        @pointerdown="pointerDown"
        @pointermove="pointerMove"
        @pointerup="endSplitting"
        @pointercancel="endSplitting"
        @contextmenu.prevent
      >
        <div
          class="pointer-events-none absolute inset-0 overflow-hidden"
          :aria-hidden="shown === 'lightroom' && !split ? 'true' : undefined"
        >
          <div class="bg-canvas relative size-full" :style="moved">
            <img
              class="block size-full"
              :class="{ 'opacity-40 grayscale': map }"
              :style="map ? undefined : toneStyle(look, ends)"
              :src="url('ours')"
              :alt="map ? V.mapAlt(name) : V.oursAlt(name)"
              decoding="sync"
              draggable="false"
              data-version="ours"
              @error="failed = true"
            />
            <template v-if="map">
              <span class="preset-mask bg-control-border" :style="mask('seen')"></span>
              <span class="preset-mask bg-ink" :style="mask('over')"></span>
            </template>
          </div>
        </div>
        <div
          class="pointer-events-none absolute inset-0 overflow-hidden"
          :style="lightroomBox"
          :aria-hidden="shown === 'lightroom' || split ? undefined : 'true'"
          data-part="lightroom"
        >
          <img
            class="block size-full"
            :style="moved"
            :src="url('lightroom')"
            :alt="V.lightroomAlt(name)"
            decoding="sync"
            draggable="false"
            data-version="lightroom"
            @error="failed = true"
          />
        </div>
        <!-- A mask that did not arrive would draw a map with no difference in it. -->
        <template v-if="map">
          <img class="hidden" :src="url('seen')" alt="" @error="failed = true" />
          <img class="hidden" :src="url('over')" alt="" @error="failed = true" />
        </template>
        <template v-if="split">
          <span
            class="bg-ink absolute inset-y-0 w-0.5 shadow-[0_0_0_1px_var(--canvas)]"
            :style="{ left: `calc(${splitAt}% - 1px)` }"
            aria-hidden="true"
            data-part="divider"
          ></span>
          <PhotoTag class="absolute bottom-2 left-2">{{ V.lightroom }}</PhotoTag>
          <PhotoTag class="absolute right-2 bottom-2">{{ oursTag }}</PhotoTag>
        </template>
        <figcaption v-else class="absolute bottom-2 left-2 flex">
          <PhotoTag>{{ tag }}</PhotoTag>
        </figcaption>
      </figure>
      <div
        v-else
        class="border-line text-ink-secondary grid place-content-center rounded-xs border p-3 text-center"
        :style="{ aspectRatio: box.aspectRatio }"
        data-part="no-photo"
      >
        <p :role="failed ? 'alert' : undefined">{{ failed ? V.failed : none }}</p>
      </div>
      <!-- Next to the photo, so that nothing which comes and goes moves what is in it. -->
      <slot />
      <AppButton v-if="failed" class="justify-self-start" reach @click="retry">
        {{ V.retry }}
      </AppButton>
      <div v-if="ready && split" class="wslider">
        <span class="wslider-track">
          <input
            ref="slider"
            type="range"
            min="0"
            max="100"
            step="1"
            :value="splitAt"
            :style="{ '--f': splitAt / 100 }"
            :aria-label="V.splitLabel"
            data-keys="screen"
            data-part="split-at"
            @input="slide"
          />
        </span>
      </div>
    </div>

    <div
      v-if="ready && map"
      class="caption flex flex-wrap items-center gap-x-4 gap-y-1"
      data-part="map-legend"
    >
      <p class="caption-strong">{{ V.map }}</p>
      <ul class="flex flex-wrap items-center gap-x-4 gap-y-1">
        <li v-for="each in legend" :key="each.step" class="flex items-center gap-1.5">
          <span
            class="border-ink h-3 w-4 flex-none rounded-xs border"
            :class="CHIP[each.step]"
            aria-hidden="true"
          ></span
          >{{ each.says }}
        </li>
      </ul>
    </div>

    <div
      ref="tools"
      class="grid grid-cols-3 items-center gap-2 sm:flex sm:flex-wrap sm:gap-x-2 sm:gap-y-1.5"
      role="group"
      :aria-label="V.group"
      data-part="view-tools"
    >
      <AppButton
        size="tool"
        :disabled="!ready || split"
        :aria-pressed="shown === 'lightroom' ? 'true' : 'false'"
        data-act="flip"
        @pointerdown="flip.pressButton"
        @click="flip.click"
      >
        {{ V.showLightroom }}<KeyCap class="max-sm:hidden" :k="CAPS.f.k" />
      </AppButton>
      <AppButton
        kind="quiet"
        size="tool"
        :disabled="!ready"
        :aria-pressed="split ? 'true' : 'false'"
        data-act="split"
        @click="toggleSplit"
      >
        {{ V.split }}<KeyCap class="max-sm:hidden" :k="CAPS.s.k" />
      </AppButton>
      <AppButton
        kind="quiet"
        size="tool"
        :disabled="!ready"
        :aria-pressed="map ? 'true' : 'false'"
        data-act="map"
        @click="toggleMap"
      >
        {{ V.map }}<KeyCap class="max-sm:hidden" :k="CAPS.d.k" />
      </AppButton>
      <span
        class="col-span-3 grid grid-cols-[repeat(4,auto)_28px] items-center gap-1 sm:inline-flex sm:flex-wrap"
      >
        <AppButton kind="quiet" size="tool" :disabled="!ready" data-act="spot" @click="toSpot">
          {{ V.spot }}<KeyCap class="max-sm:hidden" :k="CAPS.w.k" />
        </AppButton>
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
