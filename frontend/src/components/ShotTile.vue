<script setup lang="ts">
/**
 * One shot on the contact sheet (components/ShotTile/README.md, VideoTile/README.md): its photo
 * with the mark and the tags over it, and a caption of two or three lines. A decision the
 * server refused adds a line, and a shot of a closed roll whose files were set aside or deleted
 * says so where its photo was. A kept shot's stars follow "Kept" (mockup 261216-star-ratings).
 *
 * A click or a tap gives the shot focus. A click or a tap on the shot that has focus opens it.
 *
 * Everything it shows is computed from its props, but for the turns that R pressed on its photo, which
 * the store counts. The sheet moves focus. Its one piece of state is whether the thumbnail failed.
 */
import { computed, ref, useTemplateRef } from 'vue'

import type { Shot } from '@/api/types'
import { useShotPicture } from '@/composables/shotPicture'
import * as copy from '@/lib/copy'
import type { RefusedKind } from '@/lib/copy'
import { isVideo } from '@/lib/navigation'
import {
  editTagOf,
  formatTagOf,
  lengthOf,
  rankOf,
  reasonsOf,
  scoreOf,
  starsOf,
  stateIs,
  stateOf,
  suggestionOf,
  unscoredOf,
} from '@/lib/shot'

import { useSheetStore } from '@/stores/sheet'

import AppButton from './AppButton.vue'
import PencilMark from './PencilMark.vue'
import PhotoTag from './PhotoTag.vue'
import ShotStars from './ShotStars.vue'
import ShotImage from './ShotImage.vue'
import StateGlyph from './StateGlyph.vue'

const props = defineProps<{
  shot: Shot
  /** How many shots of its group have a rank: the "5" in "2 of 5". */
  ranked: number
  /** True when it is the one shot of its group: it is not "Suggested" then. */
  alone?: boolean
  focused: boolean
  /** The change the server refused for this shot. The caption says so until it is dealt with. */
  refused?: RefusedKind
  /** True when the shot's files are in `_rejected/<roll>/`: there is no photo to show. */
  setAside?: boolean
  /** True when those files have been deleted. */
  deleted?: boolean
}>()

const emit = defineEmits<{
  /** A click or a tap on the shot while another has focus. */
  pick: [id: number]
  /** A click or a tap on the shot while it has focus. */
  open: [id: number]
  /** The preview was asked for again. */
  retry: [id: number]
}>()

const failed = ref(false)
const attempt = ref(0)

/** The first press gives focus and the next one opens, however long after: no double click. */
function press(): void {
  if (props.focused) emit('open', props.shot.id)
  else emit('pick', props.shot.id)
}

const tile = useTemplateRef<HTMLElement>('tile')
const sheet = useSheetStore()
const picture = useShotPicture(() => props.shot, 'thumb_url', {
  among: () => tile.value,
  turns: () => ({ id: props.shot.id, ...sheet.turnsOf(props.shot) }),
})
const { drawn } = picture
function pictureMissed(): void {
  if (!picture.missed()) failed.value = true
}

function retryPreview(): void {
  failed.value = false
  attempt.value += 1
  emit('retry', props.shot.id)
}

const video = computed(() => isVideo(props.shot))
const state = computed(() => stateOf(props.shot))
/** The mark over the photo: the loop, the cross or none. Kept only goes by it too. */
const MARKS = { kept: 'keep', rejected: 'reject', not_viewed: 'none' } as const
const mark = computed(() => MARKS[stateIs(props.shot)])
const stars = computed(() => starsOf(props.shot))
const suggestion = computed(() => suggestionOf(props.shot, props.alone))
/** The suggested photo stands out until it is kept or rejected. Then its small tag stays. */
const bordered = computed(
  () => suggestion.value?.pick === true && stateIs(props.shot) === 'not_viewed',
)
const score = computed(() => scoreOf(props.shot))
const editTag = computed(() => editTagOf(props.shot, { missing: failed.value, small: true }))
const rank = computed(() => rankOf(props.shot, props.ranked))
const reasons = computed(() => reasonsOf(props.shot).join(' · '))
const length = computed(() => lengthOf(props.shot))
const unscored = computed(() => unscoredOf(props.shot))
/** What the photo's place says when the shot's files have left the roll, or null. */
const gone = computed(() =>
  props.setAside ? copy.tile.setAside : props.deleted ? copy.tile.deleted : null,
)

