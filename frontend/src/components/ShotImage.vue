<script setup lang="ts">
/**
 * The `<img>` of a shot's photo, for a tile, the shot detail and the large view.
 *
 * Vue would give the one `<img>` a new address, and the browser then asks the server whether the
 * picture is still the same before it draws it. Until the answer the photo is empty, or it is the old
 * picture without the turn that went with it. So the picture that `useShotPicture` fetched is put on
 * the page itself, in the place of the one before, with its own turn: both change in one frame.
 */
import { normalizeClass, onMounted, onUpdated, useAttrs, useTemplateRef } from 'vue'

import type { DrawnPicture } from '@/composables/shotPicture'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ picture: DrawnPicture; alt: string; lazy?: boolean }>()
const emit = defineEmits<{ loaded: [image: HTMLImageElement]; missed: [] }>()

const attrs = useAttrs()
const box = useTemplateRef<HTMLElement>('box')
let image: HTMLImageElement | null = null

function put(next: HTMLImageElement): void {
  next.onload = () => emit('loaded', next)
  next.onerror = () => emit('missed')
  next.draggable = false
  if (image === null) box.value!.append(next)
  else {
    image.onload = image.onerror = null
    image.replaceWith(next)
  }
  image = next
}

function draw(): void {
  const { address, element, turned, style } = props.picture
  const fetched = element !== null && element !== image
  if (image === null || fetched) put(element ?? document.createElement('img'))
  const it = image!
  it.alt = props.alt
  it.className = normalizeClass(attrs.class)
  // One that is there is drawn in the frame it is put in.
  it.decoding = element === null ? 'async' : 'sync'
  it.loading = props.lazy ? 'lazy' : 'eager'
  it.style.cssText = style
  if (turned === 0) delete it.dataset.turned
  else it.dataset.turned = String(turned)
  if (address === null) it.removeAttribute('src')
  else if (it.getAttribute('src') !== address) it.setAttribute('src', address)
  if (fetched) emit('loaded', it)
}
onMounted(draw)
onUpdated(draw)
</script>

<template>
  <span ref="box" class="contents"></span>
</template>
