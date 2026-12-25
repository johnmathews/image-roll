<script setup lang="ts">
/**
 * The panel that defines how a preset looks (components/DefineScreen/README.md, mockup
 * 261225-tone-curve, B): its sliders, and its curve with the black and white points, each on a
 * tab, and under them the buttons and whether it is saved. Beside the photos it stays in sight and
 * scrolls by itself in a low window. Under an open photo the parts stand beside each other, and on
 * a phone it stays at the foot.
 */
import { computed, nextTick, useTemplateRef } from 'vue'

import type { Preset, PresetLook } from '@/api/types'
import { useHistogram } from '@/composables/histogram'
import { keysOf } from '@/composables/pictureTones'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { END_POINTS, SLIDER_NAMES, SLIDER_RANGE, isPlain, signed } from '@/lib/tone'
import { type PanelTab, useSlidersStore } from '@/stores/sliders'

import AppButton from './AppButton.vue'
import ClippingControls from './ClippingControls.vue'
import HoldButton from './HoldButton.vue'
import InlineError from './InlineError.vue'
import PanelTabs from './PanelTabs.vue'
import ToneCurve from './ToneCurve.vue'
import WeightSlider from './WeightSlider.vue'

const props = defineProps<{
  preset: Preset
  /** The look as the pictures show it, for the histogram. */
  shown: PresetLook
  /** Which photo is open above the panel, or null while all are beside it. */
  photo: number | null
  phone: boolean
}>()
const held = defineModel<boolean>('held', { required: true })
/** Whether the photos show their clipped tones. */
const clipping = defineModel<boolean>('clipping', { required: true })
const emit = defineEmits<{ saved: [] }>()

const S = copy.presets.panel
const C = copy.presets.curve
const store = useSlidersStore()

const name = computed(() => props.preset.name ?? '')
const under = computed(() => props.photo !== null)
const none = computed(() => isPlain(store.values))
const said = computed(() => {
  if (store.saving) return S.saving
  if (store.changed) return S.said.changed
  if (store.justSaved) return S.said.justSaved(name.value)
  return isPlain(store.saved) ? S.said.none : S.said.saved
})
const failure = computed(() =>
  store.saveError === null ? null : copy.errors.sliders(serverSays(store.saveError)),
)

/** A phone has the points on a tab of their own, and any other window under the curve. */
const tabs = computed<Partial<Record<PanelTab, string>>>(() => (props.phone ? S.phoneTabs : S.tabs))
const tab = computed<PanelTab>({
  get: () => (store.tab === 'clipping' && !props.phone ? 'curve' : store.tab),
  set: (now) => {
    store.tab = now
  },
})

// ---- The curve's histogram and words --------------------------------------------------------
const counted = computed(() =>
  props.photo === null
    ? props.preset.photos
    : props.preset.photos.slice(props.photo, props.photo + 1),
)
const keys = computed(() => (tab.value === 'sliders' ? [] : keysOf(counted.value)))
const tones = useHistogram(
  () => keys.value,
  () => props.shown,
)
const of = computed(() => {
  const open = props.photo === null ? undefined : props.preset.photos[props.photo]
  return open?.name ?? C.all(keys.value.length - tones.missing.value, props.preset.photos.length)
})
/** A straight line never hides a changed look: the tab says which sliders are moved. */
const leavesOut = computed(() => {
  const moved = SLIDER_NAMES.filter((each) => store.values[each] !== 0)
  const points = END_POINTS.filter((each) => store.values[each] > 0)
  const said = [
    ...moved.map((each) => `${S.names[each]} ${signed(store.values[each])}`),
    ...points.map((each) => `${copy.presets.clipping.names[each]} ${store.values[each]}`),
  ]
  return said.length === 0 ? '' : C.slidersToo(said)
})

const panel = useTemplateRef<HTMLElement>('panel')
const curve = useTemplateRef<InstanceType<typeof ToneCurve>>('curve')
function focusFirst(): void {
  if (tab.value === 'curve') curve.value?.focus()
  else
    panel.value?.querySelector<HTMLElement>('input[type="range"]')?.focus({ preventScroll: true })
}
defineExpose({
  focusFirst,
  holds: (element: Element | null): boolean => panel.value?.contains(element) ?? false,
  element: panel,
})

/** The button turns itself off, and the browser would drop its focus to the page. */
async function zero(): Promise<void> {
  store.zero()
  await nextTick()
  panel.value
    ?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')
    ?.focus({ preventScroll: true })
}

async function save(): Promise<void> {
  await store.save()
  if (!store.justSaved) return
  // A slow answer finds the reader on another control, and leaves them there.
  const active = document.activeElement
  const onSave = active instanceof HTMLElement && active.dataset.act === 'save'
  if (onSave || active === null || active === document.body) emit('saved')
}

