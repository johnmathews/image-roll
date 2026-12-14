/**
 * The password form's rules (components/ProfileScreen/README.md, brand-design.md §10, call 74):
 * what the browser checks before it sends a new password, and what each refusal does to the
 * form. The browser checks in the server's order (docs/api.md §4.12 item 4), so whichever side
 * catches a mistake, the message is the same.
 */
import { type ApiError, isTimeout, isUnreachable } from '@/api/client'
import type { PasswordChange, PasswordRules } from '@/api/types'

import * as copy from './copy'
import type { ErrorCopy } from './copy'
import { serverSays } from './failures'

export type PasswordFields = PasswordChange
export type PasswordField = keyof PasswordFields

/** A refusal as the form shows it: the message, the fields to empty, the field to focus. */
export interface PasswordProblem {
  copy: ErrorCopy
  /** The fields typed again: they are emptied. */
  clear: PasswordField[]
  /** The field that takes focus, or null to leave focus where it is. */
  focus: PasswordField | null
}

const FIELDS: readonly PasswordField[] = ['current', 'new', 'again']

/**
 * A password's length as the server counts it: Unicode code points (NIST SP 800-63B). An emoji
 * counts once, where `String.length` counts its two UTF-16 units.
 */
export const characters = (text: string): number => [...text].length

const notChanged = (fact: string): ErrorCopy => copy.errors.passwordNotChanged(fact)
const { passwordFacts: FACTS } = copy.errors

function empty(fields: PasswordFields): PasswordProblem | null {
  const first = FIELDS.find((field) => fields[field] === '')
  return first === undefined ? null : { copy: notChanged(FACTS.empty), clear: [], focus: first }
}

function length(fields: PasswordFields, rules: PasswordRules): PasswordProblem | null {
  const n = characters(fields.new)
  const fact =
    n < rules.min_characters
      ? FACTS.short(n, rules.min_characters)
      : n > rules.max_characters
        ? FACTS.long(n, rules.max_characters)
        : null
  return fact === null ? null : { copy: notChanged(fact), clear: ['new', 'again'], focus: 'new' }
}

const differ: PasswordProblem = {
  copy: notChanged(FACTS.differ),
  clear: ['new', 'again'],
  focus: 'new',
}

/** What is wrong with the form before it is sent, in the server's order. Null when nothing is. */
export function checkPassword(
  fields: PasswordFields,
  rules: PasswordRules,
): PasswordProblem | null {
  return empty(fields) ?? length(fields, rules) ?? (fields.new !== fields.again ? differ : null)
}

/**
 * What a refusal from the server does to the form. A hold on the change is not here: the
 * session store counts it down (`loginHold`), and the page shows it in place of this.
 */
export function passwordRefused(
  error: ApiError,
  fields: PasswordFields,
  rules: PasswordRules,
): PasswordProblem {
  switch (error.code) {
    case 'current_password_wrong':
      return { copy: notChanged(FACTS.wrong), clear: ['current'], focus: 'current' }
    case 'password_empty':
      return empty(fields) ?? { copy: notChanged(FACTS.empty), clear: [], focus: null }
    case 'password_too_short':
    case 'password_too_long':
      return (
        length(fields, rules) ?? {
          copy: copy.errors.passwordRefused(error.message),
          clear: [],
          focus: null,
        }
      )
    case 'passwords_differ':
      return differ
  }
  if (isTimeout(error) || isUnreachable(error)) {
    return { copy: copy.errors.passwordUnknown, clear: [], focus: null }
  }
  return {
    copy: copy.errors.passwordRefused(serverSays(error) ?? error.message),
    clear: [],
    focus: null,
  }
}
