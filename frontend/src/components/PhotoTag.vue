<script setup lang="ts">
/**
 * A small solid tag over a photo (components/PhotoTag/README.md): the analysis's suggestion,
 * the shot's formats, or a video's length. Always solid, so its contrast never depends on the
 * photo under it. It takes no state colour: a suggestion is neutral until the reviewer decides.
 */
defineProps<{
  /** The Pick tag is the one tag on `ink`. */
  pick?: boolean
  /**
   * A tag that may be wider than the room it has wraps its words onto more lines, at least
   * 18px tall, rather than letting them run past its canvas. The CompositionOverlay's tags.
   */
  wrap?: boolean
}>()
</script>

<template>
  <span
    data-part="tag"
    class="inline-flex items-center justify-center gap-1 rounded-sm px-1.5"
    :class="[
      pick ? 'label-small bg-ink text-on-ink' : 'code-small bg-canvas text-ink',
      wrap ? 'min-h-4.5 py-px whitespace-normal' : 'h-4.5 whitespace-nowrap',
    ]"
  >
    <slot />
  </span>
</template>
