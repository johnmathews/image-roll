<script setup lang="ts">
/**
 * The login screen (components/LoginScreen/README.md): the user name, the password and Log in
 * on a panel in the middle of the window, with any message above the panel. The router shows
 * it only on a server that asks for a login, to a reader who has none (router/index.ts).
 *
 * After failed logins in a row the server takes no login for a while, and says for how many
 * seconds (docs/api.md §1.2). The session store counts them down. This screen shows the count
 * and switches the button off until it ends.
 */
import { computed, nextTick, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { type ApiError, isTimeout, isUnreachable } from '@/api/client'
import AppButton from '@/components/AppButton.vue'
import InlineError from '@/components/InlineError.vue'
import TextField from '@/components/TextField.vue'
import * as copy from '@/lib/copy'
import type { ErrorCopy } from '@/lib/copy'
import { afterLogin } from '@/router'
import { useSessionStore } from '@/stores/session'

/** While more than this is left, the count is read out only at each multiple of it. */
const READ_OUT_EVERY_SECONDS = 10

const session = useSessionStore()
const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
/** True from the press until the server has answered. */
const sending = ref(false)
const failure = ref<ErrorCopy | null>(null)
/**
 * What a screen reader hears of the count after the message itself: the seconds left at each
 * multiple of ten, and that the wait is over. Never every second.
 */
const readOut = ref('')
const usernameField = useTemplateRef<InstanceType<typeof TextField>>('usernameField')
const passwordField = useTemplateRef<InstanceType<typeof TextField>>('passwordField')

const hold = computed(() => session.loginHold)

/** The one message above the panel. A paused login takes the place of any other message. */
const message = computed<ErrorCopy | null>(() =>
  hold.value
    ? copy.errors.loginPaused(hold.value.afterFailures, hold.value.checked)
    : failure.value,
)

watch(hold, (now, before) => {
  if (now === null) {
    // The time is up: the screen is as it was before a login, and the button works again.
    if (before !== null && !sending.value) {
      failure.value = null
      readOut.value = copy.login.waitOver
    }
    return
  }
  const { seconds, secondsLeft } = now
  // The message says the first figure itself, once.
  if (secondsLeft === seconds) readOut.value = ''
  else if (secondsLeft % READ_OUT_EVERY_SECONDS === 0)
    readOut.value = copy.login.secondsLeft(secondsLeft)
})

/** Why a login did not work, in the screen's words. Never which of the two was wrong. */
function said(error: ApiError): ErrorCopy {
  if (error.code === 'login_failed') return copy.errors.loginFailed
  if (error.code === 'login_busy') return copy.errors.loginBusy
  if (isTimeout(error)) return copy.errors.loginUnknown
  if (isUnreachable(error)) return copy.errors.loginUnreachable
  return copy.errors.loginRefused([error.message, error.hint].filter(Boolean).join(' '))
}

/** Puts focus in a field when it is in neither: a button that is switched off cannot hold it. */
function keepFocusInAField(): void {
  const focused = document.activeElement?.id ?? ''
  if (!['login-username', 'login-password'].includes(focused)) passwordField.value?.focus()
}

async function logIn(): Promise<void> {
  // During the wait ⏎ sends nothing: the server would refuse it, and the count says why.
  if (sending.value || hold.value !== null) return
  if (username.value.trim() === '' || password.value === '') {
    failure.value = copy.errors.loginEmpty
    ;(username.value.trim() === '' ? usernameField : passwordField).value?.focus()
    return
  }
  failure.value = null
  readOut.value = ''
  sending.value = true
  const failed = await session.logIn(username.value, password.value)
  sending.value = false
  if (failed === null) {
    await router.replace(afterLogin(route))
    return
  }
  failure.value = said(failed)
  if (failed.code === 'login_failed') {
    // The user name stays. The password is typed again.
    password.value = ''
    await nextTick()
    passwordField.value?.focus()
  } else if (hold.value !== null) {
    // Refused unchecked: both fields keep what was typed.
    await nextTick()
    keepFocusInAField()
  }
}

onMounted(() => usernameField.value?.focus())
</script>

<template>
  <main
    id="login-screen"
    class="bg-canvas grid h-dvh grid-cols-[minmax(0,320px)] place-content-center gap-3 overflow-y-auto p-4"
  >
    <InlineError v-if="message" id="login-message" :copy="message">
      <template v-if="hold">
        <!-- Read out once with the message, as the server gave it. -->
        <span class="sr-only">{{ copy.login.secondsLeft(hold.seconds) }}</span>
        <!-- The count on screen. It changes every second, so it is kept from being read out. -->
        <p id="login-countdown" class="label tabular-nums" aria-hidden="true">
          {{ copy.login.secondsLeft(hold.secondsLeft) }}
        </p>
      </template>
    </InlineError>
    <p id="login-read-out" class="sr-only" role="status">{{ readOut }}</p>
    <form
      id="login-form"
      class="bg-panel border-line grid gap-4 rounded-lg border p-6"
      novalidate
      @submit.prevent="logIn"
    >
      <h1 class="title-2">{{ copy.app.name }}</h1>
      <TextField
        id="login-username"
        ref="usernameField"
        v-model="username"
        :label="copy.login.username"
        name="username"
        autocomplete="username"
      />
      <TextField
        id="login-password"
        ref="passwordField"
        v-model="password"
        :label="copy.login.password"
        type="password"
        name="password"
        autocomplete="current-password"
      />
      <AppButton
        id="login-submit"
        class="justify-self-start max-sm:h-11 max-sm:justify-self-stretch"
        kind="primary"
        type="submit"
        :busy="sending"
        :disabled="hold !== null"
      >
        {{ sending ? copy.login.submitting : copy.login.submit }}
      </AppButton>
    </form>
  </main>
</template>
