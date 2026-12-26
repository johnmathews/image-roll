<script setup lang="ts">
/**
 * The top of a contact sheet (components/SheetHeader/README.md): the roll's name, its counts
 * and, in the default slot, the ApproveRoll action. A count changes the moment a decision is
 * made. The kept photos that are ready to edit are counted after the kept ones, while some are not.
 * On a phone that count has the last line, kept free while the roll is in review, so that the photos
 * under the header keep still as it comes and goes.
 */
import { computed } from 'vue'

import type { Counts, ReadyToEdit } from '@/api/types'
import * as copy from '@/lib/copy'

import StateGlyph from './StateGlyph.vue'

const props = defineProps<{
  name: string
  counts: Counts | null
  /** True once the roll is approved: the shots not marked keep are then "rejected". */
  pastReview?: boolean
  /** How many kept photos Edit opens at once. Shown until that is all of them. */
  ready?: ReadyToEdit | null
}>()

const waiting = computed(() =>
  props.ready && props.ready.ready < props.ready.of ? props.ready : null,
)
</script>

<template>
  <header
    class="border-line flex flex-none flex-wrap items-center gap-x-3 gap-y-2 border-b p-3 sm:gap-x-5 sm:px-5"
  >
    <div class="mr-auto grid min-w-0">
      <span class="caption text-ink-secondary">{{ copy.header.crumb }}</span>
      <h1 class="title-1 wrap-anywhere">{{ name }}</h1>
    </div>
    <div
      v-if="counts"
      class="order-3 w-full sm:order-none sm:w-auto sm:min-w-0 sm:flex-1 sm:basis-64"
    >
      <ul
        class="caption text-ink-secondary flex flex-wrap gap-x-3 gap-y-0.5 sm:justify-end sm:gap-x-4 sm:gap-y-0"
        data-part="counts"
      >
        <li class="inline-flex items-center gap-1 whitespace-nowrap" data-count="shots">
          <b class="title-3 text-ink">{{ counts.shots }}</b>{{
            copy.header.counts.shots(counts.shots)
          }}
        </li>
        <li class="inline-flex items-center gap-1 whitespace-nowrap" data-count="kept">
          <StateGlyph name="kept" class="text-keep" /><b class="title-3 text-ink">{{
            counts.kept
          }}</b
          >{{ copy.header.counts.kept }}
        </li>
        <!-- The one count with a reason in it, so the one that wraps when the row is too narrow. -->
        <li
          v-if="waiting"
          id="ready-to-edit"
          class="inline-flex max-w-full items-baseline gap-1 max-sm:order-last max-sm:w-full"
          data-count="ready"
        >
          <b class="title-3 text-ink">{{ waiting.ready }}</b><span class="min-w-0">{{
            copy.header.ready(waiting)
          }}</span>
        </li>
        <li class="inline-flex items-center gap-1 whitespace-nowrap" data-count="not-kept">
          <b class="title-3 text-ink">{{ counts.not_kept }}</b>{{
            pastReview ? copy.header.counts.rejected : copy.header.counts.undecided
          }}
        </li>
        <li class="inline-flex items-center gap-1 whitespace-nowrap" data-count="videos">
          <b class="title-3 text-ink">{{ counts.videos }}</b>{{
            copy.header.counts.videos(counts.videos)
          }}
        </li>
      </ul>
      <!-- The ready count's line while there is none: a line of its figure's type, so it is as tall
           at any root font size, under the list's own gap. -->
      <p
        v-if="!pastReview && !waiting"
        class="title-3 invisible mt-0.5 sm:hidden"
        aria-hidden="true"
        data-part="free-line"
      >
        &nbsp;
      </p>
    </div>
    <slot />
  </header>
</template>
