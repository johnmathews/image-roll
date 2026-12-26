<script setup lang="ts">
/**
 * The panel of the Edit view (components/EditView/README.md, "The panel"): the photo's name with its
 * file and its preset, the parts as tabs, and under them the crop, "Show original" and "Reset edits".
 * In crop mode it holds the crop's controls instead. On a phone five tabs take the place of all that.
 */
import { computed } from 'vue'

import type { EditDocument, PresetLook } from '@/api/types'
import * as copy from '@/lib/copy'
import { photoRules, typedWith } from '@/lib/curveRules'
import type { DrawingError } from '@/lib/drawingError'
import {
  type EditSlider,
  type Lying,
  TONE_SLIDERS,
  hasShape,
  shapeOf,
  shapeWords,
  sliderValue,
} from '@/lib/edit'
import type { Histogram } from '@/lib/histogram'
import { CAPS } from '@/lib/keymap'
import { bothCurves, givesTone, ownCurve } from '@/lib/photoCurve'
import type { Shape, Size } from '@/lib/shape'
import {
  END_POINTS,
  type EndPointName,
  NO_LOOK,
  SLIDER_NAMES,
  WHITE,
  curveAlone,
  signed,
} from '@/lib/tone'
import { type EditTab, useEditStore } from '@/stores/edit'
import type { ChangeKind } from '@/stores/sliders'

import AppButton from './AppButton.vue'
import CropPanel from './CropPanel.vue'
import EditNotices from './EditNotices.vue'
import EditSliders from './EditSliders.vue'
import KeyCap from './KeyCap.vue'
import PanelTabs from './PanelTabs.vue'
import PhotoClipping from './PhotoClipping.vue'
import PresetChoice from './PresetChoice.vue'
import ToneCurve from './ToneCurve.vue'

const props = defineProps<{
  tab: EditTab
  phone: boolean
  chosen: EditSlider | null
  lies: Lying | null
  full: Size | null
  size: string | null
  before: Histogram | null
  after: Histogram | null
  presets: readonly (string | null)[]
  pictures: ReadonlyMap<string | null, ImageData | string>
  drawing: DrawingError | null
  original: boolean
  /** Whether the preset's points are known: with the RAW file. */
  look: PresetLook | null
}>()
const clipping = defineModel<boolean>('clipping', { required: true })
const emit = defineEmits<{
  'update:tab': [tab: EditTab]
  slide: [name: EditSlider, value: number]
  choose: [name: EditSlider]
  preset: [preset: string | null]
  shape: [shape: Partial<Shape>]
  crop: []
  apply: []
  original: []
  reset: []
  redraw: []
}>()

const edit = useEditStore()
const E = copy.edit

/** The file on show: the camera's own while the original is. */
const fileName = computed(() => {
  const { raw, camera } = edit.files
  const now = edit.source === 'raw' && !props.original ? raw : camera
  return (now ?? raw)?.name ?? ''
})
const presetWord = computed(() => {
  const off = edit.shot?.edit?.presets_off ?? null
  return edit.document.preset ?? (off === null ? E.none : E.off[off])
})
const cropWords = computed(() =>
  hasShape(shapeOf(edit.document))
    ? shapeWords(shapeOf(edit.document), props.lies, props.full).join(' · ')
    : null,
)
/** Before the first tone, while the photo is on the camera's own picture and a RAW is beside it. */
const firstChange = computed(
  () => edit.tonesWork && edit.wants === 'camera' && edit.files.raw !== null,
)
const tabs = computed(() => (props.phone ? E.phoneTabs : E.tabs))
const shownTab = computed({
  get: () => props.tab,
  set: (tab: EditTab) => emit('update:tab', tab),
})

// ---- The curve and the points ---------------------------------------------------------------

