<script setup lang="ts">
/**
 * The contact sheet of one roll: the header with its counts and Approve roll, the groups, the
 * keys, the toast and, on a phone, the action bar.
 */
import { computed, nextTick, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import ApproveRoll from '@/components/ApproveRoll.vue'
import ContactSheet from '@/components/ContactSheet.vue'
import EmptyState from '@/components/EmptyState.vue'
import InlineError from '@/components/InlineError.vue'
import PhoneActionBar from '@/components/PhoneActionBar.vue'
import SheetHeader from '@/components/SheetHeader.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import UndoToast from '@/components/UndoToast.vue'
import { onControl, paletteKeycap, useShortcuts } from '@/composables/shortcuts'
import { ENTER_KEY } from '@/lib/commands'
import * as copy from '@/lib/copy'
import { rollFailure } from '@/lib/failures'
import { useRollsStore } from '@/stores/rolls'
import { useSheetStore } from '@/stores/sheet'

const props = defineProps<{ name: string }>()

const sheet = useSheetStore()
const rolls = useRollsStore()
const router = useRouter()
const grid = useTemplateRef<InstanceType<typeof ContactSheet>>('grid')

watch(
  () => props.name,
  (name) => void sheet.load(name),
  { immediate: true },
)

const ready = computed(() => sheet.status === 'ready' && sheet.roll !== null)
/** The counts while the roll loads come from the roll list, so the header does not jump. */
const counts = computed(() =>
  ready.value
    ? sheet.counts
    : (rolls.rolls.find((roll) => roll.name === props.name)?.counts ?? null),
)

const loadFailure = computed(() =>
  sheet.status === 'missing'
    ? copy.errors.unknownRoll(props.name)
    : sheet.status === 'failed' && sheet.loadError
      ? rollFailure(props.name, sheet.loadError)
      : null,
)

/** What an approved roll's upload needs, when it needs anything. */
const uploadProblem = computed(() => {
  const roll = sheet.roll
  if (!roll || roll.state !== 'approved') return null
  if (roll.upload.status === 'failed') {
    return copy.errors.upload(roll.name, sheet.figures.sending, roll.upload.reason)
  }
  return roll.upload.reason ? copy.errors.uploadWaiting(roll.upload.reason) : null
})

function open(id: number | null = sheet.focusedId): void {
  if (id === null) return
  sheet.focus(id)
  void router.push({ name: 'shot', params: { name: props.name, id } })
}

const key = paletteKeycap()
const hints = computed<KeyHint[]>(() => [
  { keys: [{ k: 'J' }, { k: 'K' }], does: copy.keys.move },
  ...(sheet.reviewable
    ? [
        { keys: [{ k: 'P' }], does: copy.keys.keep },
        { keys: [{ k: 'X' }], does: copy.keys.reject },
      ]
    : []),
  { keys: [ENTER_KEY], does: copy.keys.open },
  { keys: [key], does: copy.keys.commands },
])

/** Runs a key's action and keeps the browser from also scrolling or clicking. */
const taking =
  (action: () => void) =>
  (event: KeyboardEvent): void => {
    if (!ready.value) return
    event.preventDefault()
    action()
  }

useShortcuts({
  j: taking(() => sheet.move(1)),
  k: taking(() => sheet.move(-1)),
  ArrowRight: taking(() => sheet.move(1)),
  ArrowLeft: taking(() => sheet.move(-1)),
  ArrowDown: taking(() => grid.value?.moveRow(1)),
  ArrowUp: taking(() => grid.value?.moveRow(-1)),
  p: taking(() => void sheet.decide('keep')),
  x: taking(() => void sheet.decide('reject')),
  z: taking(() => void sheet.undo()),
  Enter: (event) => {
    // ⏎ on a button presses the button. Anywhere else it opens the focused shot.
    if (!ready.value || onControl(event)) return
    event.preventDefault()
    open()
  },
  Escape: (event) => {
    if (sheet.approval.step !== 'confirming') return
    event.preventDefault()
    sheet.cancelApprove()
  },
})

// When the approval ends, its buttons are gone. Focus goes back to the shot.
watch(
  () => sheet.reviewable,
  (reviewable, before) => {
    if (before && !reviewable) void nextTick(() => grid.value?.focusCurrent())
  },
)
</script>

<template>
  <div
    class="flex min-h-0 flex-1 flex-col overflow-y-auto sm:overflow-hidden"
    data-part="sheet-scroll"
  >
    <SheetHeader :name="name" :counts="counts">
      <ApproveRoll
        v-if="ready && sheet.roll"
        :state="sheet.roll.state"
        :reviewable="sheet.reviewable"
        :step="sheet.approval.step"
        :figures="sheet.figures"
        :upload="sheet.roll.upload"
        :just-approved="sheet.approval.justApproved"
        @begin="sheet.beginApprove()"
        @cancel="sheet.cancelApprove()"
        @confirm="sheet.confirmApprove()"
      />
      <!-- While the roll loads, the button and its line keep their room, so nothing jumps. -->
      <template v-else-if="sheet.status === 'loading'">
        <span class="invisible h-7 w-28" aria-hidden="true"></span>
        <p class="caption invisible order-4 w-full sm:order-none" aria-hidden="true">&nbsp;</p>
      </template>
    </SheetHeader>

    <div class="flex-none sm:min-h-0 sm:flex-1 sm:overflow-y-auto" data-part="sheet-region">
      <div
        v-if="
          loadFailure ||
          sheet.problem ||
          sheet.approval.failed ||
          uploadProblem ||
          (ready && sheet.roll?.state === 'ingested')
        "
        class="grid gap-3 px-3 pt-3 sm:px-6 sm:pt-4"
      >
        <InlineError v-if="loadFailure" :copy="loadFailure">
          <AppButton v-if="sheet.status === 'failed'" @click="sheet.load(name)">
            {{ copy.errors.retryRoll }}
          </AppButton>
          <AppButton v-else :to="{ name: 'rolls' }">{{ copy.actions.showRolls }}</AppButton>
        </InlineError>
        <InlineError v-if="sheet.approval.failed" :copy="sheet.approval.failed" />
        <InlineError v-if="uploadProblem" :copy="uploadProblem" />
        <InlineError v-if="sheet.problem" :copy="sheet.problem.copy">
          <AppButton v-if="sheet.problem.retry" @click="sheet.problem.retry()">
            {{ sheet.problem.retryLabel }}
          </AppButton>
        </InlineError>
        <EmptyState v-if="ready && sheet.roll?.state === 'ingested'">
          {{ copy.empty.notAnalysed }} {{ copy.empty.notAnalysedCommand }}
          <code class="font-mono text-xs wrap-anywhere">{{ copy.empty.analyseCommand(name) }}</code>
        </EmptyState>
      </div>

      <ContactSheet
        v-if="ready"
        ref="grid"
        :sections="sheet.sections"
        :focused-id="sheet.focusedId"
        @pick="sheet.focus($event)"
        @focus="sheet.focus($event)"
        @open="open($event)"
      />
      <p
        v-else-if="sheet.status === 'loading'"
        class="caption text-ink-secondary px-3 py-4 sm:px-6"
        role="status"
      >
        {{ copy.detail.loading }}
      </p>
    </div>
  </div>

  <UndoToast :toast="sheet.toast" @undo="sheet.undo()" @dismiss="sheet.dismissToast($event)" />
  <ShortcutBar class="hidden sm:flex" :hints="hints" />
  <PhoneActionBar
    v-if="ready && sheet.reviewable"
    class="sm:hidden"
    @keep="sheet.decide('keep')"
    @reject="sheet.decide('reject')"
  />
</template>
