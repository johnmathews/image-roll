<script setup lang="ts">
/**
 * What went wrong with a roll's finished photos, under the header (components/ApproveRoll/README.md,
 * "The finished photos"): their service does not come, some of them failed, or the last press of
 * "Try again" did nothing. Each is an InlineError. The failed photos stand in it by name, each with
 * the server's reason beside it, the first 10 and then "Show all", as in the note of files that are
 * not in Immich.
 *
 * "Try again" is there while it helps one of them at least. For the others the reason says what does.
 */
import { computed, nextTick, ref, useTemplateRef } from 'vue'

import type { FinishedPhotos, RollSummary } from '@/api/types'
import * as copy from '@/lib/copy'
import type { ErrorCopy } from '@/lib/copy'

import AppButton from './AppButton.vue'
import InlineError from './InlineError.vue'

const props = defineProps<{
  photos: FinishedPhotos
  roll: RollSummary
  retrying: boolean
  /** Why the last press did nothing, or null. */
  failure: ErrorCopy | null
}>()
const emit = defineEmits<{ retry: [] }>()

const F = copy.finished
const failures = computed(() => props.photos.failures)

/** Whether Immich has the originals of every failed photo, as far as immich-go's log says. */
const originalsInImmich = computed(() => {
  const leftOut = new Set(
    (props.roll.not_in_immich?.files ?? []).map(({ path }) => path.replace(/\.[^./]*$/, '')),
  )
  return failures.value.every(({ shot_key: key }) => !leftOut.has(key))
})
const failed = computed(() =>
  failures.value.length === 0
    ? null
    : F.failed(props.photos, {
        state: props.roll.state,
        originalsInImmich: originalsInImmich.value,
      }),
)
const canRetry = computed(() => failures.value.some((each) => each.can_retry))

const all = ref(false)
const shown = computed(() => (all.value ? failures.value : failures.value.slice(0, F.shown)))
const more = computed(() => failures.value.length - shown.value.length)
const list = useTemplateRef<HTMLUListElement>('list')

async function showAll(): Promise<void> {
  const first = shown.value.length
  all.value = true
  await nextTick()
  list.value?.querySelectorAll<HTMLElement>('[data-part="finished-photo-failed"]')[first]?.focus()
}
</script>

<template>
  <InlineError
    v-if="photos.not_started"
    id="finished-photos-not-started"
    :copy="F.notStarted(photos.not_started, !roll.not_in_immich?.files.length)"
  />
  <InlineError v-if="failed" id="finished-photos-failed" :copy="failed">
    <ul ref="list" class="grid w-full gap-1" data-part="finished-photos-failures">
      <li
        v-for="each in shown"
        :key="each.id"
        class="grid grid-cols-[minmax(0,1fr)] items-baseline gap-x-4 gap-y-0.5 sm:grid-cols-[minmax(0,9rem)_minmax(0,60ch)]"
        tabindex="-1"
        data-part="finished-photo-failed"
      >
        <code class="font-mono text-xs wrap-anywhere">{{ each.name }}</code>
        <span class="caption text-ink-secondary wrap-anywhere" data-part="finished-photo-reason">{{
          each.reason
        }}</span>
      </li>
      <li
        v-if="more > 0"
        class="caption text-ink-secondary flex flex-wrap items-center gap-x-3 gap-y-1"
        data-part="finished-photos-more"
      >
        <span>{{ F.more(more) }}</span>
        <AppButton id="finished-photos-show-all" kind="quiet" size="small" reach @click="showAll">
          {{ F.showAll(failures.length) }}
        </AppButton>
      </li>
    </ul>
    <AppButton
      v-if="canRetry"
      id="finished-photos-retry"
      reach
      :busy="retrying"
      @click="emit('retry')"
    >
      {{ retrying ? F.retrying : F.retry }}
    </AppButton>
  </InlineError>
  <InlineError v-if="failure" id="finished-photos-not-retried" :copy="failure" />
</template>
