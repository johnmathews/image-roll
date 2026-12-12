/** A failed request, in the words the screen shows for it. */
import { type ApiError, isUnreachable } from '@/api/client'

import * as copy from './copy'
import type { ErrorCopy } from './copy'

/** The server's own words for a failure: its message, then its hint. Null when it was silent. */
export const serverSays = (error: ApiError): string | null =>
  isUnreachable(error) ? null : [error.message, error.hint].filter(Boolean).join(' ')

/** Why the roll list did not load. */
export function rollsFailure(error: ApiError): ErrorCopy {
  if (error.code === 'dataset_not_ready') return copy.errors.datasetNotReady
  const said = serverSays(error)
  return said === null ? copy.errors.rollsUnreachable : copy.errors.rollsFailed(said)
}

/** Why a roll did not load. */
export function rollFailure(name: string, error: ApiError): ErrorCopy {
  if (error.code === 'dataset_not_ready') return copy.errors.datasetNotReady
  const said = serverSays(error)
  return said === null ? copy.errors.rollUnreachable(name) : copy.errors.rollFailed(name, said)
}
