<script setup lang="ts">
/**
 * A label over one line of typed text (components/TextField/README.md): 32px tall, and 44px
 * with 16px text under 640px, so a phone does not zoom the page when the field takes focus.
 */
import { useTemplateRef } from 'vue'

const model = defineModel<string>({ required: true })

withDefaults(
  defineProps<{
    id: string
    label: string
    /** A password shows as dots. */
    type?: 'text' | 'password'
    name: string
    /** What the browser may fill in: `username`, `current-password`. */
    autocomplete: string
  }>(),
  { type: 'text' },
)

const field = useTemplateRef<HTMLInputElement>('field')

defineExpose({ focus: (): void => field.value?.focus() })
</script>

<template>
  <label class="grid min-w-0 gap-1" :for="id">
    <span class="caption text-ink-secondary">{{ label }}</span>
    <input
      :id="id"
      ref="field"
      v-model="model"
      class="body border-control-border bg-canvas text-ink h-8 w-full rounded-sm border px-2 max-sm:h-11 max-sm:text-[16px]!"
      :type="type"
      :name="name"
      :autocomplete="autocomplete"
      autocapitalize="none"
      spellcheck="false"
    />
  </label>
</template>
