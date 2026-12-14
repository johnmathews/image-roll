<script setup lang="ts">
/**
 * Shots and image-roll's own docs, found from the keyboard with `/` (components/SearchPanel/
 * README.md, mockup 261213-search, A). The CommandPalette's panel, field, rows and foot, with
 * two-line rows for a shot and a passage, an Ask row that asks the documentation server for a
 * written answer, and that answer in place of the list. Reka UI's dialog holds focus inside it.
 *
 * The field is a combobox that keeps focus while ↑ and ↓ move the highlight. Shots and
 * passages are asked for once the typing pauses, passages after a longer pause and never while
 * an answer is asked for or shown, and only the newest answer is shown (`latest` in
 * lib/search.ts). Ask is sent on ⏎ or a press only. Every word from the server is
 * text: the answer through SearchAnswer, the rest through Vue's text nodes (docs/frontend.md §14).
 */
import { DialogClose, DialogContent, DialogPortal, DialogRoot, DialogTitle } from 'reka-ui'
import { computed, nextTick, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'

import { api } from '@/api/client'
import type { AskAnswer, AskStep, DocsSearch, FoundShot, ShotSearch } from '@/api/types'
import * as copy from '@/lib/copy'
import { clock } from '@/lib/format'
import { CAPS } from '@/lib/keymap'
import { safeLink } from '@/lib/markdown'
import {
  type Choice,
  DOCS_PAUSE_MS,
  keepStep,
  type Row,
  fieldLabel,
  latest,
  panelBody,
  parseQuery,
  selectable,
  sent,
  stepRows,
  stepText,
  wanted,
} from '@/lib/search'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import SearchAnswer from './SearchAnswer.vue'
import StateGlyph from './StateGlyph.vue'

const props = defineProps<{
  /** The roll on screen: its shots are searched first. Null searches every roll. */
  roll: string | null
  /** The documentation server's fact from `/api/settings`, or null until it is known. */
  docs: { set: boolean; linkBase: string | null } | null
}>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{
  /** ⏎ on a shot: the app opens it in the shot view, on its roll. */
  openShot: [shot: { roll: string; id: number }]
  /** The panel closed. `openedShot` is true when a shot was opened from it. */
  closed: [openedShot: boolean]
}>()

const field = useTemplateRef<HTMLInputElement>('field')
const text = ref('')
const scope = ref<'roll' | 'all'>('roll')
const showAll = ref(false)
/** A search's last answer, or `failed`, with what it was asked: shown only for those words. */
interface Got<A, T> {
  args: A
  value: T | 'failed'
}
interface ShotArgs {
  query: string
  roll: string | null
}
const shotsGot = ref<Got<ShotArgs, ShotSearch> | null>(null)
const docsGot = ref<Got<string, DocsSearch> | null>(null)
const sel = ref(0)
let openedShot = false

interface Answer {
  question: string
  status: 'writing' | 'done' | 'failed'
  reply: AskAnswer | null
  /** The steps the documentation server reported while it worked, in order. */
  steps: AskStep[]
}
const answer = ref<Answer | null>(null)
let asking: AbortController | null = null

const parsed = computed(() => parseQuery(text.value))
const query = computed(() => sent(parsed.value.query))
const linkBase = computed(() => props.docs?.linkBase ?? null)
const where = computed<'roll' | 'all'>(() => (props.roll === null ? 'all' : scope.value))
const shotArgs = computed<ShotArgs>(() => ({
  query: query.value,
  roll: where.value === 'all' ? null : props.roll,
}))

/** Docs are offered when the server has the settings and no docs search said none is set. */
const docsSet = computed(() => {
  const said = docsGot.value?.value
  return props.docs?.set === true && !(said && said !== 'failed' && said.state === 'not_set')
})
const want = computed(() => wanted(parsed.value, docsSet.value))

/*
 * The answers for the words and the scope on screen, or null while they are on their way. An
 * answer for older words, or for this roll after "Search all rolls", is never shown, so ⏎ never
 * acts on it (review M2).
 */
const shotsNow = computed(() => {
  const got = shotsGot.value
  const now = shotArgs.value
  return got && got.args.query === now.query && got.args.roll === now.roll ? got.value : null
})
const docsNow = computed(() => {
  const got = docsGot.value
  return got && got.args === query.value ? got.value : null
})
const pending = computed(
  () =>
    (want.value.shots && shotsNow.value === null) || (want.value.docs && docsNow.value === null),
)

const body = computed(() =>
  panelBody({
    parsed: parsed.value,
    docsSet: docsSet.value,
    linkBase: linkBase.value,
    shots: shotsNow.value,
    docs: docsNow.value,
    pending: pending.value,
    scope: where.value,
    showAll: showAll.value,
  }),
)
const rows = computed<Row[]>(() => (body.value.kind === 'rows' ? body.value.rows : []))
const choices = computed<Choice[]>(() => selectable(rows.value))
/** Each row with its place among the rows ⏎ acts on, or -1. */
const entries = computed(() => {
  let at = 0
  return rows.value.map((row) => ({
    row,
    choice: row.kind === 'heading' || row.kind === 'down' ? -1 : at++,
  }))
})

/** The step list while Ask works: the last row is the step now (mockup 261214-ask-answer, 2B). */
const stepLines = computed(() => {
  const rows = stepRows(answer.value?.steps ?? [])
  return rows.map((row, at) => {
    const now = at === rows.length - 1
    return { kind: row.kind, now, ...stepText(row, now) }
  })
})

const sources = computed(() =>
  (answer.value?.status === 'done' ? (answer.value.reply?.sources ?? []) : []).map((source) => ({
    ...source,
    link: safeLink(source.link, linkBase.value),
  })),
)

/** How many rows ↑ and ↓ move through now: the list's, or the answer's sources. */
const count = computed(() => (answer.value ? sources.value.length : choices.value.length))
const highlighted = computed(() => Math.min(sel.value, Math.max(0, count.value - 1)))

const optionId = (at: number): string => `search-option-${at}`
const sourceId = (at: number): string => `search-source-${at}`
const activeId = computed(() => {
  if (count.value === 0) return undefined
  return answer.value ? sourceId(highlighted.value) : optionId(highlighted.value)
})

const placeholder = computed(() =>
  docsSet.value ? copy.search.placeholder : copy.search.placeholderNoDocs,
)

/** The foot: the highlighted row's verb, or the answer's keys. */
const foot = computed(() => {
  const { keys } = copy
  const move = { caps: [CAPS.up, CAPS.down], does: keys.move }
  if (answer.value) {
    const back = { caps: [CAPS.esc], does: copy.search.back }
    if (answer.value.status === 'writing') return [{ caps: [CAPS.esc], does: copy.search.stop }]
    if (answer.value.status === 'failed') {
      return [{ caps: [CAPS.enter], does: copy.search.verbs.ask }, back]
    }
    return sources.value.length > 0
      ? [move, { caps: [CAPS.enter], does: copy.search.verbs.doc }, back]
      : [back]
  }
  const row = choices.value[highlighted.value]
  return [
    move,
    ...(row ? [{ caps: [CAPS.enter], does: copy.search.verbs[row.kind] }] : []),
    { caps: [CAPS.esc], does: copy.search.close },
  ]
})

// ---- Asking the server ----

const shotSearch = latest(
  (args: ShotArgs, signal) => api.searchShots(args.query, args.roll, signal),
  (outcome) => {
    shotsGot.value = { args: outcome.args, value: outcome.ok ? outcome.value : 'failed' }
  },
)
/**
 * This panel's own id, sent with each docs search: the server supersedes a waiting search
 * only by a newer one from the same panel, never by another tab's (api.md §4.15 item 7).
 * `getRandomValues` works on a page served over plain http, where `randomUUID` does not.
 */
const tab = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
  byte.toString(16).padStart(2, '0'),
).join('')

