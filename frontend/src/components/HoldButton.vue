<script setup lang="ts">
/**
 * A button that acts while it is held (components/Button/README.md, "Acts while held"): by a
 * pointer, a finger or the space bar. It lets go when they do, and also when the window or the
 * button loses focus, a touch is cancelled, or the button turns off or goes away: nothing may
 * stay on because a release went elsewhere.
 */
import { onBeforeUnmount, onMounted, watch } from 'vue'

import AppButton from './AppButton.vue'

const props = withDefaults(defineProps<{ disabled?: boolean }>(), { disabled: false })
const held = defineModel<boolean>('held', { required: true })

const hold = (): void => {
  if (!props.disabled) held.value = true
}
const letGo = (): void => {
  if (held.value) held.value = false
}

function pointerDown(event: PointerEvent): void {
  if (event.button === 0) hold()
}
function keyDown(event: KeyboardEvent): void {
  if (event.key !== ' ') return
  // Its click on release, and the page's scroll.
  event.preventDefault()
  hold()
}
const keyUp = (event: KeyboardEvent): void => {
  if (event.key === ' ') letGo()
}

watch(
  () => props.disabled,
  (off) => {
    if (off) letGo()
  },
)

onMounted(() => {
  window.addEventListener('pointerup', letGo)
  window.addEventListener('pointercancel', letGo)
  window.addEventListener('keyup', keyUp)
  window.addEventListener('blur', letGo)
})
onBeforeUnmount(() => {
  letGo()
  window.removeEventListener('pointerup', letGo)
  window.removeEventListener('pointercancel', letGo)
  window.removeEventListener('keyup', keyUp)
  window.removeEventListener('blur', letGo)
})
</script>

<template>
  <AppButton
    size="tool"
    class="touch-none select-none [-webkit-touch-callout:none]"
    :disabled="disabled"
    :aria-pressed="held ? 'true' : 'false'"
    @pointerdown="pointerDown"
    @keydown="keyDown"
    @blur="letGo"
    @contextmenu.prevent
  >
    <slot />
  </AppButton>
</template>