const preset = computed(() =>
  edit.document.preset === null || props.look === null
    ? null
    : { name: edit.document.preset, look: props.look, points: props.look },
)
const under = computed(() => props.look ?? NO_LOOK)
/** The photo's own curve in the form that the graph takes. */
const own = computed<PresetLook>(() => ({ ...NO_LOOK, ...ownCurve(edit.document) }))
const rules = computed(() => photoRules(under.value, edit.typed))
const photoCurve = computed(() => ({
  rules: rules.value,
  preset:
    preset.value === null
      ? null
      : {
          name: preset.value.name,
          curve: curveAlone(under.value),
          tone: (at: number): number | null => {
            const points = edit.document.points
            // An end shows what the preset makes of black or white.
            if (at === 0 || at > points.length) {
              const ends = curveAlone(under.value)
              return Math.round((at === 0 ? ends[0]! : ends.at(-1)!) * WHITE)
            }
            const [stored] = points[at - 1]!
            return givesTone(under.value, stored) ? stored : null
          },
        },
}))
/** What the line has not: the sliders and the points, as the photo gets them. */
const leavesOut = computed(() => {
  const { document } = edit
  const both = (name: (typeof SLIDER_NAMES)[number]): number => {
    const mine = name === 'midtone_contrast' ? 0 : document[name]
    return Math.min(100, Math.max(-100, under.value[name] + mine))
  }
  const said = [
    ...SLIDER_NAMES.filter((name) => both(name) !== 0).map(
      (name) => `${copy.presets.panel.names[name]} ${signed(both(name))}`,
    ),
    ...END_POINTS.filter((name) => sliderValue(document, props.look, name) > 0).map(
      (name) => `${copy.presets.clipping.names[name]} ${sliderValue(document, props.look, name)}`,
    ),
  ]
  return said.length === 0 ? '' : copy.presets.curve.slidersToo(said)
})
const curveOf = ({ darkest, lightest, points }: PresetLook): Partial<EditDocument> => ({
  darkest,
  lightest,
  points,
})
const moveCurve = (look: PresetLook, kind: ChangeKind): void =>
  edit.change(curveOf(look), kind, typedWith(edit.typed, look))
const takeCurve = (look: PresetLook, text: string): void => edit.takeAway(curveOf(look), text)

const ends = computed<Record<EndPointName, number>>(() => {
  const line = bothCurves(under.value, ownCurve(edit.document))
  return {
    black_point: Math.round(line[0]! * WHITE),
    white_point: Math.round(line.at(-1)! * WHITE),
  }
})
const ownPoints = computed(() => ({
  black_point: edit.document.black_point,
  white_point: edit.document.white_point,
}))
const PART =
  'content-start gap-2 grid-cols-[minmax(0,1fr)] -mx-2 px-2 data-[state=active]:grid min-h-0 overflow-x-hidden overflow-y-auto [scrollbar-width:thin] max-sm:gap-1 max-sm:-my-1 max-sm:py-1'
</script>