const docsSearch = latest(
  (words: string, signal) => api.searchDocs(words, signal, tab),
  (outcome) => {
    // A search the server never sent shows nothing: no line and no "No doc matches". Only
    // this panel's newest request gets here, so for the words still on screen it is asked
    // again after the pause, or Docs would wait for good for an answer that never comes.
    if (outcome.ok && outcome.value.state === 'superseded') {
      if (outcome.args === query.value && !answer.value) docsSearch.ask(outcome.args)
      return
    }
    docsGot.value = { args: outcome.args, value: outcome.ok ? outcome.value : 'failed' }
  },
  DOCS_PAUSE_MS,
)

function stopAsking(): void {
  asking?.abort()
  asking = null
}

function cancelAll(): void {
  shotSearch.cancel()
  docsSearch.cancel()
  stopAsking()
}

/**
 * Sends the question, the one call that costs the documentation server tokens. A docs search
 * would wait in the same queue there as Ask's own searches, so the one waiting for its pause
 * is forgotten and the one on its way aborted.
 */
function ask(question: string): void {
  stopAsking()
  docsSearch.cancel()
  const mine = new AbortController()
  asking = mine
  answer.value = { question, status: 'writing', reply: null, steps: [] }
  sel.value = 0
  const stepped = (step: AskStep): void => {
    if (asking === mine && answer.value) answer.value.steps = keepStep(answer.value.steps, step)
  }
  api.ask(question, mine.signal, stepped).then(
    (reply) => {
      if (asking !== mine) return
      asking = null
      answer.value = { question, status: 'done', reply, steps: [] }
    },
    () => {
      if (asking !== mine) return
      asking = null
      answer.value = { question, status: 'failed', reply: null, steps: [] }
    },
  )
}

