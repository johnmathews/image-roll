<script setup lang="ts">
/**
 * The action that ends a review (components/ApproveRoll/README.md): two presses and no dialog.
 * The first press sends nothing. It swaps the button for "Approve 17 shots", "Show not kept" and
 * "Cancel", with a line that says how many shots go to Immich and the library, how many are not
 * kept and so set aside and deleted, and that the approval cannot be undone. A roll with no shot
 * kept takes one press more. The result then takes the button's place.
 */
import { computed, nextTick, useTemplateRef, watch } from 'vue'

import type { RollSummary } from '@/api/types'
import * as copy from '@/lib/copy'
import type { ApproveFigures } from '@/lib/copy'
import type { ApprovalStep } from '@/stores/sheet'

import AppButton from './AppButton.vue'

const props = defineProps<{
  roll: RollSummary
  step: ApprovalStep
  figures: ApproveFigures
  /** What the sheet shows during the confirm step: every shot, or only the shots not kept. */
  showing: 'all' | 'notKept'
  /** How many changes weren't saved and still have their message on screen. Approve is off. */
  blocked: number
  /** True when the roll was approved on this screen, so the result is announced. */
  justApproved: boolean
}>()
const emit = defineEmits<{ begin: []; cancel: []; confirm: []; toggleNotKept: [] }>()

const first = useTemplateRef<InstanceType<typeof AppButton>>('first')
const cancel = useTemplateRef<InstanceType<typeof AppButton>>('cancel')

const focusOn = (button: InstanceType<typeof AppButton> | null): void => {
  const element: unknown = button?.$el
  if (element instanceof HTMLElement) element.focus()
}

const confirming = computed(() => props.step === 'confirming' || props.step === 'confirmingNothing')

// Focus follows the step: onto Cancel when a confirm step appears, back onto "Approve roll"
// when it is cancelled. The safe answer is the one under the reviewer's finger.
watch(
  () => props.step,
  async (step, before) => {
    await nextTick()
    if (step === 'confirming' || step === 'confirmingNothing') focusOn(cancel.value)
    else if (step === 'idle' && before !== 'approving' && props.roll.reviewable) {
      focusOn(first.value)
    }
  },
)

const note = computed(() => {
  if (props.step === 'confirmingNothing') return copy.approve.confirmNothingNote(props.figures)
  if (props.step !== 'idle') return copy.approve.confirmNote(props.figures)
  return props.blocked > 0 ? copy.approve.blocked(props.blocked) : copy.approve.note(props.figures)
})
const result = computed(() => copy.approve.result(props.roll))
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
      <AppButton id="approve-confirm" kind="primary" reach @click="emit('confirm')">
        {{
          step === 'confirmingNothing' ? copy.approve.confirmNothing : copy.approve.confirm(figures)
        }}
      </AppButton>
      <!-- The one control of the sheet's one filter: a look at what will be deleted. Absent
           when it would change nothing: every shot is kept, or none is. -->
      <AppButton
        v-if="showing === 'notKept' || (figures.notKept > 0 && figures.notKept < figures.total)"
        id="approve-show-not-kept"
        reach
        :aria-pressed="showing === 'notKept'"
        @click="emit('toggleNotKept')"
      >
        {{ showing === 'notKept' ? copy.header.showAll : copy.header.showNotKept }}
      </AppButton>
      <AppButton id="approve-cancel" ref="cancel" reach @click="emit('cancel')">
        {{ copy.header.cancel }}
      </AppButton>
    </div>
    <AppButton v-else kind="primary" reach busy>{{ copy.header.approving }}</AppButton>
    <!-- Never faded: when Approve roll is off, this line is what says why. -->
    <p
      id="approve-note"
      class="caption order-4 w-full text-left sm:order-none sm:text-right"
      :class="step === 'idle' && blocked === 0 ? 'text-ink-secondary' : 'text-ink'"
      data-part="approve-note"
    >
      {{ note }}
    </p>
  </template>
  <p
    v-else-if="result"
    class="order-4 flex w-full items-start gap-1.5 sm:order-none"
    :role="justApproved ? 'status' : undefined"
    data-part="approve-result"
  >
    <span>
      {{ result.text }}
      <template v-if="result.path">
        <code class="font-mono text-xs wrap-anywhere" data-part="set-aside-path">{{
          result.path
        }}</code>
        {{ result.rest }}
      </template>
    </span>
  </p>
</template>
