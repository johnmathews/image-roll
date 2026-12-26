<script setup lang="ts">
/**
 * A plain band at the top of every screen while a camera card is copied: the step, one bar,
 * the figures and the time left (components/CardProgress/README.md). A failure is the usual
 * error panel in the band's place.
 *
 * The status line is always on the page, so a screen reader hears each step once as it comes.
 * It says the step and the removal line, never the time left or the figures, which change
 * every second.
 *
 * Two or more facts are a heading and a list with `on-notice` bullets (foundations.md "Lists"):
 * the finished copy, a card with nothing new, and a stall.
 */
import { computed } from 'vue'

import { type CardView, LOG_COMMAND } from '@/lib/card'
import * as copy from '@/lib/copy'

import AppButton from './AppButton.vue'
import FactList from './FactList.vue'
import InlineError from './InlineError.vue'
import ProgressBar from './ProgressBar.vue'

const props = withDefaults(
  defineProps<{
    view: CardView | null
    /** The time left now, counted down between polls. Null until the server has a speed. */
    secondsLeft: number | null
    /** How long a stalled run has not moved, in whole minutes. */
    stalledMinutes?: number
    /** The ready roll's shots, from the roll list. */
    shots?: number | null
  }>(),
  { stalledMinutes: 1, shots: null },
)
const emit = defineEmits<{ open: [roll: string, runId: string]; dismiss: [runId: string] }>()

const c = copy.card
const removableLine = `${c.removable} ${c.noFormat}`

const dataState = computed(() =>
  props.view === null ? null : props.view.state === 'step' ? props.view.step : props.view.state,
)
const stalled = computed(
  () =>
    props.view !== null &&
    (props.view.state === 'step' || props.view.state === 'analysing') &&
    props.view.stalled,
)

/** The figures line of a step: what the server counts, joined by middle dots. */
const stepFigures = computed(() => {
  const view = props.view
  if (view?.state !== 'step') return ''
  const parts: string[] = []
  if (view.files) parts.push(c.files(view.files.done, view.files.total))
  if (view.bytes) parts.push(c.bytes(view.bytes.done, view.bytes.total))
  if (view.speed !== null && view.bytes && !view.stalled) parts.push(c.speed(view.speed))
  return parts.join(' · ')
})

const failure = computed(() => {
  const view = props.view
  if (view?.state !== 'failed') return null
  const { message, hint } = view.error
  return view.kind === 'ingest'
    ? copy.errors.cardCopy({ removable: view.removable, message, hint })
    : copy.errors.cardAnalysis({ roll: view.roll, removable: view.removable, message, hint })
})

/** The time left of a step: until the card can be removed, when the server will unmount it. */
const stepLeft = computed(() => {
  const view = props.view
  return view?.state === 'step' && view.unmounts
    ? c.removeIn(props.secondsLeft)
    : c.left(props.secondsLeft)
})

/** What the status line says: once per step, never the time left. */
const announcement = computed(() => {
  const view = props.view
  if (view === null) return ''
  switch (view.state) {
    case 'step':
      return view.stalled
        ? `${c.steps[view.step]}. ${c.stalledCopy.items.join(' ')}`
        : c.steps[view.step]
    case 'saved':
      return `${view.roll} ${c.saved}`
    case 'analysing':
      if (view.stalled) return c.stalledAnalysis.items.join(' ')
      return view.removable ? removableLine : ''
    case 'ready':
      return `${view.roll} ${c.ready}`
    case 'nothing_new':
      return c.nothingNew
    case 'failed':
      // The error panel is an alert of its own.
      return ''
  }
  return ''
})
</script>

