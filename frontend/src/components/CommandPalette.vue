<script setup lang="ts">
/**
 * Every action and every roll, reached from the keyboard with ⌘K: Commands
 * (components/CommandPalette/README.md). A panel over the sheet with no scrim. A row shows its
 * keys from the keyboard map, a sequence as "G then R". Reka UI's dialog
 * holds focus inside it and closes it on Escape. Reka UI's listbox moves the highlight with the
 * arrows and runs the highlighted row on ⏎, while focus stays in the field.
 */
import {
  DialogContent,
  DialogPortal,
  DialogRoot,
  DialogTitle,
  ListboxContent,
  ListboxFilter,
  ListboxGroup,
  ListboxGroupLabel,
  ListboxItem,
  ListboxRoot,
} from 'reka-ui'
import { computed, nextTick, ref, useId, useTemplateRef, watch } from 'vue'

import { type CommandSection, ENTER_KEY, filterCommands } from '@/lib/commands'
import type { Command } from '@/lib/commands'
import * as copy from '@/lib/copy'

import KeyCap from './KeyCap.vue'
import ShortcutKeys from './ShortcutKeys.vue'

const props = defineProps<{ sections: CommandSection[] }>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{
  /** The palette closed. `ran` is true when a command closed it. */
  closed: [ran: boolean]
}>()

const query = ref('')
const fieldId = useId()
// ListboxRoot is generic, so its instance type is spelled out: the one method used here.
const listbox = useTemplateRef<{ highlightFirstItem: () => void }>('listbox')
const matches = computed(() => filterCommands(props.sections, query.value))
let ran = false

watch(open, (isOpen) => {
  if (!isOpen) return
  query.value = ''
  ran = false
  // The first row is highlighted as soon as the palette is open.
  void nextTick(() => listbox.value?.highlightFirstItem())
})

function run(command: Command): void {
  ran = true
  open.value = false
  command.run()
}

/** Focus goes back where the screen wants it: the shot that had it. */
function onCloseAutoFocus(event: Event): void {
  event.preventDefault()
  emit('closed', ran)
}
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogContent
        class="bg-panel border-control-border fixed top-[12dvh] left-1/2 z-10 flex max-h-[76dvh] w-[min(calc(100%-24px),520px)] -translate-x-1/2 flex-col overflow-hidden rounded-lg border shadow-(--shadow-overlay)"
        :aria-describedby="undefined"
        data-part="palette"
        @close-auto-focus="onCloseAutoFocus"
      >
        <DialogTitle class="sr-only">{{ copy.palette.label }}</DialogTitle>
        <ListboxRoot ref="listbox" class="flex min-h-0 flex-col" highlight-on-hover>
          <div class="border-line grid flex-none gap-1 border-b p-3">
            <label class="caption text-ink-secondary" :for="fieldId">{{
              copy.palette.label
            }}</label>
            <ListboxFilter
              :id="fieldId"
              v-model="query"
              auto-focus
              class="body border-control-border bg-canvas text-ink h-8 rounded-sm border px-2 pointer-coarse:text-[16px]!"
              :placeholder="copy.palette.placeholder"
              autocomplete="off"
              spellcheck="false"
            />
          </div>
          <ListboxContent
            v-if="matches.length > 0"
            class="grid min-h-0 gap-0.5 overflow-y-auto p-2"
            :aria-label="copy.palette.list"
          >
            <ListboxGroup v-for="section in matches" :key="section.title" class="grid gap-0.5">
              <ListboxGroupLabel class="caption text-ink-secondary px-2 pt-1.5 pb-0.5">
                {{ section.title }}
              </ListboxGroupLabel>
              <ListboxItem
                v-for="command in section.commands"
                :key="command.id"
                :value="command.id"
                as-child
                :class="{ 'opacity-40': command.soon }"
                class="flex min-h-7 cursor-default items-center justify-between gap-3 rounded-sm px-2 outline-none data-highlighted:bg-tile data-highlighted:shadow-[inset_2px_0_0_var(--accent)]"
                @select.prevent="run(command)"
              >
                <!-- A command that is coming is aria-disabled, never disabled: it still runs. -->
                <div :aria-disabled="command.soon ? 'true' : undefined">
                  <span class="min-w-0 truncate" :class="{ code: command.roll }">{{
                    command.label
                  }}</span>
                  <span class="inline-flex flex-none items-center gap-0.5">
                    <ShortcutKeys v-if="command.keys" :ways="[command.keys]" />
                    <span
                      v-if="command.meta"
                      class="caption text-ink-secondary hidden whitespace-nowrap sm:inline"
                    >
                      {{ command.meta }}
                    </span>
                  </span>
                </div>
              </ListboxItem>
            </ListboxGroup>
          </ListboxContent>
          <p v-else class="px-3 py-4" role="status">{{ copy.palette.none(query.trim()) }}</p>
          <footer
            v-if="matches.length > 0"
            class="border-line flex flex-none flex-wrap gap-x-4 gap-y-1.5 border-t px-3 py-2"
          >
            <span class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5!">
              <KeyCap k="↑" name="Up" /><KeyCap k="↓" name="Down" class="-ml-0.5" />{{
                copy.keys.move
              }}
            </span>
            <span class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5!">
              <KeyCap :k="ENTER_KEY.k" :name="ENTER_KEY.name" />{{ copy.keys.run }}
            </span>
            <span class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5!">
              <KeyCap k="Esc" />{{ copy.keys.close }}
            </span>
          </footer>
        </ListboxRoot>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
