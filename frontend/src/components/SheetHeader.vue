<script setup lang="ts">
/**
 * The top of a contact sheet (components/SheetHeader/README.md): the roll's name, its counts,
 * how the sheet shows (the slot `controls`) and, in the default slot, the ApproveRoll action. It is
 * laid out by the room it has (styles/main.css, .sheet-head). A count changes the moment a decision is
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
  /** True once the roll is approved: every shot it did not keep is then "rejected". */
  pastReview?: boolean
  /** How many kept photos Edit opens at once. Shown until that is all of them. */
  ready?: ReadyToEdit | null
}>()

const COUNT = 'inline-flex items-center gap-1 whitespace-nowrap'
const rejected = computed(() => {
  if (!props.counts) return 0
  return props.counts.not_kept - (props.pastReview ? 0 : props.counts.not_viewed)
})
const waiting = computed(() =>
  props.ready && props.ready.ready < props.ready.of ? props.ready : null,
)
</script>

<template>
  <div class="sheet-head-room flex-none">
    <header class="sheet-head">
      <div class="grid min-w-0">
        <span class="caption text-ink-secondary">{{ copy.header.crumb }}</span>
        <h1 class="title-1 wrap-anywhere">{{ name }}</h1>
      </div>
      <div class="sheet-counts min-w-0">
        <template v-if="counts">
          <ul
            class="caption text-ink-secondary flex flex-wrap gap-x-4 max-sm:gap-x-3 max-sm:gap-y-0.5"
            data-part="counts"
          >
            <li :class="COUNT" data-count="shots">
              <b class="title-3 text-ink">{{ copy.figure(counts.shots) }}</b>{{
                copy.header.counts.shots(counts.shots)
              }}
            </li>
            <li :class="COUNT" data-count="kept">
              <StateGlyph name="kept" class="text-keep" /><b class="title-3 text-ink">{{
                copy.figure(counts.kept)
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
            <li :class="COUNT" data-count="rejected">
              <StateGlyph name="rejected" class="text-reject" /><b class="title-3 text-ink">{{
                copy.figure(rejected)
              }}</b
              >{{ copy.header.counts.rejected }}
            </li>
            <li v-if="!pastReview" :class="COUNT" data-count="not-viewed">
              <b class="title-3 text-ink">{{ copy.figure(counts.not_viewed) }}</b>{{
                copy.header.counts.notViewed
              }}
            </li>
            <li :class="COUNT" data-count="videos">
              <b class="title-3 text-ink">{{ copy.figure(counts.videos) }}</b>{{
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
        </template>
      </div>
      <slot name="controls" />
      <slot />
    </header>
  </div>
</template>
