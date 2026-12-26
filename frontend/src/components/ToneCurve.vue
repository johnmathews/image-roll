<script setup lang="ts">
/**
 * A preset's curve over the histogram of its photos (components/ToneCurve/README.md, mockup
 * 261225-tone-curve, B): the line, its two ends and up to 5 points, the numbers of the chosen one
 * and the buttons. What the panel has under them comes in the slot. A press on the graph takes the
 * nearest point or adds one, and the same press drags it. Each point is a slider for the keyboard
 * and a screen reader.
 *
 * One photo's curve lies on top of its preset's (`photo`): the line is both, a dashed one is the
 * preset's alone, and the points are the photo's own, where `photo.rules` puts them.
 *
 * It keeps nothing: every move is the look as it would be, for the store to take.
 */
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'

import type { PresetLook } from '@/api/types'
import * as copy from '@/lib/copy'
import { LEAST_IN, MOST_IN, isEnd, removed, straight } from '@/lib/curve'
import { type CurveRules, PRESET_RULES } from '@/lib/curveRules'
import { type Histogram, outline, topOf } from '@/lib/histogram'
import { WHITE, hasCurve, sameCurve } from '@/lib/tone'
import type { ChangeKind } from '@/stores/sliders'

import AppButton from './AppButton.vue'
import NumberField from './NumberField.vue'

const props = defineProps<{
  look: PresetLook
  /** The tones of the photos without the look and with it. Null while no picture is read. */
  before: Histogram | null
  after: Histogram | null
  /** Whose tones they are: "all 15 photos". */
  of: string
  /** What the line leaves out, in words. Empty when it leaves out nothing. */
  leavesOut: string
  phone: boolean
  /** True under an open photo, where the numbers stand beside the graph. */
  wide: boolean
  photo?: {
    rules: CurveRules
    /** The preset whose curve is under the photo's, and that curve. Null without a preset. */
    preset: { name: string; curve: readonly number[]; tone: (x: number) => number | null } | null
  }
  /** Off, with a reason above it. */
  off?: boolean
}>()
const emit = defineEmits<{
  change: [look: PresetLook, kind: ChangeKind]
  /** A press that takes something away, with the words for its toast. */
  take: [look: PresetLook, text: string]
  /** The hand let go of a point. */
  rest: []
}>()

const C = copy.presets.curve
/** How near a press has to be to take a point, in px: with a pointer, and with a finger. */
const REACH = { pointer: 14, finger: 22 } as const

const rules = computed(() => props.photo?.rules ?? PRESET_RULES)
const all = computed(() => rules.value.spots(props.look))
const wanted = ref(props.look.points.length > 0 ? 1 : 0)
const chosen = computed(() => Math.min(wanted.value, all.value.length - 1))
const here = computed(() => all.value[chosen.value]!)
const atEnd = computed(() => isEnd(props.look, chosen.value))
const nameOf = (look: PresetLook, at: number): string => {
  if (at === 0) return C.ends.darkest
  return isEnd(look, at) ? C.ends.lightest : C.point(at, look.points.length)
}
const name = computed(() => nameOf(props.look, chosen.value))

const pathOf = (curve: readonly number[]): string =>
  curve
    .filter((_, at) => at % 2 === 0)
    .map((y, at) => `${at === 0 ? 'M' : 'L'}${at * 2} ${((1 - y) * 256).toFixed(1)}`)
    .join('')
const line = computed(() => pathOf(rules.value.line(props.look)))
const under = computed(() => props.photo?.preset ?? null)
/** What the preset alone makes of the tone under "In". */
const alone = computed(() =>
  under.value === null
    ? null
    : copy.edit.curve.alone(under.value.name, under.value.tone(chosen.value)),
)
const area = computed(() =>
  props.before === null ? '' : outline(props.before, topOf(props.before), true),
)
const over = computed(() =>
  props.before === null || props.after === null
    ? ''
    : outline(props.after, topOf(props.before), false),
)
const clipped = computed(() => {
  const share = (pixels: number): number =>
    props.after === null ? 0 : (100 * pixels) / props.after.all
  const [black, white] = [share(props.after?.black ?? 0), share(props.after?.white ?? 0)]
  // A tenth of the photo fills the bar, and one that shows at all is seen.
  const tall = (percent: number): string =>
    percent < 0.05 ? '0' : `${Math.min(100, 12 + 88 * Math.sqrt(percent / 10))}%`
  return { black: C.share(black), white: C.share(white), tall: [tall(black), tall(white)] }
})

