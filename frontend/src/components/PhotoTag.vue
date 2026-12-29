<script setup lang="ts">
/**
 * A small solid tag over a photo (components/PhotoTag/README.md): the analysis's suggestion,
 * the shot's formats, or a video's length. Always solid, so its contrast never depends on the
 * photo under it. It takes no state colour: a suggestion is neutral until the reviewer decides.
 * On a suggested photo that is not viewed it is larger, in the corner of the border and its colour.
 */
defineProps<{
  /** The Suggested tag is the one tag on `ink`. */
  pick?: boolean
  /** The Suggested tag in the corner of its photo's `suggested` border. */
  corner?: boolean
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
    class="inline-flex items-center justify-center gap-1"
    :class="[
      corner
        ? 'label font-semibold! bg-suggested text-on-suggested rounded-tl-lg rounded-br-md h-6 px-2.5'
        : [
            'rounded-sm px-1.5',
            pick ? 'label-small bg-ink text-on-ink' : 'code-small bg-canvas text-ink',
            wrap ? 'min-h-4.5 py-px whitespace-normal' : 'h-4.5',
          ],
      { 'whitespace-nowrap': !wrap },
    ]"
  >
    <slot />
  </span>
</template>
