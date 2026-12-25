<script setup lang="ts">
/**
 * The three sliders that define a preset, with what they do and whether they are saved
 * (components/DefineScreen/README.md). Beside the photos it stays in sight, under an open photo
 * its sliders stand beside each other, and on a phone it stays at the foot of the window.
 */
import { computed, nextTick, useTemplateRef } from 'vue'

import type { Preset } from '@/api/types'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { SLIDER_NAMES, SLIDER_RANGE, isZero } from '@/lib/tone'
import { useSlidersStore } from '@/stores/sliders'

import AppButton from './AppButton.vue'
import HoldButton from './HoldButton.vue'
import InlineError from './InlineError.vue'
import WeightSlider from './WeightSlider.vue'

const props = defineProps<{
  preset: Preset
  /** True while a photo is open above it. */
  under: boolean
}>()
const held = defineModel<boolean>('held', { required: true })
const emit = defineEmits<{ saved: [] }>()

const S = copy.presets.sliders
const store = useSlidersStore()

const name = computed(() => props.preset.name ?? '')
const none = computed(() => isZero(store.values))
const said = computed(() => {
  if (store.saving) return S.saving
  if (store.changed) return S.said.changed
  if (store.justSaved) return S.said.justSaved(name.value)
  return isZero(store.saved) ? S.said.none : S.said.saved
})
const failure = computed(() =>
  store.saveError === null ? null : copy.errors.sliders(serverSays(store.saveError)),
)

const panel = useTemplateRef<HTMLElement>('panel')
const focusFirst = (): void =>
  panel.value?.querySelector<HTMLElement>('input[type="range"]')?.focus({ preventScroll: true })
defineExpose({
  focusFirst,
  holds: (element: Element | null): boolean => panel.value?.contains(element) ?? false,
})

/** The button turns itself off, and the browser would drop its focus to the page. */
async function zero(): Promise<void> {
  store.zero()
  await nextTick()
  focusFirst()
}

async function save(): Promise<void> {
  await store.save()
  if (!store.justSaved) return
  // A slow answer finds the reader on another slider, and leaves them there.
  const active = document.activeElement
  const onSave = active instanceof HTMLElement && active.dataset.act === 'save'
  if (onSave || active === null || active === document.body) emit('saved')
}

const PLACE = {
  beside: 'sm:sticky sm:top-3 [@media(max-height:559px)]:static!',
  under: 'md:grid-cols-3 md:gap-x-6 md:gap-y-2',
} as const
const WHOLE = 'md:col-span-3'
/** A phone has the sliders and the buttons in sight, and these for who hears the page. */
const HEARD = 'max-sm:sr-only'
</script>

<template>
  <section
    ref="panel"
    class="bg-panel border-line grid min-w-0 content-start gap-3 rounded-md border p-4 [--surface:var(--panel)] max-sm:sticky max-sm:bottom-0 max-sm:-mx-3 max-sm:mt-auto max-sm:gap-0 max-sm:rounded-none max-sm:border-x-0 max-sm:border-b-0 max-sm:px-3 max-sm:pt-2 max-sm:pb-3 max-sm:[&_.wslider-hint]:sr-only [@media(max-height:559px)]:static!"
    :class="under ? PLACE.under : PLACE.beside"
    aria-labelledby="sliders-title"
    data-part="sliders"
  >
    <h2 id="sliders-title" class="title-3" :class="[HEARD, { [WHOLE]: under }]">
      {{ S.heading }}
    </h2>
    <p
      class="caption text-ink-secondary -mt-2"
      :class="[HEARD, { [WHOLE]: under }]"
      data-part="whose"
    >
      {{ S.whose(preset.photos.length) }}
    </p>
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
    <div
      class="flex flex-wrap gap-2 max-sm:mt-1 max-sm:grid max-sm:grid-cols-2"
      :class="{ [WHOLE]: under }"
    >
      <HoldButton
        v-model:held="held"
        class="max-sm:col-span-2 sm:px-3!"
        :class="under ? 'max-md:flex-[1_0_100%]' : 'flex-[1_0_100%]'"
        :disabled="none"
      >
        {{ S.hold }}
      </HoldButton>
      <AppButton class="sm:px-3!" size="tool" :disabled="none" @click="zero">
        {{ S.zero }}
      </AppButton>
      <!-- "Saving…" stays at full colour and takes no second press (the store ignores it). -->
      <AppButton
        kind="primary"
        class="sm:px-3!"
        size="tool"
        :busy="store.saving"
        :disabled="!store.changed && !store.saving"
        data-act="save"
        @click="save"
      >
        {{ S.save }}
      </AppButton>
    </div>
    <p
      class="caption-strong max-sm:mt-1"
      :class="{ [WHOLE]: under }"
      role="status"
      data-part="sliders-said"
    >
      {{ said }}
    </p>
    <InlineError v-if="failure" class="max-sm:mt-2" :class="{ [WHOLE]: under }" :copy="failure" />
    <p class="caption text-ink-secondary" :class="[HEARD, { [WHOLE]: under }]" data-part="note">
      {{ S.note(name) }}
    </p>
  </section>
</template>
