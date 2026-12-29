<script setup lang="ts">
/**
 * The scoring weights, in a panel beside the contact sheet (mockup 261217-weight-sliders, A):
 * one WeightSlider per signal the server lists, the blur floor, the preview's message, Reset to
 * defaults and Save weights. At 1000px and wider it is a 340px column at the sheet's right that
 * scrolls on its own; below that it sits above the sheet.
 *
 * A slider that moves asks for a preview once it rests, and the sheet's "Suggested" tags follow it
 * with nothing saved (stores/tuning.ts). The message says in how many groups the suggestion moves; the list
 * under it says which. Reset sets the sliders to a new dataset's values and saves nothing. Save
 * writes the tuning file, re-ranks the roll and reads it again for the sheet.
 */
import { computed, nextTick, useTemplateRef } from 'vue'

import * as copy from '@/lib/copy'
import { FLOOR_RANGE, type PickChange, WEIGHT_RANGE, summary } from '@/lib/tuning'
import { serverSays } from '@/lib/failures'
import { useTuningStore } from '@/stores/tuning'

import AppButton from './AppButton.vue'
import FactList from './FactList.vue'
import InlineError from './InlineError.vue'
import WeightSlider from './WeightSlider.vue'

const props = defineProps<{
  /** The groups whose suggestion the preview moves, against the sheet. */
  changes: readonly PickChange[]
  /** How many groups the roll has. */
  total: number
  /** How many photos read Blurry with the preview and without it, when the two differ. */
  blurry: { now: number; was: number; shots: number } | null
  /** Reads the roll again for the sheet, once a save has re-ranked it. */
  reread: () => Promise<void>
}>()

const tuning = useTuningStore()
const panel = useTemplateRef<HTMLElement>('panel')

const message = computed(() =>
  summary({
    saving: tuning.saving,
    saved: tuning.savedNote,
    changed: tuning.changed,
    previewing: tuning.previewing,
    preview:
      tuning.preview === null
        ? null
        : { changes: props.changes.length, total: props.total, blurry: props.blurry },
  }),
)

/** The list of changed groups shows under the preview's message, and only there. */
const listed = computed(
  () =>
    !tuning.saving &&
    tuning.savedNote === null &&
    tuning.changed &&
    tuning.preview !== null &&
    props.changes.length > 0,
)

const loadFailure = computed(() =>
  tuning.loadError ? copy.weights.loadFailed(serverSays(tuning.loadError)) : null,
)
const previewFailure = computed(() =>
  tuning.previewError ? copy.weights.previewFailed(serverSays(tuning.previewError)) : null,
)
const saveFailure = computed(() =>
  tuning.saveFailure
    ? copy.weights.saveFailed(tuning.saveFailure.why, serverSays(tuning.saveFailure.error))
    : null,
)

/**
 * A button switched off by its own press cannot hold focus, and the browser would drop it to
 * the page. Focus goes to the first slider instead.
 */
function keepFocus(): void {
  void nextTick(() => {
    const active = document.activeElement
    const lost =
      !(active instanceof HTMLElement) ||
      !panel.value?.contains(active) ||
      (active instanceof HTMLButtonElement && active.disabled)
    if (lost) panel.value?.querySelector<HTMLInputElement>('input[type="range"]')?.focus()
  })
}

function reset(): void {
  tuning.reset()
  keepFocus()
}

async function save(): Promise<void> {
  await tuning.save(props.reread)
  keepFocus()
}
</script>

