import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { type ApiError, api, asApiError } from '@/api/client'
import type { RollSummary } from '@/api/types'

/** The roll list in the shell: every roll on the server, newest first. */
export const useRollsStore = defineStore('rolls', () => {
  const rolls = ref<RollSummary[]>([])
  const status = ref<'loading' | 'ready' | 'failed'>('loading')
  const error = ref<ApiError | null>(null)

  /** The roll the app opens on: the newest in review, else the newest still open, else the newest. */
  const opening = computed<RollSummary | null>(
    () =>
      rolls.value.find((roll) => roll.state === 'analysed') ??
      rolls.value.find((roll) => roll.reviewable) ??
      rolls.value[0] ??
      null,
  )

  async function load(): Promise<void> {
    try {
      rolls.value = await api.listRolls()
      error.value = null
      status.value = 'ready'
    } catch (failure) {
      error.value = asApiError(failure)
      status.value = 'failed'
    }
  }

  return { rolls, status, error, opening, load }
})
