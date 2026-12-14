<script setup lang="ts">
/**
 * The files immich-go left out of an uploaded or closed roll's upload, named under the header
 * (components/NotInImmich/README.md). Plain information on `panel`: nothing failed, and the
 * fact does not change, so it has no Dismiss and announces nothing. The first 10 show, then
 * "Show all", whose press puts focus on the first file it brought into view.
 *
 * The screen gives each roll its own note (`key`), so another roll starts again at 10.
 *
 * The first line, the facts as a list and what to do sit `space-1` apart (foundations.md
 * "Lists"), and the files `space-2` below them.
 */
import { computed, nextTick, ref, useTemplateRef } from 'vue'

import type { NotInImmichFile } from '@/api/types'
import * as copy from '@/lib/copy'

import AppButton from './AppButton.vue'
import FactList from './FactList.vue'

const props = defineProps<{ files: readonly NotInImmichFile[] }>()

const all = ref(false)
const shown = computed(() =>
  all.value ? props.files : props.files.slice(0, copy.notInImmich.shown),
)
const more = computed(() => props.files.length - shown.value.length)
/** False while a file is not in the library yet: the roll is uploaded and not closed. */
const archived = computed(() => props.files.every((file) => file.library_path !== null))
const list = useTemplateRef<HTMLUListElement>('list')

async function showAll(): Promise<void> {
  const first = shown.value.length
  all.value = true
  await nextTick()
  list.value?.querySelectorAll<HTMLElement>('[data-part="not-in-immich-file"]')[first]?.focus()
}
</script>

<template>
  <section
    v-if="files.length > 0"
    id="not-in-immich"
    class="bg-panel border-line grid justify-items-start gap-2 rounded-lg border px-4 pt-3 pb-4"
    :aria-label="copy.notInImmich.label"
    data-part="not-in-immich"
  >
    <div class="grid min-w-0 justify-items-start gap-1">
      <p class="label" data-part="heading">{{ copy.notInImmich.title(files.length) }}</p>
      <FactList v-bind="copy.notInImmich.detail(files.length, archived)" />
    </div>
    <!-- The paths take the width they need, up to 26rem, and the log's words the rest. Below
         640px the words go under the path. -->
    <ul
      ref="list"
      class="grid w-full grid-cols-[minmax(0,1fr)] gap-x-6 gap-y-1.5 sm:grid-cols-[minmax(0,max-content)_minmax(0,1fr)]"
    >
      <li
        v-for="file in shown"
        :key="file.path"
        class="col-span-full grid grid-cols-subgrid items-baseline"
        tabindex="-1"
        data-part="not-in-immich-file"
      >
        <code class="font-mono text-xs wrap-anywhere sm:max-w-[26rem]">{{
          file.library_path ?? file.path
        }}</code>
        <span class="caption text-ink-secondary wrap-anywhere" data-part="not-in-immich-reason">{{
          file.reason
        }}</span>
      </li>
      <li
        v-if="more > 0"
        class="caption text-ink-secondary col-span-full flex flex-wrap items-center gap-x-3 gap-y-1"
        data-part="not-in-immich-more"
      >
        <span>{{ copy.notInImmich.more(more) }}</span>
        <AppButton kind="quiet" size="small" reach @click="showAll">
          {{ copy.notInImmich.showAll(files.length) }}
        </AppButton>
      </li>
    </ul>
  </section>
</template>