<template>
  <aside
    id="weights-panel"
    ref="panel"
    class="bg-panel border-line grid min-w-0 flex-none content-start gap-4 border-b p-4 [--surface:var(--panel)] lg:w-[340px] lg:overflow-y-auto lg:border-b-0 lg:border-l"
    aria-labelledby="weights-title"
    data-part="weights"
  >
    <h2 id="weights-title" class="title-2">{{ copy.weights.title }}</h2>

    <InlineError v-if="loadFailure" :copy="loadFailure">
      <AppButton @click="tuning.load()">{{ copy.weights.retry }}</AppButton>
    </InlineError>
    <p v-else-if="tuning.status !== 'ready'" class="caption text-ink-secondary" role="status">
      {{ copy.weights.loading }}
    </p>

    <template v-if="tuning.status === 'ready' && tuning.draft && tuning.saved && tuning.defaults">
      <fieldset class="m-0 grid min-w-0 gap-4 border-0 p-0">
        <legend class="caption text-ink-secondary mb-3 p-0">{{ copy.weights.legend }}</legend>
        <WeightSlider
          v-for="name in tuning.signals"
          :id="`weight-${name}`"
          :key="name"
          :label="copy.weights.signal(name).name"
          :hint="copy.weights.signal(name).hint"
          :value="tuning.draft.weights[name] ?? 0"
          :saved="tuning.saved.weights[name] ?? 0"
          :default-value="tuning.defaults.weights[name] ?? 0"
          :range="WEIGHT_RANGE"
          @change="tuning.setWeight(name, $event)"
        />
        <hr class="border-line m-0 w-full border-0 border-t" />
        <WeightSlider
          id="weight-blur-floor"
          :label="copy.weights.floor.name"
          :hint="copy.weights.floor.hint"
          :value="tuning.draft.blur_floor"
          :saved="tuning.saved.blur_floor"
          :default-value="tuning.defaults.blur_floor"
          :range="FLOOR_RANGE"
          @change="tuning.setFloor($event)"
        />
      </fieldset>

      <!-- The message is polite and whole: a heading and a list. The list of groups sits outside
           it, so a moving slider does not have every group read out. -->
      <div
        class="grid gap-1"
        role="status"
        :aria-busy="message.busy ? 'true' : undefined"
        data-part="weights-message"
      >
        <p class="label" data-part="heading">{{ message.copy.heading }}</p>
        <FactList
          :items="message.copy.items"
          :closing="message.copy.closing"
          :command="message.copy.command"
        />
      </div>
      <details v-if="listed" class="grid gap-2" data-part="weights-groups">
        <summary class="body cursor-pointer">{{ copy.weights.showWhich(changes.length) }}</summary>
        <!-- role="list": Tailwind's reset removes list-style, and WebKit then drops the list's role. -->
        <!-- eslint-disable-next-line vuejs-accessibility/no-redundant-roles -->
        <ul class="mt-2 grid gap-0.5" role="list">
          <li
            v-for="change in changes"
            :key="change.groupId"
            class="flex flex-wrap items-baseline gap-x-2"
          >
            <span class="code">{{ change.name }}</span>
            <span class="caption text-ink-secondary">{{
              copy.weights.move(change.from, change.to)
            }}</span>
          </li>
        </ul>
      </details>

      <InlineError v-if="previewFailure" :copy="previewFailure" />
      <InlineError v-if="saveFailure" :copy="saveFailure" />

      <div class="flex flex-wrap items-center gap-2 max-sm:gap-y-4">
        <!-- "Saving…" stays at full colour and takes no second press (the store ignores it). -->
        <AppButton
          id="weights-reset"
          reach
          :disabled="tuning.atDefaults || tuning.saving"
          @click="reset()"
        >
          {{ copy.weights.reset }}
        </AppButton>
        <AppButton
          id="weights-save"
          kind="primary"
          reach
          :busy="tuning.saving"
          :disabled="!tuning.changed && !tuning.saving"
          @click="save()"
        >
          {{ tuning.saving ? copy.weights.saving : copy.weights.save }}
        </AppButton>
      </div>
      <p class="caption text-ink-secondary">{{ copy.weights.note }}</p>
      <p class="caption text-ink-secondary">{{ copy.weights.ratio }}</p>
    </template>
  </aside>
</template>
