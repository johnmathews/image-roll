import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import AppButton from '@/components/AppButton.vue'

function keydown(key: string, repeat: boolean): KeyboardEvent {
  return new KeyboardEvent('keydown', { key, repeat, bubbles: true, cancelable: true })
}

describe('the button', () => {
  // A browser clicks a focused button again for every repeat of a held ⏎. One press is one
  // action: a held ⏎ on Retry undo would undo every action.
  it('is pressed once by a held ⏎', () => {
    const button = mount(AppButton, { slots: { default: 'Retry undo' } }).element

    const first = keydown('Enter', false)
    button.dispatchEvent(first)
    const repeat = keydown('Enter', true)
    button.dispatchEvent(repeat)

    expect(first.defaultPrevented).toBe(false)
    expect(repeat.defaultPrevented).toBe(true)
  })

  it('leaves every other held key alone', () => {
    const button = mount(AppButton, { slots: { default: 'Retry undo' } }).element

    const tab = keydown('Tab', true)
    button.dispatchEvent(tab)

    expect(tab.defaultPrevented).toBe(false)
  })
})
