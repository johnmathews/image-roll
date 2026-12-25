<script setup lang="ts">
/**
 * The Profile page (components/ProfileScreen/README.md, mockup 261213-account-settings-profile,
 * 2A): who is logged in, where the password came from, and the form that changes it.
 *
 * The browser checks the form before it sends it (`checkPassword`, lib/account.ts). A wrong
 * current password counts toward the login's wait, which the session store counts down, so a
 * held change shows that count here as the login screen does. A change ends every other
 * session: the server's answer sets a new cookie for this browser (ADR-0016).
 *
 * Esc and "Back to contact sheet" go to the roll open last (`backToWork`, router/index.ts).
 */
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  useTemplateRef,
  watchEffect,
} from 'vue'
import { useRouter } from 'vue-router'

import { api, asApiError, type ApiError } from '@/api/client'
import type { Account, PasswordRules } from '@/api/types'
import AppButton from '@/components/AppButton.vue'
import FactList from '@/components/FactList.vue'
import FactRow from '@/components/FactRow.vue'
import InlineError from '@/components/InlineError.vue'
import KeyCap from '@/components/KeyCap.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import SlidersToast from '@/components/SlidersToast.vue'
import TextField from '@/components/TextField.vue'
import { paletteKeycap, useShortcuts } from '@/composables/shortcuts'
import {
  type PasswordFields,
  type PasswordProblem,
  checkPassword,
  passwordRefused,
} from '@/lib/account'
import * as copy from '@/lib/copy'
import type { ErrorCopy } from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { localClock, localDay } from '@/lib/format'
import { keycap } from '@/lib/keymap'
import { backToWork, typingKept } from '@/router'
import { useSessionStore } from '@/stores/session'

/** The rules until the server has said its own: the ADR's figures. */
const DEFAULT_RULES: PasswordRules = { min_characters: 15, max_characters: 1024 }

const session = useSessionStore()
const router = useRouter()

const account = ref<Account | null>(null)
const loadError = ref<ApiError | null>(null)
const fields = ref<PasswordFields>({ current: '', new: '', again: '' })
const sending = ref(false)
const problem = ref<PasswordProblem | null>(null)
/** True from a change the server confirmed until the form is sent again. */
const changed = ref(false)

const title = useTemplateRef<HTMLElement>('title')
const inputs = {
  current: useTemplateRef<InstanceType<typeof TextField>>('current'),
  new: useTemplateRef<InstanceType<typeof TextField>>('new'),
  again: useTemplateRef<InstanceType<typeof TextField>>('again'),
}

const rules = computed(() => account.value?.password_rules ?? DEFAULT_RULES)
/** False on a server with no login: there is no password to change. */
const hasLogin = computed(() => account.value?.login_required ?? session.loginRequired !== false)
const username = computed(() => account.value?.username ?? session.username)
const hold = computed(() => session.loginHold)

/** The one message above the form. A held change takes the place of any other. */
const message = computed<ErrorCopy | null>(() =>
  hold.value
    ? copy.errors.passwordPaused(hold.value.afterFailures, hold.value.checked)
    : (problem.value?.copy ?? null),
)

const loadFailure = computed(() =>
  loadError.value ? copy.errors.profile(serverSays(loadError.value)) : null,
)

/** "Changed here on 2026-12-13 at 14:02", or where the settings file's password applies. */
const passwordFact = computed(() => {
  const password = account.value?.password
  if (!password || password.source !== 'catalogue' || password.changed_at === null) {
    return { value: copy.account.fromSettingsFile, where: copy.account.fromSettingsFileWhere }
  }
  const when = copy.account.when(localDay(password.changed_at), localClock(password.changed_at))
  return {
    value:
      password.changed_by === 'reset-password'
        ? copy.account.resetOnServer(when)
        : copy.account.changedHere(when),
    where: copy.account.inCatalogueWhere,
  }
})

async function load(): Promise<void> {
  try {
    account.value = await api.getAccount()
    loadError.value = null
  } catch (failure) {
    loadError.value = asApiError(failure)
  }
}

/** Empties the fields to type again, and puts focus where the problem says. */
async function show(found: PasswordProblem): Promise<void> {
  problem.value = found
  for (const field of found.clear) fields.value[field] = ''
  await nextTick()
  if (found.focus !== null) inputs[found.focus].value?.focus()
}

async function change(): Promise<void> {
  // During the wait the button is off, and ⏎ in a field sends nothing either.
  if (sending.value || hold.value !== null) return
  changed.value = false
  const found = checkPassword(fields.value, rules.value)
  if (found !== null) return show(found)
  problem.value = null
  sending.value = true
  const result = await session.changePassword({ ...fields.value })
  sending.value = false
  if ('account' in result) {
    account.value = result.account
    fields.value = { current: '', new: '', again: '' }
    changed.value = true
    return
  }
  const refused = passwordRefused(result.error, fields.value, rules.value)
  if (hold.value !== null) {
    // Held: the count says why. A wrong current password is still typed again. The button that
    // had focus is now off, so focus goes where the next try starts.
    problem.value = null
    for (const field of refused.clear) fields.value[field] = ''
    await nextTick()
    inputs.current.value?.focus()
    return
  }
  await show(refused)
}