/** A window under 560px high has no room to spare: the panel is then a part of the page. */
const LOW = '[@media(max-height:559px)]:static! [@media(max-height:559px)]:max-h-none!'
const PLACE = {
  beside:
    'sm:sticky sm:top-3 sm:max-h-[calc(100cqh-78px)] sm:overflow-x-hidden sm:overflow-y-auto sm:[scrollbar-width:thin]',
  under: 'md:grid-cols-[2fr_1fr] md:gap-x-6',
} as const
/** Beside the photos the buttons stay at the panel's foot while its other parts scroll. */
const FOOT = {
  beside:
    'border-line sm:bg-panel sm:sticky sm:-bottom-3 sm:z-1 sm:-mb-3 sm:border-t sm:pt-2 sm:pb-3 [@media(max-height:559px)]:static!',
  under: 'md:col-start-2 md:row-span-2 md:row-start-1',
} as const
/** A phone has the parts and the buttons in sight, and these for who hears the page. */
const HEARD = 'max-sm:sr-only'
</script>

<template>
  <section
    ref="panel"
    class="bg-panel border-line grid min-w-0 content-start gap-2 rounded-md border px-4 py-3 [--surface:var(--panel)] max-sm:sticky max-sm:bottom-0 max-sm:-mx-3 max-sm:mt-auto max-sm:rounded-none max-sm:border-x-0 max-sm:border-b-0 max-sm:px-3 max-sm:pt-2"
    :class="[LOW, under ? PLACE.under : PLACE.beside]"
    :aria-label="S.label"
    data-part="sliders"
  >
    <PanelTabs v-model="tab" :label="S.label" :tabs="tabs">
      <template #sliders>
        <section
          class="grid content-start gap-2 max-sm:gap-0 max-sm:[&_.wslider-hint]:sr-only"
          :class="{ 'md:grid-cols-3 md:items-start md:gap-x-6': under }"
          aria-labelledby="sliders-title"
        >
          <h2 id="sliders-title" class="title-3" :class="[HEARD, { 'md:col-span-3': under }]">
            {{ S.tabs.sliders }}
          </h2>
          <WeightSlider
            v-for="each in SLIDER_NAMES"
            :id="`slider-${each}`"
            :key="each"
            centred
            :label="S.names[each]"
            :hint="S.hints[each]"
            :value="store.values[each]"
            :saved="store.saved[each]"
            :default-value="0"
            :range="SLIDER_RANGE"
            @change="store.set(each, $event)"
          />
        </section>
      </template>
      <template #curve>
        <!-- By preset, so the chosen point of one is never that of the next. -->
        <ToneCurve
          ref="curve"
          :key="preset.id"
          :look="store.values"
          :before="tones.before.value"
          :after="tones.after.value"
          :of="of"
          :leaves-out="leavesOut"
          :phone="phone"
          :wide="under"
          @change="store.change"
          @take="store.take"
          @rest="store.rest"
        >
          <ClippingControls
            v-if="!phone"
            v-model:shows="clipping"
            :class="under ? '' : 'border-line mt-1 border-t pt-2'"
            :look="store.values"
            :saved="store.saved"
            :missing="tones.missing.value"
            :phone="false"
            @change="store.set"
          />
        </ToneCurve>
      </template>
      <template #clipping>
        <ClippingControls
          v-model:shows="clipping"
          :look="store.values"
          :saved="store.saved"
          :missing="tones.missing.value"
          phone
          @change="store.set"
        />
      </template>
    </PanelTabs>
    <div class="grid min-w-0 content-start gap-2" :class="under ? FOOT.under : FOOT.beside">
      <div class="flex flex-wrap gap-2 max-sm:flex-nowrap max-sm:gap-1">
        <HoldButton
          v-model:held="held"
          class="max-sm:px-2! sm:flex-[1_0_100%] sm:px-3!"
          :disabled="none"
        >
          {{ S.hold }}
        </HoldButton>
        <AppButton class="max-sm:px-2! sm:px-3!" size="tool" :disabled="none" @click="zero">
          {{ S.zero }}
        </AppButton>
        <!-- "Saving…" stays at full colour and takes no second press (the store ignores it). -->
        <AppButton
          kind="primary"
          class="max-sm:flex-1 max-sm:px-2! sm:px-3!"
          size="tool"
          :busy="store.saving"
          :disabled="!store.changed && !store.saving"
          data-act="save"
          @click="save"
        >
          {{ S.save }}
        </AppButton>
      </div>
      <p class="caption-strong" role="status" data-part="sliders-said">{{ said }}</p>
      <InlineError v-if="failure" :copy="failure" />
      <p class="caption text-ink-secondary" :class="HEARD" data-part="note">
        {{ S.note(name) }}
      </p>
    </div>
  </section>
</template>
