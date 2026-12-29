<script setup lang="ts">
/**
 * One or two sentences about a control, on hover and on keyboard focus (components/Tooltip/README.md).
 * The control goes in the slot and takes `aria-describedby` from it: the words are on the page also
 * while the tooltip is closed.
 *
 * Esc closes the tooltip and nothing else, so it is caught here ahead of the screen's own keys. A
 * touch opens nothing: Reka UI's trigger leaves a finger alone.
 */
import {
  TooltipContent,
  TooltipPortal,
  TooltipProvider,
  TooltipRoot,
  TooltipTrigger,
} from 'reka-ui'
import { onBeforeUnmount, ref, useId, watch } from 'vue'

defineProps<{ text: string }>()

/** How long a pointer rests on the control before the words show. */
const REST_MS = 500

const open = ref(false)
const words = useId()

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  event.preventDefault()
  event.stopPropagation()
  open.value = false
}
const listen = (on: boolean): void =>
  on
    ? window.addEventListener('keydown', onKeydown, { capture: true })
    : window.removeEventListener('keydown', onKeydown, { capture: true })
watch(open, listen, { flush: 'sync' })
onBeforeUnmount(() => listen(false))
</script>

<template>
  <TooltipProvider :delay-duration="REST_MS" :skip-delay-duration="0" ignore-non-keyboard-focus>
    <TooltipRoot v-model:open="open">
      <TooltipTrigger as-child><slot :described-by="words" /></TooltipTrigger>
      <span :id="words" hidden>{{ text }}</span>
      <TooltipPortal>
        <TooltipContent
          side="bottom"
          align="start"
          :side-offset="8"
          :collision-padding="8"
          class="caption bg-panel text-ink border-control-border z-20 w-max max-w-[min(280px,calc(100vw-16px))] rounded-md border px-3 py-2 text-left shadow-(--shadow-overlay)"
          data-part="tooltip"
        >
          {{ text }}
        </TooltipContent>
      </TooltipPortal>
    </TooltipRoot>
  </TooltipProvider>
</template>