const back = (): void => void router.push(backToWork())

// A typed password keeps the page: Esc and the G places do nothing until every field is empty.
watchEffect(() => {
  const { current, new: next, again } = fields.value
  typingKept.value = current !== '' || next !== '' || again !== ''
})
onBeforeUnmount(() => (typingKept.value = false))

const hints: KeyHint[] = [
  { keys: [keycap('back')], does: copy.keys.back },
  { keys: [keycap('shortcuts')], does: copy.keys.shortcuts },
  { keys: [paletteKeycap()], does: copy.keys.commands },
]

useShortcuts({
  Escape: (event) => {
    event.preventDefault()
    if (!typingKept.value) back()
  },
})

onMounted(() => {
  title.value?.focus()
  void load()
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col overflow-y-auto" data-part="profile">
    <header
      class="border-line flex flex-none flex-wrap items-center gap-x-5 gap-y-2 border-b p-3 sm:px-5"
    >
      <div class="mr-auto grid min-w-0">
        <span class="caption text-ink-secondary">{{ copy.account.profile }}</span>
        <h1
          id="profile-title"
          ref="title"
          class="title-1 outline-none wrap-anywhere"
          tabindex="-1"
          data-focus-home
        >
          {{ hasLogin ? username : copy.account.noLogin }}
        </h1>
      </div>
      <AppButton kind="quiet" reach @click="back">
        {{ copy.actions.backToSheet }}<KeyCap k="Esc" />
      </AppButton>
    </header>

    <div
      class="grid flex-1 content-start gap-5 px-3 pt-3 pb-5 sm:gap-6 sm:px-5 sm:pt-5 sm:pb-6 *:max-w-[640px] *:min-w-0"
    >
      <InlineError v-if="loadFailure" :copy="loadFailure">
        <AppButton @click="load()">{{ copy.account.retryProfile }}</AppButton>
      </InlineError>

      <section class="grid gap-2" aria-labelledby="profile-login-heading">
        <h2 id="profile-login-heading" class="caption text-ink-secondary">
          {{ copy.account.login }}
        </h2>
        <dl id="profile-facts" class="border-line m-0 grid border-t">
          <FactRow v-if="hasLogin" :name="copy.account.userName" :where="copy.account.userWhere">
            <span class="code wrap-anywhere">{{ username }}</span>
          </FactRow>
          <FactRow v-else :name="copy.account.userName" :where="copy.account.noUserWhere">
            <span class="body">{{ copy.account.noUser }}</span>
          </FactRow>
          <FactRow v-if="hasLogin" :name="copy.account.password" :where="passwordFact.where">
            <span class="body">{{ passwordFact.value }}</span>
          </FactRow>
        </dl>
      </section>

      <section v-if="hasLogin" class="grid gap-2" aria-labelledby="profile-password-heading">
        <h2 id="profile-password-heading" class="caption text-ink-secondary">
          {{ copy.account.changePassword }}
        </h2>
        <div v-if="message || changed" class="grid gap-2 *:max-w-[520px]">
          <InlineError v-if="message" id="password-message" :copy="message">
            <template v-if="hold">
              <!-- Read out once with the message, as the server gave it. -->
              <span class="sr-only">{{ copy.login.secondsLeft(hold.seconds) }}</span>
              <!-- The count on screen changes every second, so it is kept from being read out. -->
              <p id="password-countdown" class="label tabular-nums" aria-hidden="true">
                {{ copy.login.secondsLeft(hold.secondsLeft) }}
              </p>
            </template>
          </InlineError>
          <!-- The result note: InlineError's plain sibling, no glyph and no colour (call 75). -->
          <div
            v-else-if="changed"
            id="password-result"
            class="bg-panel border-line grid content-start justify-items-start gap-1 rounded-lg border px-4 pt-3 pb-4"
            role="status"
            data-part="result"
          >
            <p class="label text-ink" data-part="heading">{{ copy.account.changed.heading }}</p>
            <FactList :items="copy.account.changed.items" />
          </div>
        </div>
        <form id="password-form" class="grid gap-4 sm:max-w-80" novalidate @submit.prevent="change">
          <TextField
            id="password-current"
            ref="current"
            v-model="fields.current"
            :label="copy.account.current"
            type="password"
            name="current-password"
            autocomplete="current-password"
          />
          <TextField
            id="password-new"
            ref="new"
            v-model="fields.new"
            :label="copy.account.new"
            type="password"
            name="new-password"
            autocomplete="new-password"
            :hint="copy.account.atLeast(rules.min_characters)"
          />
          <TextField
            id="password-again"
            ref="again"
            v-model="fields.again"
            :label="copy.account.again"
            type="password"
            name="new-password-again"
            autocomplete="new-password"
          />
          <AppButton
            id="password-submit"
            class="justify-self-start max-sm:h-11 max-sm:justify-self-stretch"
            kind="primary"
            type="submit"
            :busy="sending"
            :disabled="hold !== null"
          >
            {{ sending ? copy.account.changing : copy.account.changePassword }}
          </AppButton>
        </form>
      </section>
    </div>
    <SlidersToast />
    <ShortcutBar class="hidden sm:flex" :hints="hints" />
  </div>
</template>
