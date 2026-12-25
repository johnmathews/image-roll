<script setup lang="ts">
/**
 * One whole number in a small field, its name before it (components/NumberField/README.md). What
 * is typed counts at once. When the reader is done, the field shows the number that was taken,
 * which is another one where the typed number has no room.
 */
import { ref } from 'vue'

const props = defineProps<{
  label: string
  /** The whole name, for who does not see what the field stands beside: "Point 1 of 3, in". */
  name: string
  value: number
  min: number
  max: number
  disabled?: boolean
}>()
const emit = defineEmits<{ change: [value: number] }>()

/** What stands in the field while it is typed in, or null. */
const typed = ref<string | null>(null)

function input(event: Event): void {
  typed.value = (event.target as HTMLInputElement).value
  const number = Number(typed.value)
  if (typed.value === '' || !Number.isFinite(number)) return
  emit('change', Math.min(props.max, Math.max(props.min, Math.round(number))))
}
function done(): void {
  typed.value = null
}
</script>

<template>
  <label class="text-ink-secondary inline-flex items-center gap-1 whitespace-nowrap">
    {{ label }}
    <input
      class="code border-control-border text-ink h-7 w-10 [appearance:textfield] rounded-sm border bg-transparent px-1 text-right disabled:opacity-40 max-sm:h-11 max-sm:w-13 max-sm:text-[16px] [&::-webkit-inner-spin-button]:hidden"
      type="number"
      inputmode="numeric"
      step="1"
      :min="min"
      :max="max"
      :value="typed ?? value"
      :disabled="disabled"
      :aria-label="name"
      data-keys="screen"
      @input="input"
      @change="done"
      @blur="done"
    />
  </label>
</template>