<template>
  <div class="flex-none">
    <p data-part="card-status" class="sr-only" role="status">{{ announcement }}</p>
    <section
      v-if="view !== null && failure !== null"
      id="card-progress"
      :data-state="dataState"
      :aria-label="c.name"
      class="bg-panel border-line border-b px-5 pt-3 pb-4 max-sm:px-3"
    >
      <InlineError :copy="failure" flush>
        <AppButton size="small" reach @click="emit('dismiss', view.runId)">{{
          c.dismiss
        }}</AppButton>
      </InlineError>
    </section>
    <section
      v-else-if="view !== null"
      id="card-progress"
      :data-state="dataState"
      :data-stalled="stalled ? 'true' : undefined"
      :aria-label="c.name"
      class="bg-notice text-on-notice grid gap-2 px-5 py-3 max-sm:px-3"
    >
      <template v-if="view.state === 'step'">
        <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p data-part="card-step" class="label">{{ c.steps[view.step] }}</p>
          <p
            data-part="card-left"
            class="text-right max-sm:w-full max-sm:text-left"
            :class="view.stalled ? 'label' : 'body'"
          >
            {{ view.stalled ? c.noProgress(stalledMinutes) : stepLeft }}
          </p>
        </div>
        <ProgressBar :value="view.bar" :label="c.bar.copy" />
        <p v-if="stepFigures" data-part="card-figures" class="caption">{{ stepFigures }}</p>
        <div v-if="view.stalled" data-part="card-stalled" class="body grid min-w-0 gap-1">
          <FactList
            :items="c.stalledCopy.items"
            :closing="c.stalledCopy.closing"
            :command="LOG_COMMAND"
            tone="notice"
          />
        </div>
      </template>

      <template v-else-if="view.state === 'analysing'">
        <p
          v-if="view.removable"
          class="flex min-w-0 flex-wrap items-baseline gap-x-2"
          data-part="card-step"
        >
          <span class="label">{{ c.removable }}</span>{{ ' '
          }}<span class="body">{{ c.noFormat }}</span>
        </p>
        <ProgressBar :value="view.bar" :label="c.bar.analysis" />
        <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p v-if="view.shots" data-part="card-figures" class="caption min-w-0">
            {{ c.analysing(view.shots.done, view.shots.total) }}
            <template v-if="view.roll">
              {{ c.ofRoll }} <code class="font-mono wrap-anywhere">{{ view.roll }}</code>
            </template>
          </p>
          <p
            data-part="card-left"
            class="text-right max-sm:w-full max-sm:text-left"
            :class="view.stalled ? 'label' : 'body'"
          >
            {{ view.stalled ? c.noProgress(stalledMinutes) : c.left(secondsLeft) }}
          </p>
        </div>
        <div v-if="view.stalled" data-part="card-stalled" class="body grid min-w-0 gap-1">
          <FactList
            :items="c.stalledAnalysis.items"
            :closing="c.stalledAnalysis.closing"
            :command="LOG_COMMAND"
            tone="notice"
          />
        </div>
      </template>

      <template v-else-if="view.state === 'saved'">
        <p class="flex min-w-0 flex-wrap items-baseline gap-x-2">
          <span data-part="card-step" class="label">
            <code class="font-mono wrap-anywhere">{{ view.roll }}</code> {{ c.saved }}
          </span>
          {{ ' ' }}<span class="body">{{ c.analysisNext }}</span>
        </p>
        <ProgressBar :value="100" :label="c.bar.copy" />
      </template>

      <div v-else-if="view.state === 'ready'" class="body grid min-w-0 gap-1">
        <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p data-part="card-step" class="label min-w-0">
            <code class="font-mono wrap-anywhere">{{ view.roll }}</code> {{ c.ready }}
          </p>
          <div class="flex flex-wrap gap-2">
            <AppButton
              size="small"
              reach
              tone="notice"
              @click="emit('open', view.roll, view.runId)"
            >
              {{ c.openRoll }}
            </AppButton>
            <AppButton
              size="small"
              reach
              tone="notice"
              kind="quiet"
              @click="emit('dismiss', view.runId)"
            >
              {{ c.dismiss }}
            </AppButton>
          </div>
        </div>
        <FactList v-bind="c.readyFacts(shots, view.removable)" tone="notice" />
      </div>

      <div v-else-if="view.state === 'nothing_new'" class="body grid min-w-0 gap-1">
        <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p data-part="card-step" class="label min-w-0">{{ c.nothingNew }}</p>
          <AppButton
            size="small"
            reach
            tone="notice"
            kind="quiet"
            @click="emit('dismiss', view.runId)"
          >
            {{ c.dismiss }}
          </AppButton>
        </div>
        <FactList v-bind="c.nothingNewFacts(view.removable)" tone="notice" />
      </div>
    </section>
  </div>
</template>
