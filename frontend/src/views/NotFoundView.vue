<script setup lang="ts">
/** An address the app does not have. */
import { useRoute } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import InlineError from '@/components/InlineError.vue'
import * as copy from '@/lib/copy'

const route = useRoute()
</script>

<template>
  <div class="min-h-0 flex-1 overflow-y-auto p-3">
    <h1 class="sr-only">{{ copy.app.name }}</h1>
    <InlineError :copy="copy.errors.unknownPage(route.path)">
      <AppButton :to="{ name: 'rolls' }">{{ copy.actions.showRolls }}</AppButton>
    </InlineError>
  </div>
</template>
