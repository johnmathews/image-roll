<script setup lang="ts">
/**
 * A label over one line of typed text (components/TextField/README.md): 32px tall, and 44px
 * with 16px text under 640px, so a phone does not zoom the page when the field takes focus.
 * A hint, when given, sits under the field and is its description for a screen reader.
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
    /** One short sentence under the field on what it takes: "At least 15 characters." */
    hint?: string
  }>(),
  { type: 'text', hint: undefined },
)

const field = useTemplateRef<HTMLInputElement>('field')

defineExpose({ focus: (): void => field.value?.focus() })
</script>

<template>
  <!-- The hint sits outside the label, so the field's name stays the label alone. -->
  <div class="grid min-w-0 gap-1">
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
        :aria-describedby="hint ? `${id}-hint` : undefined"
        autocapitalize="none"
        spellcheck="false"
      />
    </label>
    <p v-if="hint" :id="`${id}-hint`" class="caption text-ink-secondary">{{ hint }}</p>
  </div>
</template>