/**
 * Esc and Stop: the answer stops, or goes, and the results come back, with the passages for
 * the words on screen asked for at once when Ask's own stopped them.
 */
function back(): void {
  stopAsking()
  answer.value = null
  sel.value = 0
  if (want.value.docs && docsNow.value === null) docsSearch.ask(query.value, true)
  field.value?.focus()
}

// Typing starts afresh: the first row, the first 6 shots, and no answer.
watch(text, () => {
  sel.value = 0
  showAll.value = false
  if (answer.value) {
    stopAsking()
    answer.value = null
  }
})

// What is asked for follows the words, the prefix, the scope and the server's fact.
watch(
  () => [query.value, parsed.value.only, where.value, docsSet.value, open.value] as const,
  (now, before) => {
    if (!now[4]) return
    const [words, , scoped] = now
    // "Search all rolls" asks at once: it is a press, not typing.
    const widened = before !== undefined && before[0] === words && before[2] !== scoped
    if (want.value.shots) shotSearch.ask(shotArgs.value, widened)
    else shotSearch.cancel()
    // No docs search while an answer is asked for or shown (ask).
    if (want.value.docs) {
      if (!widened && !answer.value) docsSearch.ask(words)
    } else docsSearch.cancel()
  },
)

watch(open, (isOpen) => {
  if (isOpen) {
    text.value = ''
    scope.value = 'roll'
    showAll.value = false
    shotsGot.value = null
    docsGot.value = null
    answer.value = null
    sel.value = 0
    openedShot = false
  } else cancelAll()
})

onBeforeUnmount(cancelAll)

// ---- Acting on a row ----

function openLink(link: string | null): void {
  if (link) window.open(link, '_blank', 'noopener,noreferrer')
}

function act(): void {
  const now = answer.value
  if (now) {
    if (now.status === 'failed') ask(now.question)
    else if (now.status === 'done') openLink(sources.value[highlighted.value]?.link ?? null)
    return
  }
  const row = choices.value[highlighted.value]
  if (!row) return
  switch (row.kind) {
    case 'shot':
      openedShot = true
      emit('openShot', { roll: row.shot.roll, id: row.shot.id })
      open.value = false
      return
    case 'doc':
      return openLink(row.passage.link)
    case 'ask':
      return ask(row.question)
    case 'more':
      showAll.value = true
      return
    case 'scope':
      scope.value = 'all'
      sel.value = 0
      return
  }
}

function choose(at: number): void {
  sel.value = at
  act()
}

function scrollToHighlight(): void {
  void nextTick(() => {
    const id = activeId.value
    if (id) document.getElementById(id)?.scrollIntoView?.({ block: 'nearest' })
  })
}

