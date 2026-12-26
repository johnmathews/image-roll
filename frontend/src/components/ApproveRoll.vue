<script setup lang="ts">
/**
 * The action that ends a review (components/ApproveRoll/README.md): two presses and no dialog.
 * The first press sends nothing. It swaps the button for "Approve 17 shots", "Show discarded"
 * and "Cancel", with a line that says how many shots go to Immich and the library, how many are
 * discarded and so deleted, and that the approval cannot be undone. A roll with no shot kept
 * takes one press more. The result then takes the button's place.
 *
 * The line and the result are a heading and a list (foundations.md "Lists"): the line in
 * `caption` with its heading in `caption-strong`, at the right on a desktop with its text at
 * the left; the result in `body` with its heading in `label`, `role="status"` on the block. Kept
 * shots with edits add their facts to both: what becomes of the edits before the approval, and how
 * far their finished photos are after it.
 */
import { computed, nextTick, onMounted, useTemplateRef, watch } from 'vue'

import type { RollSummary } from '@/api/types'
import * as copy from '@/lib/copy'
import type { ApproveFigures } from '@/lib/copy'
import type { ApprovalStep } from '@/stores/sheet'

import AppButton from './AppButton.vue'
import FactList from './FactList.vue'

const props = defineProps<{
  roll: RollSummary
  step: ApprovalStep
  figures: ApproveFigures
  /** What the sheet shows during the confirm step: every shot, or only the discarded shots. */
  showing: 'all' | 'notKept'
  /** How many changes weren't saved and still have their message on screen. Approve is off. */
  blocked: number
  /** True when the roll was approved on this screen, so the result is announced. */
  justApproved: boolean
  /**
   * True when ⇧A began the confirm step: focus goes to the confirm button, so ⏎ is the second
   * press. Otherwise it goes to Cancel, and the keep-nothing step always puts it on Cancel
   * (brand-design.md §10, call 71).
   */
  focusConfirm?: boolean
  /** True once the server took the roll off its list while it was on screen. */
  left?: boolean
}>()
const emit = defineEmits<{ begin: []; cancel: []; confirm: []; toggleNotKept: [] }>()

const first = useTemplateRef<InstanceType<typeof AppButton>>('first')
const confirm = useTemplateRef<InstanceType<typeof AppButton>>('confirm')
const cancel = useTemplateRef<InstanceType<typeof AppButton>>('cancel')

const focusOn = (button: InstanceType<typeof AppButton> | null): void => {
  const element: unknown = button?.$el
  if (element instanceof HTMLElement) element.focus()
}

const confirming = computed(() => props.step === 'confirming' || props.step === 'confirmingNothing')

// Focus follows the step: onto Cancel when a confirm step appears, back onto "Approve roll"
// when it is cancelled. The safe answer is the one under the reviewer's finger. After ⇧A the
// confirm button takes focus at the second press only, so ⏎ is that press and Esc cancels. The
// keep-nothing step always focuses Cancel: no run of ⏎ approves a roll with nothing kept.
const focusStep = (): void =>
  focusOn(props.focusConfirm && props.step === 'confirming' ? confirm.value : cancel.value)

watch(
  () => props.step,
  async (step, before) => {
    await nextTick()
    if (step === 'confirming' || step === 'confirmingNothing') focusStep()
    else if (step === 'idle' && before !== 'approving' && props.roll.reviewable) {
      focusOn(first.value)
    }
  },
)

// ⇧A from the shot view opens this screen on the confirm step.
onMounted(() => {
  if (confirming.value && props.focusConfirm) focusStep()
})

const note = computed(() => {
  if (props.step === 'confirmingNothing') return copy.approve.confirmNothingNote(props.figures)
  if (props.step !== 'idle') return copy.approve.confirmNote(props.figures)
  return props.blocked > 0 ? copy.approve.blocked(props.blocked) : copy.approve.note(props.figures)
})
const result = computed(() => copy.approve.result(props.roll, props.left))
</script>

<template>
  <template v-if="roll.reviewable">
    <AppButton
      v-if="step === 'idle'"
      id="approve-roll"
      ref="first"
      kind="primary"
      reach
      :disabled="blocked > 0"
      aria-describedby="approve-note"
      @click="emit('begin')"
    >
      {{ copy.header.approve }}
    </AppButton>
    <!-- Below 640px two rows of buttons sit 16px apart, so their 44px targets never overlap. -->
    <div
      v-else-if="confirming"
      class="flex flex-wrap gap-2 max-sm:gap-y-4"
      data-part="approve-confirm"
    >
      <AppButton id="approve-confirm" ref="confirm" kind="primary" reach @click="emit('confirm')">
        {{
          step === 'confirmingNothing' ? copy.approve.confirmNothing : copy.approve.confirm(figures)
        }}
      </AppButton>
      <!-- The one control of the sheet's one filter: a look at what will be deleted. Absent
           when it would change nothing: every shot is kept, or none is. -->
      <AppButton
        v-if="showing === 'notKept' || (figures.notKept > 0 && figures.notKept < figures.total)"
        id="approve-show-discarded"
        reach
        :aria-pressed="showing === 'notKept'"
        @click="emit('toggleNotKept')"
      >
        {{ showing === 'notKept' ? copy.header.showAll : copy.header.showDiscarded }}
      </AppButton>
      <AppButton id="approve-cancel" ref="cancel" reach @click="emit('cancel')">
        {{ copy.header.cancel }}
      </AppButton>
    </div>
    <AppButton v-else kind="primary" reach busy>{{ copy.header.approving }}</AppButton>
    <!-- Never faded: when Approve roll is off, this line is what says why. A heading and a
         list sit at the right on a desktop, their text at the left. -->
    <div
      id="approve-note"
      class="caption order-4 flex w-full justify-start sm:order-none sm:justify-end"
      :class="step === 'idle' && blocked === 0 ? 'text-ink-secondary' : 'text-ink'"
      data-part="approve-note"
    >
      <p v-if="typeof note === 'string'" class="text-left">{{ note }}</p>
      <div v-else class="grid min-w-0 justify-items-start gap-1 text-left">
        <p class="caption-strong" data-part="heading">{{ note.heading }}</p>
        <FactList :items="note.items" :closing="note.closing" />
      </div>
    </div>
  </template>
  <div
    v-else-if="result"
    id="approve-result"
    class="body order-4 grid w-full min-w-0 justify-items-start gap-1 sm:order-none"
    :role="justApproved ? 'status' : undefined"
    data-part="approve-result"
  >
    <p class="label" data-part="heading">{{ result.heading }}</p>
    <FactList :items="result.items" :closing="result.closing" code-part="set-aside-path" />
  </div>
</template>