const graph = useTemplateRef<HTMLElement>('graph')
const focusPoint = (at: number): void =>
  graph.value?.querySelector<HTMLElement>(`[data-point="${at}"]`)?.focus({ preventScroll: true })
async function choose(at: number): Promise<void> {
  wanted.value = at
  await nextTick()
  focusPoint(chosen.value)
}
defineExpose({ focus: (): void => focusPoint(chosen.value) })

// An Undo can take the point away that has the focus, or bring one back: that one is chosen.
watch(
  () => props.look.points,
  async (now, before) => {
    if (now.length === before.length) return
    const had = graph.value?.contains(document.activeElement) ?? false
    if (now.length > before.length) {
      wanted.value = 1 + now.findIndex(([x], at) => x !== before[at]?.[0])
      if (had) void choose(wanted.value)
      return
    }
    await nextTick()
    if (had && !graph.value?.contains(document.activeElement)) focusPoint(chosen.value)
  },
)

// ---- By hand --------------------------------------------------------------------------------
/** `look` is the last one that the drag itself asked for. */
let drag: { id: number; at: number; dx: number; dy: number; look: PresetLook } | null = null

// Z, a reset or another tab's save: the hand holds a point that may be gone or stand elsewhere,
// so it holds nothing from here until its next press.
watch(
  () => props.look,
  (now) => {
    if (drag === null || sameCurve(now, drag.look)) return
    const { id } = drag
    drag = null
    if (graph.value?.hasPointerCapture?.(id)) graph.value.releasePointerCapture(id)
    emit('rest')
  },
)

/** Where the pointer is, in tones. It may be outside the graph. */
function toneAt(event: PointerEvent, box: DOMRect): [x: number, y: number] {
  return [
    ((event.clientX - box.left) / box.width) * WHITE,
    (1 - (event.clientY - box.top) / box.height) * WHITE,
  ]
}

function pointerDown(event: PointerEvent): void {
  if (props.off || event.button !== 0 || drag !== null || graph.value === null) return
  // The point takes the focus, and no text is chosen in a drag.
  event.preventDefault()
  const box = graph.value.getBoundingClientRect()
  const [x, y] = toneAt(event, box)
  const far = all.value.map(([toneIn, toneOut]) =>
    Math.hypot(((toneIn - x) * box.width) / WHITE, ((toneOut - y) * box.height) / WHITE),
  )
  let at = far.indexOf(Math.min(...far))
  let from = all.value[at]!
  emit('rest')
  const finger = props.phone || event.pointerType === 'touch'
  const made =
    far[at]! > REACH[finger ? 'finger' : 'pointer'] ? rules.value.added(props.look, x) : null
  if (made !== null) {
    at = made.at
    from = rules.value.spots(made.look)[at]!
    emit('change', made.look, 'drag')
  }
  const look = made?.look ?? props.look
  drag = { id: event.pointerId, at, dx: from[0] - x, dy: from[1] - y, look }
  graph.value.setPointerCapture?.(event.pointerId)
  void choose(at)
}
function pointerMove(event: PointerEvent): void {
  if (drag === null || event.pointerId !== drag.id || graph.value === null) return
  const [x, y] = toneAt(event, graph.value.getBoundingClientRect())
  drag.look = rules.value.moved(props.look, drag.at, x + drag.dx, y + drag.dy)
  emit('change', drag.look, 'drag')
}
function letGo(event: PointerEvent): void {
  if (drag === null || event.pointerId !== drag.id) return
  drag = null
  emit('rest')
}

// ---- By keyboard ----------------------------------------------------------------------------
const WAYS: Readonly<Record<string, readonly [x: number, y: number]>> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, 1],
  ArrowDown: [0, -1],
}
/** A key that a point takes is handled here, so an arrow does not bring the next photo too. */
function onKeydown(event: KeyboardEvent, at: number): void {
  if (props.off || event.metaKey || event.ctrlKey || event.altKey) return
  const way = WAYS[event.key]
  if (way !== undefined) {
    const [x, y] = all.value[at]!
    const by = event.shiftKey ? 10 : 1
    const look = rules.value.moved(props.look, at, x + way[0] * by, y + way[1] * by)
    emit('change', look, `key-${at}`)
  } else if (event.key === 'Delete' || event.key === 'Backspace') {
    if (!event.repeat) remove(at)
  } else return
  event.preventDefault()
}