function onKeydown(event: KeyboardEvent): void {
  // A held `/` opened the panel: its repeats type nothing into the field.
  if (event.repeat && event.key === '/') {
    event.preventDefault()
    return
  }
  if (event.isComposing) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const n = count.value
    if (n === 0) return
    sel.value = (highlighted.value + (event.key === 'ArrowDown' ? 1 : n - 1)) % n
    scrollToHighlight()
  } else if (event.key === 'Enter') {
    event.preventDefault()
    if (!event.repeat) act()
  }
}

/** Esc goes back to the results from the answer, and closes the panel from the results. */
function onEscape(event: KeyboardEvent): void {
  if (answer.value) {
    event.preventDefault()
    back()
  }
}

function onOpenAutoFocus(event: Event): void {
  event.preventDefault()
  field.value?.focus()
}

function onCloseAutoFocus(event: Event): void {
  event.preventDefault()
  emit('closed', openedShot)
}

// ---- What a shot row says ----

interface Piece {
  text: string
  /** The reason searched for, set in `ink`. */
  why?: boolean
  /** A roll's name, in `code`. */
  code?: boolean
}

function shotWhere(shot: FoundShot, matched: string | null, allRolls: boolean): Piece[] {
  const pieces: Piece[] = []
  if (allRolls) pieces.push({ text: shot.roll, code: true })
  if (shot.group) pieces.push({ text: copy.group.name(shot.group.position) })
  const time = clock(shot.capture_time)
  if (time) pieces.push({ text: time })
  for (const reason of shot.reasons) pieces.push({ text: reason, why: reason === matched })
  if (shot.suggestion === 'pick' && shot.state !== 'kept') pieces.push({ text: copy.search.pick })
  return pieces
}

function stateOf(shot: FoundShot): { word: string; glyph: 'kept' | 'undecided' | null } {
  if (shot.state === 'kept') return { word: copy.STATE_WORDS.keep, glyph: 'kept' }
  if (shot.state === 'rejected') return { word: copy.tile.rejected, glyph: null }
  if (shot.shape === 'video') return { word: copy.tile.video, glyph: null }
  return { word: copy.STATE_WORDS.undecided, glyph: 'undecided' }
}

/** The photo, from the API's own preview address only. */
const thumbOf = (shot: FoundShot): string | null =>
  shot.thumb_url?.startsWith('/api/shots/') ? shot.thumb_url : null

function noPhoto(shot: FoundShot): string {
  if (shot.outcome === 'set_aside') return copy.tile.setAside
  if (shot.outcome === 'deleted') return copy.tile.deleted
  return copy.tile.noPreview
}

/*
 * The panel, as the palette's (CommandPalette.vue): 520px, 12% from the top. On a phone it sits
 * 8px under the 45px top bar and takes the width less 8px a side (the mockup's phone layer).
 */
const ROW =
  'flex cursor-default items-center gap-3 rounded-sm px-2 data-[highlighted=true]:bg-tile data-[highlighted=true]:shadow-[inset_2px_0_0_var(--accent)]'
