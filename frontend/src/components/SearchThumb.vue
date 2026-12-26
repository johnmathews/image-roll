<script setup lang="ts">
/**
 * The photo of a search row, 48 by 32 px: with its edit on it when it has one, by the rules of the
 * sheet's tile (composables/shotPicture.ts). The plain one stands in while the server makes it.
 */
import { computed, useTemplateRef } from 'vue'

import type { EditedPictures, FoundShot } from '@/api/types'
import { useShotPicture } from '@/composables/shotPicture'

const props = defineProps<{
  shot: Pick<FoundShot, 'thumb_url' | 'edited_pictures'>
  /** What the box says without a photo. */
  none: string
}>()

const box = useTemplateRef<HTMLElement>('box')

/** From the API's own preview address only. */
const own = (address: string | null | undefined): boolean =>
  address?.startsWith('/api/shots/') === true
const shown = computed(() => {
  const plain = props.shot.thumb_url
  if (!own(plain)) return null
  const edited: EditedPictures | null | undefined = props.shot.edited_pictures
  return {
    thumb_url: plain,
    preview_url: null,
    edited_pictures: own(edited?.thumb_url) ? edited : null,
  }
})
const { src, missed } = useShotPicture(() => shown.value, 'thumb_url', {
  among: () => box.value,
  behind: true,
})
</script>

<template>
  <span ref="box" class="bg-canvas relative h-8 w-12 flex-none overflow-hidden rounded-xs">
    <img
      v-if="shown"
      :src="src ?? undefined"
      alt=""
      class="block h-full w-full object-cover"
      loading="lazy"
      @error="missed"
    />
    <span
      v-else
      class="text-ink-secondary absolute inset-0 grid place-items-center text-center text-[10px] leading-3"
      >{{ none }}</span
    >
  </span>
</template>
