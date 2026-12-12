<script setup lang="ts">
/**
 * The login screen (components/LoginScreen/README.md): the user name, the password and Log in
 * on a panel in the middle of the window, with any message above the panel. The router shows
 * it only on a server that asks for a login, to a reader who has none (router/index.ts).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { type ApiError, isTimeout, isUnreachable } from '@/api/client'
import AppButton from '@/components/AppButton.vue'
import InlineError from '@/components/InlineError.vue'
import TextField from '@/components/TextField.vue'
import * as copy from '@/lib/copy'
import type { ErrorCopy } from '@/lib/copy'
import { afterLogin } from '@/router'
import { useSessionStore } from '@/stores/session'

/**
 * How long a login may go unanswered before the screen says that it waits. A login is checked
 * in well under this, and the shortest wait the server imposes after failed logins is 1 second.
 */
const SAYS_WAITING_AFTER_MS = 1000

const session = useSessionStore()
const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
/** True from the press until the server has answered. */
const sending = ref(false)
/** True once a login has gone unanswered for {@link SAYS_WAITING_AFTER_MS}. */
const waiting = ref(false)
const failure = ref<ErrorCopy | null>(null)
const usernameField = useTemplateRef<InstanceType<typeof TextField>>('usernameField')
const passwordField = useTemplateRef<InstanceType<typeof TextField>>('passwordField')
let waitingTimer: ReturnType<typeof setTimeout> | undefined

/** The one message above the panel. */
const message = computed<ErrorCopy | null>(() =>
  waiting.value ? copy.errors.loginWaiting : failure.value,
)

/** Why a login did not work, in the screen's words. Never which of the two was wrong. */
function said(error: ApiError): ErrorCopy {
  if (error.code === 'login_failed') return copy.errors.loginFailed
  if (error.code === 'login_busy') return copy.errors.loginBusy
  if (isTimeout(error)) return copy.errors.loginUnknown
  if (isUnreachable(error)) return copy.errors.loginUnreachable
  return copy.errors.loginRefused([error.message, error.hint].filter(Boolean).join(' '))
}

async function logIn(): Promise<void> {
  if (sending.value) return
  if (username.value.trim() === '' || password.value === '') {
    failure.value = copy.errors.loginEmpty
    ;(username.value.trim() === '' ? usernameField : passwordField).value?.focus()
    return
  }
  failure.value = null
  sending.value = true
  waitingTimer = setTimeout(() => (waiting.value = true), SAYS_WAITING_AFTER_MS)
  const failed = await session.logIn(username.value, password.value)
  clearTimeout(waitingTimer)
  waiting.value = false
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
  }
}

onMounted(() => usernameField.value?.focus())
onBeforeUnmount(() => clearTimeout(waitingTimer))
</script>

<template>
  <main
    id="login-screen"
    class="bg-canvas grid h-dvh grid-cols-[minmax(0,320px)] place-content-center gap-3 overflow-y-auto p-4"
  >
    <InlineError v-if="message" id="login-message" :copy="message" />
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
        :busy="sending && !waiting"
        :disabled="waiting"
      >
        {{ sending && !waiting ? copy.login.submitting : copy.login.submit }}
      </AppButton>
    </form>
  </main>
</template>