<template>
  <aside
    class="bg-panel border-line flex min-h-0 min-w-0 flex-col gap-3 border-l p-4 [--surface:var(--panel)] max-sm:max-h-[60dvh] max-sm:flex-none max-sm:gap-2 max-sm:border-t max-sm:border-l-0 max-sm:px-3 max-sm:py-2"
    :aria-label="E.label"
    data-part="edit-panel"
  >
    <div v-if="!phone" class="grid flex-none gap-1">
      <h1 id="edit-title" class="title-1 wrap-anywhere">
        {{ edit.shot?.frame }}
        <span class="text-ink-secondary font-normal">{{ edit.name }}</span>
      </h1>
      <dl class="grid gap-0.5" data-part="edit-facts">
        <div class="flex items-baseline justify-between gap-3">
          <dt class="caption text-ink-secondary">{{ E.file }}</dt>
          <dd class="code min-w-0 truncate" data-part="edit-file">{{ fileName }}</dd>
        </div>
        <div class="flex items-baseline justify-between gap-3">
          <dt class="caption text-ink-secondary">{{ E.preset }}</dt>
          <dd class="min-w-0 truncate" data-part="edit-preset">{{ presetWord }}</dd>
        </div>
      </dl>
    </div>

    <div v-if="edit.cropping && !phone" class="grid" :class="PART" data-part="edit-part">
      <EditNotices part="crop" :drawing="drawing" @redraw="emit('redraw')" />
      <CropPanel
        :lies="lies"
        :size="size"
        :chosen="chosen"
        :phone="phone"
        @change="emit('shape', $event)"
        @slide="(name, value) => emit('slide', name, value)"
        @choose="emit('choose', $event)"
        @apply="emit('apply')"
      />
    </div>
    <PanelTabs
      v-else
      v-model="shownTab"
      :label="E.label"
      :tabs="tabs"
      :many="phone"
      :part="PART"
      :still="!edit.tonesWork"
    >
      <template #preset>
        <EditNotices part="preset" :drawing="drawing" @redraw="emit('redraw')" />
        <PresetChoice
          v-if="edit.shot?.edit?.presets_off == null"
          :presets="presets"
          :chosen="edit.document.preset"
          :pictures="pictures"
          :off="!edit.tonesWork"
          @choose="emit('preset', $event)"
        />
      </template>
      <template #light>
        <EditNotices part="tones" :drawing="drawing" @redraw="emit('redraw')" />
        <p v-if="firstChange" class="caption" data-part="first-change">{{ E.firstChange }}</p>
        <EditSliders
          :names="TONE_SLIDERS"
          :document="edit.document"
          :chosen="chosen"
          :off="!edit.tonesWork"
          quiet-hints
          @change="(name, value) => emit('slide', name, value)"
          @choose="emit('choose', $event)"
        />
      </template>
      <template #curve>
        <EditNotices part="tones" :drawing="drawing" @redraw="emit('redraw')" />
        <p v-if="firstChange" class="caption" data-part="first-change">{{ E.firstChange }}</p>
        <ToneCurve
          :look="own"
          :before="before"
          :after="after"
          :of="edit.name"
          :leaves-out="leavesOut"
          :phone="phone"
          :wide="false"
          :photo="photoCurve"
          :off="!edit.tonesWork"
          @change="moveCurve"
          @take="takeCurve"
          @rest="edit.rest()"
        >
          <PhotoClipping
            v-if="!phone"
            v-model:shows="clipping"
            class="border-line mt-1 border-t pt-2"
            :own="ownPoints"
            :preset="preset"
            :ends="ends"
            :chosen="chosen"
            :phone="phone"
            :off="!edit.tonesWork"
            @change="(name, value) => emit('slide', name, value)"
            @choose="emit('choose', $event)"
          />
        </ToneCurve>
      </template>
      <template #clipping>
        <EditNotices part="tones" :drawing="drawing" @redraw="emit('redraw')" />
        <p v-if="firstChange" class="caption" data-part="first-change">{{ E.firstChange }}</p>
        <PhotoClipping
          v-model:shows="clipping"
          :own="ownPoints"
          :preset="preset"
          :ends="ends"
          :chosen="chosen"
          :phone="phone"
          :off="!edit.tonesWork"
          @change="(name, value) => emit('slide', name, value)"
          @choose="emit('choose', $event)"
        />
      </template>
      <template #crop>
        <EditNotices part="crop" :drawing="drawing" @redraw="emit('redraw')" />
        <CropPanel
          :lies="lies"
          :size="size"
          :chosen="chosen"
          :phone="phone"
          @change="emit('shape', $event)"
          @slide="(name, value) => emit('slide', name, value)"
          @choose="emit('choose', $event)"
          @apply="emit('apply')"
        />
      </template>
    </PanelTabs>

    <div
      v-if="!edit.cropping && !phone"
      class="border-line mt-auto grid flex-none gap-3 border-t pt-3"
      data-part="edit-foot"
    >
      <div class="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-2 gap-y-1.5">
        <h2 class="caption text-ink-secondary">{{ E.crop }}</h2>
        <span v-if="cropWords === null" data-part="edit-crop">{{ E.notCropped }}</span>
        <span
          v-else
          class="code"
          :class="cropWords.length > 6 ? 'col-span-3 row-start-2' : ''"
          data-part="edit-crop"
          >{{ cropWords }}</span
        >
        <AppButton class="col-start-3 row-start-1" data-act="crop" @click="emit('crop')">
          {{ E.cropPhoto }}<KeyCap :k="CAPS.r.k" />
        </AppButton>
      </div>
      <div class="grid grid-cols-2 gap-2">
        <AppButton
          class="aria-pressed:border-ink! gap-1! px-1!"
          size="tool"
          :aria-pressed="original ? 'true' : 'false'"
          data-act="original"
          @click="emit('original')"
        >
          {{ E.original }}<KeyCap :k="CAPS.backslash.k" :name="CAPS.backslash.name" />
        </AppButton>
        <AppButton
          class="gap-1! px-1!"
          size="tool"
          :disabled="!edit.edited"
          data-act="reset"
          @click="emit('reset')"
        >
          {{ E.reset }}<KeyCap :k="CAPS.shiftR.k" :name="CAPS.shiftR.name" />
        </AppButton>
      </div>
    </div>
  </aside>
</template>