/** The mockup's rows: a shot 56px, a passage its two lines and a head, the rest 28px. */
const ROW_SIZE: Record<Choice['kind'], string> = {
  shot: 'min-h-14 py-1.5',
  doc: 'items-start py-1.5',
  ask: 'min-h-7 justify-between max-sm:min-h-9',
  more: 'min-h-7 justify-between max-sm:min-h-9',
  scope: 'min-h-7 justify-between max-sm:min-h-9',
}
const META = 'caption text-ink-secondary whitespace-nowrap max-sm:hidden'
const DOWN = 'body text-error-ink flex items-start gap-1.5 px-2 pt-1 pb-1.5'
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogContent
        id="search-panel"
        class="bg-panel text-ink border-control-border fixed top-[12dvh] left-1/2 z-10 flex max-h-[calc(88dvh-52px)] w-[min(calc(100%-24px),520px)] -translate-x-1/2 flex-col overflow-hidden rounded-lg border shadow-(--shadow-overlay) max-sm:top-[53px] max-sm:max-h-[calc(100dvh-120px)] max-sm:w-[calc(100%-16px)]"
        :aria-describedby="undefined"
        data-part="search"
        @open-auto-focus="onOpenAutoFocus"
        @close-auto-focus="onCloseAutoFocus"
        @escape-key-down="onEscape"
      >
        <DialogTitle class="sr-only">{{ copy.search.title }}</DialogTitle>
        <div class="border-line grid flex-none gap-1 border-b p-3">
          <label class="caption text-ink-secondary" for="search-field">{{
            fieldLabel(parsed.only)
          }}</label>
          <div class="flex items-center gap-2">
            <input
              id="search-field"
              ref="field"
              v-model="text"
              class="body border-control-border bg-canvas text-ink placeholder:text-ink-secondary h-8 min-w-0 flex-1 rounded-sm border px-2 max-sm:h-9 max-sm:text-[16px]! pointer-coarse:text-[16px]!"
              type="text"
              role="combobox"
              aria-autocomplete="list"
              aria-expanded="true"
              :aria-controls="answer ? 'search-answer' : 'search-list'"
              :aria-activedescendant="activeId"
              :placeholder="placeholder"
              :maxlength="500"
              autocomplete="off"
              spellcheck="false"
              @keydown="onKeydown"
            />
            <DialogClose as-child>
              <AppButton id="search-close" kind="quiet" class="sm:hidden">{{
                copy.search.close
              }}</AppButton>
            </DialogClose>
          </div>
        </div>

        <!-- The answer, in place of the list. -->
        <div
          v-if="answer"
          id="search-answer"
          class="flex min-h-0 flex-col gap-3 overflow-y-auto px-4 py-3"
          aria-live="polite"
        >
          <div class="grid flex-none gap-0.5">
            <p class="caption text-ink-secondary">{{ copy.search.answerFrom }}</p>
            <p class="label">{{ answer.question }}</p>
          </div>
          <SearchAnswer v-if="answer.reply" class="flex-none" :markdown="answer.reply.answer" />
          <!-- While Ask works: its steps, the done ones in ink-secondary, the one now in ink. -->
          <div
            v-if="answer.status === 'writing'"
            class="flex flex-none items-start justify-between gap-3"
          >
            <div class="min-w-0" role="status">
              <ul id="search-steps" class="caption grid min-w-0 gap-1 pt-1">
                <li
                  v-for="(line, at) in stepLines"
                  :key="at"
                  class="before:bg-current relative min-w-0 truncate pl-3 before:absolute before:top-2 before:left-0.5 before:size-1 before:rounded-full before:content-['']"
                  :class="line.now ? 'text-ink' : 'text-ink-secondary'"
                  :data-now="line.now ? '' : undefined"
                  :data-step="line.kind"
                >
                  {{ line.lead
                  }}<template v-if="line.words !== undefined">{{ ' ' }}“{{ line.words }}”</template
                  ><template v-if="line.path !== undefined"
                    >{{ ' ' }}<span class="code">{{ line.path }}</span></template
                  >{{ line.end }}
                </li>
              </ul>
            </div>
            <AppButton id="search-stop" class="flex-none" size="small" @click="back()">{{
              copy.search.stop
            }}</AppButton>
          </div>
          <div
            v-else-if="answer.status === 'failed'"
            class="flex flex-none items-start justify-between gap-3"
          >
            <p :class="DOWN" class="px-0!" role="alert" data-part="no-answer">
              <StateGlyph name="error" class="mt-0.5" />
              <span>{{ copy.search.noAnswer }} {{ copy.search.askAgain }}</span>
            </p>
            <AppButton id="search-retry" size="small" @click="ask(answer.question)">{{
              copy.search.retry
            }}</AppButton>
          </div>
          <ul
            v-if="sources.length > 0"
            id="search-sources"
            class="-mx-2 grid flex-none gap-0.5"
            role="listbox"
            :aria-label="copy.search.sources"
          >
            <li class="caption text-ink-secondary px-2 pt-1.5 pb-0.5" role="presentation">
              {{ copy.search.sources }}
            </li>
            <li
              v-for="(source, at) in sources"
              :id="sourceId(at)"
              :key="at"
              :class="ROW"
              class="min-h-8 max-sm:min-h-9"
              role="option"
              :aria-selected="at === highlighted"
              :data-highlighted="at === highlighted"
              tabindex="-1"
              @mousedown.prevent
              @mousemove="sel = at"
              @click="choose(at)"
              @keydown.enter.prevent="choose(at)"
            >
              <span class="text-ink-secondary code-small min-w-3.5">{{ at + 1 }}</span>
              <!-- A link that leaves the app: the path underlined, the ↗ after it (1A). -->
              <span class="flex min-w-0 items-center gap-1">
                <span
                  class="code min-w-0 truncate underline decoration-1 underline-offset-3"
                  data-part="source-path"
                  >{{ source.path }}</span
                >
                <StateGlyph name="out" class="text-ink-secondary" />
              </span>
            </li>
          </ul>
        </div>

        <!-- Nothing typed: what search finds, and the prefixes. -->
        <div
          v-else-if="body.kind === 'help'"
          id="search-list"
          class="caption grid min-h-0 gap-1 overflow-y-auto p-2"
          data-part="search-help"
        >
          <div class="grid gap-1 px-2 pt-1.5 pb-2">
            <p class="text-ink-secondary">{{ copy.search.help.by }}</p>
            <ul class="text-ink-secondary grid list-disc gap-0.5 pl-4">
              <li>
                {{ copy.search.help.fileName
                }}<span class="code text-ink">{{ copy.search.help.fileExample }}</span>
              </li>
              <li>
                {{ copy.search.help.date
                }}<span class="code text-ink">{{ copy.search.help.dateExample }}</span>
              </li>
              <li>
                {{ copy.search.help.camera
                }}<span class="code text-ink">{{ copy.search.help.cameraExample }}</span>
              </li>
              <li>
                {{ copy.search.help.reason
                }}<span class="text-ink">{{ copy.search.help.reasonExample }}</span>
              </li>
              <li v-if="body.docs">
                {{ copy.search.help.question
                }}<span class="text-ink">{{ copy.search.help.questionExample }}</span>
              </li>
            </ul>
          </div>
          <div v-if="body.docs" class="grid gap-1 px-2 pb-2">
            <p class="text-ink-secondary">{{ copy.search.help.kinds }}</p>
            <ul class="text-ink-secondary grid list-disc gap-0.5 pl-4">
              <li>
                <span class="code text-ink">docs:</span>{{ ' '
                }}<span class="text-ink">{{ copy.search.help.docsOnly }}</span>
              </li>
              <li>
                <span class="code text-ink">file:</span>{{ copy.search.help.or
                }}<span class="code text-ink">image:</span>{{ ' '
                }}<span class="text-ink">{{ copy.search.help.shotsOnly }}</span>
              </li>
              <li>
                {{ copy.search.help.noPrefix
                }}<span class="text-ink">{{ copy.search.help.both }}</span>
              </li>
            </ul>
          </div>
        </div>

        <!-- One line in place of the list. -->
        <p
          v-else-if="body.kind === 'line' || body.kind === 'none'"
          id="search-list"
          class="body px-3 py-4"
          :class="{ 'text-ink-secondary': body.kind === 'line' && body.quiet }"
          role="status"
        >
          {{ body.text }}
        </p>

        <!-- The rows: the Ask row on top for a question, Shots, then Docs. -->
        <ul
          v-else
          id="search-list"
          class="flex min-h-0 flex-col gap-0.5 overflow-y-auto p-2 empty:hidden"
          role="listbox"
          :aria-label="copy.search.results"
        >
          <template v-for="(entry, index) in entries" :key="index">
            <li
              v-if="entry.row.kind === 'heading'"
              class="caption text-ink-secondary flex-none px-2 pt-1.5 pb-0.5"
              role="presentation"
            >
              {{ entry.row.text }}
            </li>
            <li v-else-if="entry.row.kind === 'down'" :class="DOWN" role="presentation">
              <StateGlyph name="error" class="mt-0.5" />
              <span>{{ entry.row.text }}</span>
            </li>
            <li
              v-else
              :id="optionId(entry.choice)"
              :class="[ROW, ROW_SIZE[entry.row.kind]]"
              class="flex-none"
              role="option"
              :aria-selected="entry.choice === highlighted"
              :data-highlighted="entry.choice === highlighted"
              :data-kind="entry.row.kind"
              tabindex="-1"
              @mousedown.prevent
              @mousemove="sel = entry.choice"
              @click="choose(entry.choice)"
              @keydown.enter.prevent="choose(entry.choice)"
            >
              <template v-if="entry.row.kind === 'shot'">
                <span class="bg-canvas relative h-8 w-12 flex-none overflow-hidden rounded-xs">
                  <img
                    v-if="thumbOf(entry.row.shot)"
                    :src="thumbOf(entry.row.shot)!"
                    alt=""
                    class="block h-full w-full object-cover"
                    loading="lazy"
                  />
                  <span
                    v-else
                    class="text-ink-secondary absolute inset-0 grid place-items-center text-center text-[10px] leading-3"
                    >{{ noPhoto(entry.row.shot) }}</span
                  >
                </span>
                <span class="grid min-w-0 flex-1">
                  <span class="code truncate">
                    <span class="mr-1.5">{{ entry.row.shot.frame }}</span>{{ entry.row.shot.name }}
                  </span>
                  <span class="caption text-ink-secondary truncate max-sm:whitespace-normal">
                    <template
                      v-for="(piece, at) in shotWhere(
                        entry.row.shot,
                        entry.row.matched,
                        entry.row.allRolls,
                      )"
                      :key="at"
                      ><template v-if="at > 0"> · </template
                      ><span v-if="piece.why" class="text-ink" data-part="why">{{
                        piece.text
                      }}</span
                      ><span v-else-if="piece.code" class="code">{{ piece.text }}</span
                      ><template v-else>{{ piece.text }}</template></template
                    >
                  </span>
                </span>
                <span
                  class="inline-flex flex-none items-center gap-1 self-start pt-px whitespace-nowrap"
                  :class="
                    entry.row.shot.state === 'kept'
                      ? 'caption-strong text-keep'
                      : 'caption text-ink-secondary'
                  "
                  :data-state="entry.row.shot.state"
                >
                  <StateGlyph
                    v-if="stateOf(entry.row.shot).glyph"
                    :name="stateOf(entry.row.shot).glyph!"
                  />{{ stateOf(entry.row.shot).word }}
                </span>
              </template>
              <span v-else-if="entry.row.kind === 'doc'" class="grid min-w-0 gap-0.5">
                <span class="flex min-w-0 items-baseline gap-2 overflow-hidden whitespace-nowrap">
                  <span class="body">{{ entry.row.passage.title }}</span>
                  <span class="caption text-ink-secondary truncate">{{
                    entry.row.passage.section
                  }}</span>
                </span>
                <span class="caption text-ink-secondary line-clamp-2">{{
                  entry.row.passage.snippet
                }}</span>
              </span>
              <template v-else-if="entry.row.kind === 'ask'">
                <span class="min-w-0 truncate">{{ copy.search.ask(entry.row.question) }}</span>
                <span :class="META">{{ copy.search.askMeta }}</span>
              </template>
              <span v-else-if="entry.row.kind === 'more'" class="min-w-0 truncate">{{
                copy.search.showAll(entry.row.count)
              }}</span>
              <template v-else>
                <span class="min-w-0 truncate">{{ copy.search.allRolls }}</span>
                <span :class="META">{{ copy.search.moreMatches(entry.row.more) }}</span>
              </template>
            </li>
          </template>
        </ul>

        <footer
          class="border-line flex flex-none flex-wrap gap-x-4 gap-y-1.5 border-t px-3 py-2 max-sm:hidden"
        >
          <span
            v-for="hint in foot"
            :key="hint.does"
            class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5!"
          >
            <KeyCap
              v-for="(cap, at) in hint.caps"
              :key="cap.k"
              :k="cap.k"
              :name="'name' in cap ? cap.name : undefined"
              :class="{ '-ml-0.5': at > 0 }"
            />{{ hint.does }}
          </span>
        </footer>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
