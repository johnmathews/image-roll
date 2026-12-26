<script setup lang="ts">
/**
 * One whole number in a small field, its name before it (components/NumberField/README.md). What
 * is typed counts at once. When the reader is done, the field shows the number that was taken,
 * which is another one where the typed number has no room. It does so at once when the number
 * changes by anything else, such as Z.
 */
import { nextTick, ref, watch } from 'vue'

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
/** True until the number that was just typed has come back as the value. */
let own = false
watch([() => props.value, () => props.name], () => {
  if (!own) done()
})

async function input(event: Event): Promise<void> {
  typed.value = (event.target as HTMLInputElement).value
  const number = Number(typed.value)
  if (typed.value === '' || !Number.isFinite(number)) return
  own = true
  emit('change', Math.min(props.max, Math.max(props.min, Math.round(number))))
  await nextTick()
  own = false
}
function done(): void {
  typed.value = null
}
</script>

<template>
  <label class="text-ink-secondary inline-flex items-center gap-1 whitespace-nowrap">
    {{ label }}
    <input
      class="code border-control-border font-normal! text-ink h-7 w-10 [appearance:textfield] rounded-sm border bg-transparent px-1 text-right disabled:opacity-40 max-sm:h-11 max-sm:w-13 max-sm:text-[16px]! [&::-webkit-inner-spin-button]:hidden"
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
