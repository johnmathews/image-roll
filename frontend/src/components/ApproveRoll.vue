<script setup lang="ts">
/**
 * The action that ends a review (components/ApproveRoll/README.md): two presses and no dialog.
 * The first press sends nothing. It swaps the button for "Approve 39 shots" and "Cancel", with
 * a line that says the approval cannot be undone. The result then takes the button's place.
 */
import { computed, nextTick, useTemplateRef, watch } from 'vue'

import type { RollState, UploadInfo } from '@/api/types'
import * as copy from '@/lib/copy'
import type { ApproveFigures } from '@/lib/copy'
import type { ApprovalStep } from '@/stores/sheet'

import AppButton from './AppButton.vue'

const props = defineProps<{
  state: RollState
  reviewable: boolean
  step: ApprovalStep
  figures: ApproveFigures
  upload: UploadInfo
  /** True when the roll was approved on this screen, so the result is announced. */
  justApproved: boolean
}>()
const emit = defineEmits<{ begin: []; cancel: []; confirm: [] }>()

const first = useTemplateRef<InstanceType<typeof AppButton>>('first')
const cancel = useTemplateRef<InstanceType<typeof AppButton>>('cancel')

const focusOn = (button: InstanceType<typeof AppButton> | null): void => {
  const element: unknown = button?.$el
  if (element instanceof HTMLElement) element.focus()
}

// Focus follows the step: onto Cancel when the second step appears, back onto "Approve roll"
// when it is cancelled. The safe answer is the one under the reviewer's finger.
watch(
  () => props.step,
  async (step, before) => {
    await nextTick()
    if (step === 'confirming') focusOn(cancel.value)
    else if (step === 'idle' && before === 'confirming' && props.reviewable) focusOn(first.value)
  },
)

const result = computed(() =>
  props.state === 'uploaded'
    ? copy.approve.uploaded(props.figures)
    : copy.approve.approved(props.figures, props.upload.status),
)
</script>

<template>
  <template v-if="reviewable">
    <AppButton v-if="step === 'idle'" ref="first" kind="primary" @click="emit('begin')">
      {{ copy.header.approve }}
    </AppButton>
    <div v-else-if="step === 'confirming'" class="flex flex-wrap gap-2">
      <AppButton kind="primary" @click="emit('confirm')">{{
        copy.approve.confirm(figures)
      }}</AppButton>
      <AppButton ref="cancel" @click="emit('cancel')">{{ copy.header.cancel }}</AppButton>
    </div>
    <AppButton v-else kind="primary" busy>{{ copy.header.approving }}</AppButton>
    <p
      class="caption order-4 w-full text-left sm:order-none sm:text-right"
      :class="step === 'idle' ? 'text-ink-secondary' : 'text-ink'"
      data-part="approve-note"
    >
      {{ step === 'idle' ? copy.approve.note(figures) : copy.approve.confirmNote(figures) }}
    </p>
  </template>
  <p
    v-else-if="state === 'approved' || state === 'uploaded'"
    class="order-4 flex w-full items-start gap-1.5 sm:order-none"
    :role="justApproved ? 'status' : undefined"
    data-part="approve-result"
  >
    <span>{{ result }}</span>
  </p>
</template>
