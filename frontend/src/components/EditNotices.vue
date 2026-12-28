<script setup lang="ts">
/**
 * What the Edit view's panel says above its controls (components/PanelNotice/README.md): a save or a
 * drawing that failed on every part, an exposure that didn't come, then why the presets or the tones of this part are off, or what
 * to check about the presets or the crop.
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import * as copy from '@/lib/copy'
import type { DrawingError } from '@/lib/drawingError'
import { formatWord } from '@/lib/edit'
import { serverSays } from '@/lib/failures'
import { useEditStore } from '@/stores/edit'

import AppButton from './AppButton.vue'
import PanelNotice from './PanelNotice.vue'

const props = defineProps<{
  part: 'preset' | 'tones' | 'crop'
  /** Why the browser could not draw the photo, or null. */
  drawing: DrawingError | null
}>()
const emit = defineEmits<{ redraw: [] }>()

const N = copy.edit.notice
/** The server mostly answers at once that the RAW is there. Only a longer wait is said. */
const UNSAID_MS = 400

const edit = useEditStore()
const presetsOff = computed(() => edit.shot?.edit?.presets_off ?? null)
const format = computed(() => (edit.files.camera === null ? '' : formatWord(edit.files.camera)))

const notSaved = computed(() => {
  const error = edit.saveError
  if (error === null) return null
  const reason = serverSays(error)
  const why = reason === null ? 'silent' : error.code === 'edit_conflict' ? 'elsewhere' : 'refused'
  return {
    copy: N.notSaved(edit.name, why),
    // The app's own words say what a conflict is, in the page's terms.
    reason: why === 'refused' ? reason : null,
  }
})

/** A works on every part, so its failure stands on every one. */
const notExposed = computed(() => {
  if (edit.autoError === null) return null
  const reason = serverSays(edit.autoError)
  return { copy: N.notExposed(edit.name, reason === null), reason }
})

const patient = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
watch(
  () => edit.raw === null && edit.rawState === 'waiting',
  (unsaid) => {
    clearTimeout(timer)
    patient.value = false
    if (unsaid) timer = setTimeout(() => (patient.value = true), UNSAID_MS)
  },
  { immediate: true },
)
onBeforeUnmount(() => clearTimeout(timer))

const kept = computed(() => edit.hidden)
/** The LUTs of this camera that are damaged, in the server's words. Known with the RAW file. */
const damage = computed(() => edit.raw?.drawing?.looks_problem ?? null)
/** The Preset part has a reason of its own in place of the wait, when no preset can come. */
const noPreset = computed(() => props.part === 'preset' && presetsOff.value !== null)
const ownReason = computed(() => {
  const { shot } = edit
  // With a damaged LUT, `damaged` says what to do. Two notices on one matter would disagree.
  if (!noPreset.value || presetsOff.value === 'damaged' || shot === null) return null
  if (presetsOff.value === 'no_preset_fits' && damage.value !== null) return null
  return presetsOff.value === 'no_raw'
    ? N.noRaw(shot.name, format.value)
    : N.otherCamera(shot.name, shot.model, edit.tonesWork)
})
const waiting = computed(() => {
  if (props.part === 'crop' || noPreset.value || edit.rawState !== 'waiting') return null
  if (edit.raw === null && !patient.value) return null
  const presets = presetsOff.value === null
  const analysis = edit.raw?.state === 'waiting_for_analysis' ? edit.raw.analysis : null
  return analysis === null
    ? N.preparing(presets, kept.value)
    : N.analysis(analysis.done, analysis.total, presets, kept.value)
})
const failed = computed(() => {
  if (props.part === 'crop' || noPreset.value || edit.rawState !== 'failed') return null
  const why = edit.raw?.reason
  const { rawError } = edit
  const reason = why
    ? [why.message, why.hint].filter(Boolean).join(' ')
    : rawError
      ? serverSays(rawError)
      : null
  return { copy: N.failed(kept.value, rawError !== null && reason === null), reason }
})
/** The two files could not be lined up (brand-design.md §10, call 146). */
const check = computed(() =>
  edit.source === 'raw' &&
  edit.files.camera !== null &&
  edit.raw?.drawing != null &&
  edit.raw.drawing.place === null
    ? N.check(edit.name, format.value)
    : null,
)
const notDrawn = computed(() => {
  const error = props.drawing
  // `stopped` is a picture that nobody waits for any more.
  if (error === null || error.kind === 'stopped') return null
  if (error.kind !== 'preset_gone') return copy.edit.notDrawn(edit.name, 'browser')
  return copy.edit.notDrawn(edit.name, damage.value === null ? 'preset' : 'damaged')
})
/**
 * On the Preset part, and beside the edits that can't be shown for it. Before the RAW file is there
 * the server says only that no preset is left, and the notice has no reason under it yet.
 */
const damaged = computed(
  () =>
    (noPreset.value && presetsOff.value === 'damaged') ||
    (damage.value !== null && (props.part === 'preset' || props.drawing?.kind === 'preset_gone')),
)
</script>

<template>
  <PanelNotice v-if="notSaved" kind="failure" :copy="notSaved.copy" :reason="notSaved.reason" />
  <PanelNotice v-if="notDrawn" kind="failure" :copy="notDrawn">
    <AppButton class="px-3!" size="tool" @click="emit('redraw')">{{
      copy.edit.drawAgain
    }}</AppButton>
  </PanelNotice>
  <PanelNotice
    v-if="notExposed"
    id="edit-not-exposed"
    kind="failure"
    :copy="notExposed.copy"
    :reason="notExposed.reason"
  />
  <PanelNotice v-if="ownReason" kind="off" :copy="ownReason" />
  <PanelNotice
    v-if="damaged"
    id="edit-presets-damaged"
    kind="check"
    :copy="N.damaged(edit.tonesWork)"
    :reason="damage"
  />
  <PanelNotice v-if="waiting" kind="wait" :copy="waiting" />
  <PanelNotice v-if="failed" kind="failure" :copy="failed.copy" :reason="failed.reason">
    <AppButton class="px-3!" size="tool" data-act="retry-raw" @click="edit.askForRaw(true)">{{
      N.retry
    }}</AppButton>
  </PanelNotice>
  <PanelNotice v-if="check" kind="check" :copy="check" />
</template>
