<script setup lang="ts">
/**
 * What an empty screen says: what will appear here, and how to make it appear
 * (components/EmptyState/README.md). No button and no illustration.
 */
</script>

<template>
  <div class="bg-panel border-line grid content-start gap-2 rounded-lg border px-4 pt-3 pb-4">
    <p class="max-w-[60ch]"><slot /></p>
  </div>
</template>
