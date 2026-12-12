<script setup lang="ts">
/**
 * A small solid tag over a photo (components/PhotoTag/README.md): the analysis's suggestion,
 * the shot's formats, or a video's length. Always solid, so its contrast never depends on the
 * photo under it. It takes no state colour: a suggestion is neutral until the reviewer decides.
 */
defineProps<{
  /** The Pick tag is the one tag on `ink`. */
  pick?: boolean
}>()
</script>

<template>
  <span
    data-part="tag"
    class="inline-flex h-4.5 items-center justify-center gap-1 rounded-sm px-1.5 whitespace-nowrap"
    :class="pick ? 'label-small bg-ink text-on-ink' : 'code-small bg-canvas text-ink'"
  >
    <slot />
  </span>
</template>
