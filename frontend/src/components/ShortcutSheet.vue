<script setup lang="ts">
/**
 * Every key of the app in one list, in columns, with a filter: what `?` opens
 * (components/ShortcutSheet/README.md, mockup 261213-shortcut-sheet, A). The CommandPalette's
 * panel, wider, with no scrim. Reka UI's dialog holds focus inside it and closes it on Escape.
 *
 * A list, not a menu: rows are list items and ⏎ runs nothing. The words typed are marked by
 * splitting the text into pieces, never as HTML. The count found is announced politely.
 */
import { DialogClose, DialogContent, DialogPortal, DialogRoot, DialogTitle } from 'reka-ui'
import { computed, ref, useId, useTemplateRef, watch } from 'vue'

import * as copy from '@/lib/copy'
import { type Keycap, type ShortcutGroup, filterShortcuts, marks } from '@/lib/keymap'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import ShortcutKeys from './ShortcutKeys.vue'

const props = defineProps<{
  groups: readonly ShortcutGroup[]
  /** The palette's keycap on this machine, for the foot and the nothing-found line. */
  paletteKey: Keycap
}>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{
  /** The sheet closed: the app gives focus back to what had it. */
  closed: []
}>()

const query = ref('')
const id = useId()
const field = useTemplateRef<HTMLInputElement>('field')

const found = computed(() => filterShortcuts(props.groups, query.value))
const typed = computed(() => query.value.trim())
const count = computed(() => found.value.reduce((n, group) => n + group.rows.length, 0))
/** What the live region says: nothing until something is typed. */
const said = computed(() => {
  if (!typed.value) return ''
  return count.value === 0 ? copy.shortcuts.none(typed.value) : copy.shortcuts.found(count.value)
})

watch(open, (isOpen) => {
  if (isOpen) query.value = ''
})

/** The filter has focus on open, not the Close button that comes first. */
function onOpenAutoFocus(event: Event): void {
  event.preventDefault()
  field.value?.focus()
}

/** A held `?` opened the sheet: its repeats type nothing into the filter. */
function dropHeldQuestion(event: KeyboardEvent): void {
  if (event.repeat && event.key === '?') event.preventDefault()
}

function onCloseAutoFocus(event: Event): void {
  event.preventDefault()
  emit('closed')
}
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogContent
        id="shortcut-sheet"
        class="bg-panel text-ink border-control-border fixed inset-x-6 top-14 z-10 mx-auto flex max-h-[calc(100dvh-80px)] max-w-[1240px] flex-col overflow-hidden rounded-lg border shadow-(--shadow-overlay) max-lg:inset-x-4 max-lg:top-12 max-lg:max-h-[calc(100dvh-64px)] max-sm:inset-2 max-sm:max-h-none"
        :aria-describedby="undefined"
        data-part="shortcut-sheet"
        @open-auto-focus="onOpenAutoFocus"
        @close-auto-focus="onCloseAutoFocus"
      >
        <div class="flex min-h-9 flex-none items-center justify-between gap-3 pt-2 pr-2 pl-4">
          <DialogTitle class="label">{{ copy.shortcuts.title }}</DialogTitle>
          <DialogClose as-child>
            <AppButton id="shortcut-sheet-close" kind="quiet" size="small">
              {{ copy.shortcuts.close }}<KeyCap k="Esc" />
            </AppButton>
          </DialogClose>
        </div>
        <div class="border-line grid flex-none gap-1 border-b px-4 pt-2 pb-3">
          <label class="caption text-ink-secondary" for="shortcut-filter">{{
            copy.shortcuts.find
          }}</label>
          <input
            id="shortcut-filter"
            ref="field"
            v-model="query"
            data-part="shortcut-filter"
            class="body border-control-border bg-canvas text-ink h-8 w-full rounded-sm border px-2 max-sm:h-11 max-sm:text-[16px]!"
            type="text"
            :placeholder="copy.shortcuts.placeholder"
            autocomplete="off"
            autocapitalize="none"
            spellcheck="false"
            @keydown="dropHeldQuestion"
          />
        </div>
        <p id="shortcut-sheet-count" class="sr-only" role="status" aria-live="polite">
          {{ said }}
        </p>
        <!-- The box scrolls; the columns inside it have no height of their own, so a short window
             scrolls the list down rather than adding columns to the right. It takes Tab, so the
             arrows scroll it from the keyboard. -->
        <div
          v-if="found.length > 0"
          class="min-h-0 flex-1 overflow-y-auto"
          tabindex="0"
          role="region"
          :aria-label="copy.shortcuts.title"
          data-part="shortcut-scroll"
        >
          <div
            class="columns-[12.5rem] gap-x-8 px-4 pt-3 pb-2 max-lg:gap-x-6 max-sm:columns-1 max-sm:p-2"
            data-part="shortcut-groups"
          >
            <section
              v-for="group in found"
              :key="group.id"
              class="break-inside-avoid pb-4"
              :aria-labelledby="`${id}-${group.id}`"
            >
              <h3 :id="`${id}-${group.id}`" class="caption text-ink-secondary pt-1.5 pr-2 pb-0.5">
                {{ group.title }}
              </h3>
              <ul class="grid gap-0.5">
                <li
                  v-for="row in group.rows"
                  :key="row.id"
                  class="grid min-h-7 grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-2 py-0.5"
                  :class="{ 'opacity-40': row.soon }"
                  :aria-disabled="row.soon ? 'true' : undefined"
                  data-part="shortcut-row"
                >
                  <span class="grid min-w-0">
                    <span class="body" data-part="name"
                      ><template v-for="(piece, n) in marks(row.label, query)" :key="n"
                        ><mark
                          v-if="piece.hit"
                          class="bg-transparent font-semibold text-inherit underline decoration-1 underline-offset-2"
                          >{{ piece.text }}</mark
                        ><template v-else>{{ piece.text }}</template></template
                      ></span
                    >
                    <span v-if="row.note" class="caption text-ink-secondary" data-part="note"
                      ><template v-for="(piece, n) in marks(row.note, query)" :key="n"
                        ><mark
                          v-if="piece.hit"
                          class="bg-transparent font-semibold text-inherit underline decoration-1 underline-offset-2"
                          >{{ piece.text }}</mark
                        ><template v-else>{{ piece.text }}</template></template
                      ></span
                    >
                  </span>
                  <ShortcutKeys
                    :ways="row.ways"
                    :range="row.range"
                    :query="query"
                    data-part="keys"
                  />
                </li>
              </ul>
            </section>
          </div>
        </div>
        <div v-else class="grid gap-1 px-4 pt-4 pb-5" data-part="none">
          <p class="body">{{ copy.shortcuts.none(typed) }}</p>
          <p class="caption text-ink-secondary">
            {{ copy.shortcuts.noneWhere }}
            <KeyCap :k="paletteKey.k" :name="paletteKey.name" />
          </p>
        </div>
        <footer
          class="border-line flex flex-none flex-wrap gap-x-4 gap-y-1.5 border-t px-4 py-2 max-sm:hidden"
        >
          <span class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5!">
            <KeyCap :k="paletteKey.k" :name="paletteKey.name" />{{ copy.app.commands }}
          </span>
        </footer>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
