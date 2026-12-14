// W5 (mockup 261213-account-settings-profile, 2A): what the browser checks before it sends a
// new password, and what each refusal says. The words are the mockup's.
import { describe, expect, it } from 'vitest'

import { ApiError } from '@/api/client'
import { characters, checkPassword, passwordRefused, type PasswordFields } from '@/lib/account'
import * as copy from '@/lib/copy'

const RULES = { min_characters: 15, max_characters: 1024 }
const GOOD = 'a new pass phrase'
const fields = (overrides: Partial<PasswordFields> = {}): PasswordFields => ({
  current: 'demo-password',
  new: GOOD,
  again: GOOD,
  ...overrides,
})

/** A refusal as the form shows it: its one fact, the fields emptied, the field with focus. */
const said = (problem: ReturnType<typeof checkPassword>) =>
  problem && {
    failed: problem.copy.failed,
    fact: problem.copy.items,
    clear: problem.clear,
    focus: problem.focus,
  }

describe('counting a password’s characters as the server does', () => {
  it('counts an emoji once, where String.length counts it twice', () => {
    expect('🔑'.length).toBe(2)
    expect(characters('🔑')).toBe(1)
    expect(characters('fifteen chars!!')).toBe(15)
    expect(characters('')).toBe(0)
  })
})

describe('what the browser checks before it sends a new password', () => {
  it('sends a form whose three fields are filled, long enough and the same', () => {
    expect(checkPassword(fields(), RULES)).toBeNull()
    expect(checkPassword(fields({ new: 'x'.repeat(15), again: 'x'.repeat(15) }), RULES)).toBeNull()
  })

  it('says a field is empty first, and puts focus in the first empty one', () => {
    expect(said(checkPassword(fields({ again: '' }), RULES))).toEqual({
      failed: 'The password wasn’t changed.',
      fact: ['A field is empty. Fill in all three, then change the password.'],
      clear: [],
      focus: 'again',
    })
    expect(checkPassword(fields({ current: '', new: 'short' }), RULES)?.focus).toBe('current')
  })

  it('says how many characters a short password has, and empties both new fields', () => {
    expect(said(checkPassword(fields({ new: 'nine char', again: 'nine char' }), RULES))).toEqual({
      failed: 'The password wasn’t changed.',
      fact: ['The new password has 9 characters. It needs at least 15.'],
      clear: ['new', 'again'],
      focus: 'new',
    })
  })

  it('counts by characters, not by String.length', () => {
    const emoji = '🔑'.repeat(14)
    expect(emoji.length).toBe(28)
    expect(checkPassword(fields({ new: emoji, again: emoji }), RULES)?.copy.items).toEqual([
      'The new password has 14 characters. It needs at least 15.',
    ])
  })

  it('says a password past the maximum is too long', () => {
    const long = 'x'.repeat(1030)
    expect(checkPassword(fields({ new: long, again: long }), RULES)?.copy.items).toEqual([
      'The new password has 1030 characters. It can have at most 1024.',
    ])
  })

  it('says the two new passwords differ, after the length', () => {
    expect(said(checkPassword(fields({ again: `${GOOD}!` }), RULES))).toEqual({
      failed: 'The password wasn’t changed.',
      fact: ['The two new passwords aren’t the same. Type the new password in both fields again.'],
      clear: ['new', 'again'],
      focus: 'new',
    })
    expect(checkPassword(fields({ new: 'short', again: 'other' }), RULES)?.copy.items[0]).toContain(
      'It needs at least 15.',
    )
  })

  it('takes the server’s figures, not its own', () => {
    expect(
      checkPassword(fields({ new: 'x'.repeat(16), again: 'x'.repeat(16) }), {
        min_characters: 20,
        max_characters: 1024,
      })?.copy.items,
    ).toEqual(['The new password has 16 characters. It needs at least 20.'])
  })
})

describe('what a refusal from the server says', () => {
  const refusal = (code: string, status = 422) => new ApiError(status, code, 'Refused.', 'Do this.')

  it('empties the current password and puts focus there when it is wrong', () => {
    expect(said(passwordRefused(refusal('current_password_wrong', 401), fields(), RULES))).toEqual({
      failed: 'The password wasn’t changed.',
      fact: ['The current password is wrong. Type it again, then change the password.'],
      clear: ['current'],
      focus: 'current',
    })
  })

  it('says what the browser would have said for the checks it shares with the server', () => {
    const short = fields({ new: 'nine char', again: 'nine char' })
    expect(passwordRefused(refusal('password_too_short'), short, RULES).copy.items).toEqual([
      'The new password has 9 characters. It needs at least 15.',
    ])
    expect(passwordRefused(refusal('passwords_differ'), fields(), RULES).focus).toBe('new')
    expect(passwordRefused(refusal('password_empty'), fields(), RULES).copy.items).toEqual([
      'A field is empty. Fill in all three, then change the password.',
    ])
  })

  it('does not know whether a change the server never answered went through', () => {
    for (const code of ['timeout', 'unreachable']) {
      const problem = passwordRefused(new ApiError(0, code, 'Silent.'), fields(), RULES)
      expect(problem.copy).toEqual(copy.errors.passwordUnknown)
      expect(problem.clear).toEqual([])
      expect(problem.focus).toBeNull()
    }
    expect(copy.errors.passwordUnknown).toEqual({
      failed: 'It isn’t known whether the password changed.',
      items: ['The server didn’t answer.'],
      closing:
        'Check that image-roll is running on the server. Then log in elsewhere with the new password to see whether it took.',
    })
  })

  it('gives any other refusal in the server’s own words', () => {
    const problem = passwordRefused(refusal('dataset_not_ready', 503), fields(), RULES)
    expect(problem.copy).toEqual({
      failed: 'The password wasn’t changed.',
      items: ['The password that logs in is as it was.'],
      reason: 'Refused. Do this.',
    })
  })
})

describe('the account’s words', () => {
  it('says what changing the password did, as a heading and a list', () => {
    expect(copy.account.changed).toEqual({
      heading: 'Password changed.',
      items: [
        'This browser stays logged in.',
        'Every other browser and device is logged out.',
        'Each of them logs in again with the new password.',
      ],
    })
  })

  it('says a held change as the login screen says a held login', () => {
    expect(copy.errors.passwordPaused(5, true)).toEqual({
      failed: 'The password change is paused.',
      items: [
        'The current password is wrong.',
        'After 5 failed logins in a row, the server makes the next one wait.',
      ],
      closing: 'Type it again when the time is up.',
    })
    expect(copy.errors.passwordPaused(5, false).items[0]).toBe('This change wasn’t checked.')
  })
})