const label = computed(() =>
  copy.shotLabel({
    number: props.shot.frame,
    name: props.shot.name,
    state: state.value.word,
    stars: stars.value,
    edited: props.shot.edited === true,
    editProblem: failed.value ? null : (props.shot.edited_pictures?.problem?.message ?? null),
    quick: props.shot.edited_pictures?.quick === true && !failed.value,
    score: score.value,
    rank: rank.value,
    suggestion: suggestion.value?.text ?? null,
    video: video.value,
    notes: [
      ...(gone.value ? [gone.value] : []),
      ...(props.refused ? [copy.tile.refused(props.refused)] : []),
    ],
  }),
)
</script>

<template>
  <!-- The keys for a shot are the sheet's (H, J, K, L, P, U, X, ⏎), handled once for the whole page. -->
  <!-- While a toast shows (data-toast on the sheet), a tile brought into view stops clear of it. -->
  <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events, vuejs-accessibility/no-static-element-interactions -->
  <article
    ref="tile"
    class="grid min-w-0 cursor-default content-start gap-2 rounded-md outline-offset-2 in-data-toast:scroll-mb-18"
    :class="focused ? 'outline-focus outline-4' : 'outline-none'"
    :data-shot-id="shot.id"
    :data-state="shot.decision"
    :data-mark="mark"
    :aria-label="label"
    :aria-current="focused ? 'true' : undefined"
    :tabindex="focused ? 0 : -1"
    @click="press"
  >
    <div class="relative aspect-3/2">
      <!-- Under the border the photo is as round as the border, or its corners would stick out. -->
      <div
        class="bg-canvas absolute inset-0 overflow-hidden"
        :class="bordered ? 'rounded-lg' : 'rounded-xs'"
      >
        <ShotImage
          v-if="shot.thumb_url && !failed"
          :key="attempt"
          :picture="drawn"
          alt=""
          lazy
          class="block size-full object-contain"
          :class="{ 'opacity-36 grayscale-75': mark === 'reject' }"
          @missed="pictureMissed"
        />
        <div
          v-else-if="failed"
          class="text-ink-secondary absolute inset-0 grid place-content-center justify-items-center gap-1.5 px-1 pt-1 pb-5.5 text-center"
        >
          <p class="caption-strong text-error-ink inline-flex items-center gap-1">
            <StateGlyph name="error" />{{ copy.tile.previewFailed }}
          </p>
          <AppButton size="small" :tabindex="focused ? 0 : -1" @click.stop="retryPreview">
            {{ copy.tile.retryPreview }}
          </AppButton>
        </div>
        <!-- No photo to show. Set aside: the files are in `_rejected/` on the server, and nothing
             is missing or failed. Deleted: they are gone. No preview: the analysis read no file
             of the shot. The words sit on a patch of the box's own colour, over the loop of a
             kept shot. A video's disc joins them in one stack, so neither covers the other. -->
        <div
          v-else
          class="caption text-ink-secondary absolute inset-0 z-10 grid place-content-center justify-items-center gap-1 px-1 pt-1 pb-5.5 text-center"
          data-part="no-photo"
        >
          <!-- Without a poster the disc would vanish into the canvas box, so it takes a border. -->
          <span
            v-if="video"
            class="bg-canvas text-ink border-control-border inline-flex size-7.5 items-center justify-center rounded-full border"
            data-part="play"
          >
            <StateGlyph name="video" class="ml-0.5" />
          </span>
          <span
            class="bg-canvas rounded-xs px-1.5 py-0.5"
            :data-part="setAside ? 'set-aside' : deleted ? 'deleted' : 'no-preview-words'"
          >
            {{ gone ?? copy.tile.noPreview }}
          </span>
        </div>
      </div>
      <!-- There is nothing to cross out where the photo has gone. -->
      <PencilMark
        v-if="mark === 'keep' || (mark === 'reject' && gone === null)"
        :state="mark"
        :number="shot.frame"
      />
      <!-- Inside the photo's edge, so that it moves nothing and stays apart from the focus ring. -->
      <span
        v-if="bordered"
        class="border-suggested pointer-events-none absolute inset-0 rounded-lg border-5"
        data-part="suggested-border"
        aria-hidden="true"
      ></span>
      <PhotoTag
        v-if="suggestion"
        :pick="suggestion.pick"
        :corner="bordered"
        class="absolute"
        :class="bordered ? 'top-0 left-0' : 'top-2 left-2'"
      >
        {{ suggestion.text }}
      </PhotoTag>
      <!-- Where a narrow tile has no room for both, the edit's tag goes above the formats. -->
      <span class="absolute right-2 bottom-2 left-2 flex flex-wrap-reverse gap-1">
        <PhotoTag>{{ formatTagOf(shot) }}</PhotoTag>
        <PhotoTag v-if="editTag" data-tag="edited">{{ editTag }}</PhotoTag>
      </span>
      <!-- The play disc of a video with a poster: in the middle, over the picture. -->
      <span
        v-if="video && shot.thumb_url && !failed"
        class="bg-canvas text-ink absolute top-1/2 left-1/2 -mt-3.75 -ml-3.75 inline-flex size-7.5 items-center justify-center rounded-full"
        data-part="play"
      >
        <StateGlyph name="video" class="ml-0.5" />
      </span>
      <template v-if="video">
        <PhotoTag v-if="length" class="absolute right-2 bottom-2">{{ length }}</PhotoTag>
      </template>
    </div>

    <div class="grid min-w-0 gap-0.5">
      <div class="flex min-w-0 items-baseline justify-between gap-2">
        <span class="code min-w-0 truncate">
          <span class="mr-1.5">{{ shot.frame }}</span>
          <span class="text-ink-secondary font-normal">{{ shot.name }}</span>
        </span>
        <span v-if="video && length" class="code whitespace-nowrap">{{ length }}</span>
        <span v-else-if="score !== null" class="code whitespace-nowrap">
          <span class="caption text-ink-secondary mr-1">{{ copy.tile.score }}</span>{{ score }}
        </span>
      </div>
      <!-- A narrow tile with five stars wraps: the rank drops to its own line, at the right. -->
      <div class="flex min-w-0 flex-wrap items-baseline justify-between gap-x-2">
        <span
          class="inline-flex items-center gap-1 whitespace-nowrap"
          :class="state.tone"
          data-part="state"
        >
          <StateGlyph :name="state.glyph" class="self-center" />{{ state.word
          }}<ShotStars v-if="stars !== null" :stars="stars" class="ml-0.5" />
        </span>
        <span v-if="rank" class="caption text-ink-secondary ml-auto whitespace-nowrap">{{
          rank
        }}</span>
        <span v-else-if="video" class="caption text-ink-secondary ml-auto whitespace-nowrap">
          {{ unscored }}
        </span>
      </div>
      <p v-if="reasons" class="caption" data-part="reasons">{{ reasons }}</p>
      <p v-else-if="unscored && !video" class="caption text-ink-secondary">{{ unscored }}</p>
      <!-- An error, so the error colour and glyph. -->
      <p
        v-if="refused"
        class="caption-strong text-error-ink flex items-start gap-1"
        data-part="refused"
      >
        <StateGlyph name="error" class="mt-0.5 size-3!" /><span>{{
          copy.tile.refused(refused)
        }}</span>
      </p>
    </div>
  </article>
</template>
