<script setup lang="ts">
/**
 * The Settings page (components/SettingsScreen/README.md, mockups
 * 261213-account-settings-profile, 2A, and 261218-overlay-depth-fill, 3a): the depth colours,
 * kept for the account on the server (D38), then the theme of this browser, then the server's
 * settings, each with the setting in the settings file that changes it. `GET /api/settings`
 * sends no secret, so none can show (docs/api.md §4.13). Every value is drawn as text.
 *
 * Esc and "Back to contact sheet" go to the roll open last (`backToWork`, router/index.ts).
 */
import { computed, onMounted, ref, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'

import { api, asApiError, type ApiError } from '@/api/client'
import type { DepthColours, ServerSettings } from '@/api/types'
import AppButton from '@/components/AppButton.vue'
import FactList from '@/components/FactList.vue'
import FactRow from '@/components/FactRow.vue'
import InlineError from '@/components/InlineError.vue'
import KeyCap from '@/components/KeyCap.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import SlidersToast from '@/components/SlidersToast.vue'
import StateGlyph from '@/components/StateGlyph.vue'
import { paletteKeycap, useShortcuts } from '@/composables/shortcuts'
import { useTheme } from '@/composables/theme'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { localClock } from '@/lib/format'
import { keycap } from '@/lib/keymap'
import { backToWork } from '@/router'
import { usePreferencesStore } from '@/stores/preferences'

const router = useRouter()
const { theme, other, toggle } = useTheme()
const preferences = usePreferencesStore()

/** The depth colours in use, and the set the one button switches to. */
const colours = computed(() => preferences.depthColours)
const otherColours = computed<DepthColours>(() => (colours.value === 'hues' ? 'ramp' : 'hues'))
const coloursFailure = computed(() =>
  preferences.saveError ? copy.errors.depthColours(serverSays(preferences.saveError)) : null,
)

async function switchColours(): Promise<void> {
  await preferences.setDepthColours(otherColours.value)
}

const settings = ref<ServerSettings | null>(null)
const loadError = ref<ApiError | null>(null)
const loading = ref(true)
const title = useTemplateRef<HTMLElement>('title')

const S = copy.settings

const failure = computed(() =>
  loadError.value ? copy.errors.settings(serverSays(loadError.value)) : null,
)

/** When the server asked Immich, in the reader's clock: "14:02". */
const checkedAt = computed(() => {
  const at = settings.value?.immich_server.checked_at
  return at ? localClock(at) : null
})

async function load(): Promise<void> {
  loading.value = true
  try {
    settings.value = await api.getSettings()
    loadError.value = null
  } catch (failed) {
    loadError.value = asApiError(failed)
  } finally {
    loading.value = false
  }
}

const back = (): void => void router.push(backToWork())

const hints: KeyHint[] = [
  { keys: [keycap('back')], does: copy.keys.back },
  { keys: [keycap('shortcuts')], does: copy.keys.shortcuts },
  { keys: [paletteKeycap()], does: copy.keys.commands },
]

useShortcuts({
  Escape: (event) => {
    event.preventDefault()
    back()
  },
})

onMounted(() => {
  title.value?.focus()
  void load()
  // The preferences are read after the login; a read that failed is tried again here.
  if (preferences.status === 'failed') void preferences.load()
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col overflow-y-auto" data-part="settings">
    <header
      class="border-line flex flex-none flex-wrap items-center gap-x-5 gap-y-2 border-b p-3 sm:px-5"
    >
      <div class="mr-auto grid min-w-0">
        <span class="caption text-ink-secondary">{{ copy.account.settings }}</span>
        <h1
          id="settings-title"
          ref="title"
          class="title-1 outline-none wrap-anywhere"
          tabindex="-1"
          data-focus-home
        >
          {{ S.title(settings?.version ?? null) }}
        </h1>
      </div>
      <AppButton kind="quiet" reach @click="back">
        {{ copy.actions.backToSheet }}<KeyCap k="Esc" />
      </AppButton>
    </header>

    <div
      class="grid flex-1 content-start gap-5 px-3 pt-3 pb-5 sm:gap-6 sm:px-5 sm:pt-5 sm:pb-6 *:max-w-[640px] *:min-w-0"
    >
      <section class="grid gap-2" aria-labelledby="settings-account-heading">
        <h2 id="settings-account-heading" class="caption text-ink-secondary">
          {{ S.yourAccount }}
        </h2>
        <dl id="settings-account" class="border-line m-0 grid border-t">
          <FactRow :name="S.depthColours" :where="S.depthColoursWhere">
            <span
              class="inline-flex flex-wrap items-center gap-x-2 gap-y-1"
              data-part="depth-colours"
              :data-depth-colours="colours"
            >
              <span class="inline-flex items-center gap-1" aria-hidden="true">
                <span class="band-chip band-chip-legend" data-band="background"></span>
                <span class="band-chip band-chip-legend" data-band="middle"></span>
                <span class="band-chip band-chip-legend" data-band="foreground"></span>
              </span>
              <span class="body">{{ S.depthColourName[colours] }}</span>
            </span>
            <AppButton
              id="settings-depth-colours"
              reach
              :busy="preferences.saving"
              @click="switchColours"
            >
              {{ preferences.saving ? S.saving : S.useDepthColours[otherColours] }}
            </AppButton>
            <InlineError v-if="coloursFailure" :copy="coloursFailure" />
          </FactRow>
        </dl>
      </section>

      <section class="grid gap-2" aria-labelledby="settings-browser-heading">
        <h2 id="settings-browser-heading" class="caption text-ink-secondary">
          {{ S.thisBrowser }}
        </h2>
        <dl id="settings-theme" class="border-line m-0 grid border-t">
          <FactRow :name="S.theme" :where="S.themeWhere">
            <span class="body">{{ S.themeName[theme] }}</span>
            <AppButton id="settings-theme-switch" @click="toggle">
              {{ copy.actions.switchTheme(other()) }}
            </AppButton>
          </FactRow>
        </dl>
      </section>

      <section class="grid gap-2" aria-labelledby="settings-server-heading">
        <h2 id="settings-server-heading" class="caption text-ink-secondary">{{ S.server }}</h2>
        <InlineError v-if="failure" :copy="failure">
          <AppButton id="settings-retry" @click="load()">{{ S.retry }}</AppButton>
        </InlineError>
        <p v-else-if="loading && settings === null" class="caption text-ink-secondary">
          {{ S.loading }}
        </p>
        <template v-if="settings">
          <section
            id="settings-note"
            class="bg-panel border-line grid max-w-[520px] content-start justify-items-start gap-1 rounded-lg border px-4 pt-3 pb-4"
            :aria-label="S.noteLabel"
          >
            <p class="label text-ink">{{ S.note.heading }}</p>
            <FactList :items="S.note.items" />
          </section>
          <dl id="settings-server" class="border-line m-0 grid border-t">
            <FactRow :name="S.photos" :where="S.inSettingsFile(settings.photos_root.setting)">
              <code v-if="settings.photos_root.value" class="code wrap-anywhere">{{
                settings.photos_root.value
              }}</code>
              <span v-else class="body">{{ S.notSet }}</span>
            </FactRow>
            <FactRow :name="S.immich" :where="S.inSettingsFile(settings.immich_server.setting)">
              <template v-if="settings.immich_server.value">
                <code class="code wrap-anywhere">{{ settings.immich_server.value }}</code>
                <template v-if="checkedAt !== null">
                  <span v-if="settings.immich_server.answered" class="caption text-ink">
                    {{ S.answered(checkedAt) }}
                  </span>
                  <template v-else>
                    <span
                      class="caption text-error-ink inline-flex items-start gap-1"
                      data-part="immich-down"
                    >
                      <StateGlyph name="error" class="mt-0.5" /><span>{{
                        S.didNotAnswer(checkedAt)
                      }}</span>
                    </span>
                    <span class="caption text-ink">{{ S.didNotAnswerMeans }}</span>
                  </template>
                </template>
              </template>
              <span v-else class="body">{{ S.notSet }}</span>
            </FactRow>
            <FactRow :name="S.apiKey" :where="S.inSettingsFile(settings.immich_api_key.setting)">
              <span class="body">{{ settings.immich_api_key.set ? S.keySet : S.notSet }}</span>
            </FactRow>
            <FactRow
              :name="S.docs"
              :where="{ before: S.inSettingsFileMany, codes: settings.docs_server.settings }"
            >
              <span
                v-if="settings.docs_server.set && settings.docs_server.link_base"
                class="body wrap-anywhere"
                >{{ S.docsSet(settings.docs_server.link_base).before
                }}<code class="code">{{ S.docsSet(settings.docs_server.link_base).code }}</code
                >{{ S.docsSet(settings.docs_server.link_base).after }}</span
              >
              <span v-else class="body">{{ S.docsNotSet }}</span>
            </FactRow>
            <FactRow :name="S.retention" :where="S.fixedNoSetting">
              <span class="body">{{ S.deletedAfter(settings.retention.days) }}</span>
            </FactRow>
            <FactRow :name="S.sessions" :where="S.fixed">
              <span class="body">{{
                S.sessionsEnd(settings.session.idle_days, settings.session.lifetime_days)
              }}</span>
            </FactRow>
          </dl>
        </template>
      </section>
    </div>
    <SlidersToast />
    <ShortcutBar class="hidden sm:flex" :hints="hints" />
  </div>
</template>
