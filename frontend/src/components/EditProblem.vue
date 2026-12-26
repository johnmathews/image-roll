<script setup lang="ts">
/** Why a photo is shown without its saved edit, in the server's words (docs/api.md §4.5.1). */
import type { EditedPictureProblem } from '@/api/types'

defineProps<{ problem: EditedPictureProblem }>()
</script>

<template>
  <div class="caption grid gap-0.5" data-part="edit-problem">
    <p>{{ problem.message }}</p>
    <p v-if="problem.hint" class="text-ink-secondary">{{ problem.hint }}</p>
  </div>
</template>