function add(): void {
  const made = rules.value.added(props.look)
  if (made === null) return
  emit('change', made.look, 'press')
  void choose(made.at)
}
function remove(at = chosen.value): void {
  if (isEnd(props.look, at)) return
  const left = removed(props.look, at)
  emit('take', left, C.removed(nameOf(props.look, at)))
  void choose(Math.min(at, left.points.length))
}
function reset(): void {
  emit('take', straight(props.look), C.didReset)
  void choose(0)
}
const type = (side: 'in' | 'out', value: number): void => {
  const [x, y] = here.value
  const look = rules.value.moved(
    props.look,
    chosen.value,
    side === 'in' ? value : x,
    side === 'out' ? value : y,
  )
  emit('change', look, `type-${side}-${chosen.value}`)
}
const KEY = 'inline-flex items-center gap-1'
</script>

<template>
  <section
    class="grid min-w-0 content-start gap-1"
    :class="{ 'md:grid-cols-2 md:gap-x-6': wide }"
    aria-labelledby="curve-title"
    data-part="curve"
  >
    <div class="grid min-w-0 content-start gap-1">
      <div class="flex min-h-5 items-center justify-between max-sm:sr-only">
        <h2 id="curve-title" class="title-3">{{ C.heading }}</h2>
        <AppButton
          v-if="!phone"
          class="-mr-1 h-5! px-1!"
          kind="quiet"
          :disabled="off || !hasCurve(look)"
          data-act="reset-curve"
          @click="reset"
        >
          {{ C.reset }}
        </AppButton>
      </div>
      <!-- The room round the graph is for the half of a point that stands on its edge. -->
      <!-- A finger that lifts while it moves is a fling to the browser, although nothing scrolls
           here, and Chromium takes the next tap to end it. So no touch here becomes a gesture. -->
      <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -->
      <div
        ref="graph"
        class="bg-panel relative m-1.5 h-36 touch-none shadow-[0_0_0_1px_var(--control-border)] select-none [-webkit-touch-callout:none] max-sm:h-33"
        :class="off ? 'opacity-40' : 'cursor-crosshair'"
        role="group"
        :aria-label="C.graph"
        :aria-describedby="leavesOut ? 'curve-leaves-out' : undefined"
        data-part="curve-graph"
        @touchstart.prevent
        @pointerdown="pointerDown"
        @pointermove="pointerMove"
        @pointerup="letGo"
        @pointercancel="letGo"
        @lostpointercapture="letGo"
        @contextmenu.prevent
      >
        <svg
          class="absolute inset-0 block size-full overflow-visible fill-none [&_path]:[vector-effect:non-scaling-stroke]"
          viewBox="0 0 256 256"
          preserveAspectRatio="none"
          aria-hidden="true"
          focusable="false"
        >
          <path class="fill-histogram stroke-control-border" :d="area" data-part="tones-before" />
          <path
            class="stroke-line"
            d="M64 0V256M128 0V256M192 0V256M0 64H256M0 128H256M0 192H256M0 256L256 0"
          />
          <path class="stroke-ink-secondary" :d="over" data-part="tones-after" />
          <path
            v-if="under"
            class="stroke-ink [stroke-dasharray:4_4]"
            :d="pathOf(under.curve)"
            data-part="curve-under"
          />
          <path class="stroke-ink stroke-2" :d="line" data-part="curve-line" />
        </svg>
        <i
          v-for="(tall, at) in clipped.tall"
          :key="at"
          class="bg-ink pointer-events-none absolute bottom-0 w-1"
          :class="at === 0 ? 'left-0' : 'right-0'"
          :style="{ height: tall }"
          aria-hidden="true"
        ></i>
        <!-- eslint-disable-next-line vuejs-accessibility/interactive-supports-focus -->
        <div
          v-for="([x, y], at) in all"
          :key="at"
          class="border-ink absolute -mt-1.5 -ml-1.5 size-3 rounded-sm border-2 shadow-[0_0_0_1px_var(--panel)] max-sm:-mt-2 max-sm:-ml-2 max-sm:size-4"
          :class="[at === chosen ? 'bg-ink' : 'bg-panel', off ? '' : 'cursor-grab']"
          :style="{ left: `${(x / WHITE) * 100}%`, top: `${(1 - y / WHITE) * 100}%` }"
          role="slider"
          :tabindex="off ? -1 : 0"
          :aria-disabled="off ? 'true' : undefined"
          :aria-label="nameOf(look, at)"
          aria-valuemin="0"
          :aria-valuemax="WHITE"
          :aria-valuenow="y"
          :aria-valuetext="isEnd(look, at) ? String(y) : C.value(x, y)"
          aria-orientation="vertical"
          data-part="curve-point"
          :data-point="at"
          @focus="wanted = at"
          @keydown="onKeydown($event, at)"
        ></div>
      </div>
      <p v-if="leavesOut" id="curve-leaves-out" class="caption" data-part="leaves-out">
        {{ leavesOut }}
      </p>
      <p
        v-if="under"
        class="caption text-ink-secondary flex min-w-0 flex-wrap gap-x-3"
        data-part="curve-lines"
      >
        <span class="inline-flex min-w-0 items-center gap-1"
          ><i class="border-ink w-3.5 flex-none border-t border-dashed" aria-hidden="true"></i
          ><span class="min-w-0 truncate">{{ under.name }}</span></span
        >
        <span :class="KEY"
          ><i class="border-ink w-3.5 border-t-2" aria-hidden="true"></i
          >{{ copy.edit.curve.photo }}</span
        >
      </p>
      <div class="grid gap-1 max-sm:flex max-sm:justify-between max-sm:gap-3">
        <p class="caption text-ink-secondary flex flex-wrap gap-x-3">
          <span :class="KEY"
            ><i
              class="border-control-border bg-histogram h-2.25 w-3.5 border-t"
              aria-hidden="true"
            ></i
            >{{ C.before }}</span
          >
          <span :class="KEY"
            ><i class="border-ink-secondary w-3.5 border-t" aria-hidden="true"></i
            >{{ C.after }}</span
          >
          <span class="ml-auto max-sm:sr-only" data-part="tones-of">{{ of }}</span>
        </p>
        <!-- Its line stays free while the pictures are read, so nothing under it moves. -->
        <p class="caption min-h-4" data-part="clipped">
          <template v-if="after !== null">
            {{ C.clipped.before }} <span class="code">{{ clipped.black }}</span>
            {{ C.clipped.black }}
            <span class="code">{{ clipped.white }}</span>
            {{ C.clipped.white }}
          </template>
        </p>
      </div>
    </div>

    <div class="grid min-w-0 content-start gap-1" :class="{ 'md:gap-2 md:pt-6': wide }">
      <div class="flex items-center gap-2">
        <span class="mr-auto whitespace-nowrap" data-part="curve-name">{{ name }}</span>
        <NumberField
          :label="C.in"
          :name="C.field(name, 'in')"
          :value="here[0]"
          :min="atEnd || photo ? 0 : LEAST_IN"
          :max="atEnd || photo ? WHITE : MOST_IN"
          :disabled="off || atEnd"
          @change="type('in', $event)"
        />
        <NumberField
          :label="C.out"
          :name="C.field(name, 'out')"
          :value="here[1]"
          :min="0"
          :max="WHITE"
          :disabled="off"
          @change="type('out', $event)"
        />
      </div>
      <p v-if="alone" class="caption text-ink-secondary" data-part="curve-alone">{{ alone }}</p>
      <div class="flex flex-wrap gap-2">
        <AppButton
          class="flex-1"
          size="tool"
          :disabled="off || rules.added(look) === null"
          @click="add"
        >
          {{ C.add }}
        </AppButton>
        <AppButton class="flex-1" size="tool" :disabled="off || atEnd" @click="remove()">
          {{ C.remove }}
        </AppButton>
        <AppButton
          v-if="phone"
          kind="quiet"
          size="tool"
          :disabled="off || !hasCurve(look)"
          data-act="reset-curve"
          @click="reset"
        >
          {{ C.reset }}
        </AppButton>
      </div>
      <slot />
    </div>
  </section>
</template>
