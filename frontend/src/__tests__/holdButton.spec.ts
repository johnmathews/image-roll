// The button that acts while it is held (components/Button/README.md, "Acts while held").
import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import HoldButton from '@/components/HoldButton.vue'

const mounted: { unmount: () => void }[] = []
afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
})

function button(props: { disabled?: boolean } = {}) {
  const wrapper = mount(HoldButton, {
    attachTo: document.body,
    props: {
      ...props,
      held: false,
      'onUpdate:held': (held: boolean) => wrapper.setProps({ held }),
    },
    slots: { default: 'Hold to see without' },
  })
  mounted.push(wrapper)
  return wrapper
}
type Button = ReturnType<typeof button>
const held = (wrapper: Button): string | undefined => wrapper.attributes('aria-pressed')
const down = (wrapper: Button, button = 0) => wrapper.trigger('pointerdown', { button })
const fromWindow = async (name: string, init: KeyboardEventInit = {}): Promise<void> => {
  window.dispatchEvent(name.startsWith('key') ? new KeyboardEvent(name, init) : new Event(name))
  await nextTick()
}

describe('the button that acts while it is held', () => {
  it('acts from the press to the release, wherever the pointer is let go', async () => {
    const it = button()
    expect(held(it)).toBe('false')
    await down(it)
    expect(held(it)).toBe('true')
    await fromWindow('pointerup')
    expect(held(it)).toBe('false')
  })

  it.each(['pointercancel', 'blur'])('lets go on %s', async (name) => {
    const it = button()
    await down(it)
    await fromWindow(name)
    expect(held(it)).toBe('false')
  })

  it('acts while the space bar is down, and does not scroll or click', async () => {
    const it = button()
    const press = new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true })
    it.element.dispatchEvent(press)
    await nextTick()
    expect(press.defaultPrevented).toBe(true)
    expect(held(it)).toBe('true')
    await fromWindow('keyup', { key: 'a' })
    expect(held(it)).toBe('true')
    await fromWindow('keyup', { key: ' ' })
    expect(held(it)).toBe('false')
  })

  it('lets go when focus leaves it with the space bar down', async () => {
    const it = button()
    await it.trigger('keydown', { key: ' ' })
    await it.trigger('blur')
    expect(held(it)).toBe('false')
  })

  it('does nothing on Enter, on a right press and while it is off', async () => {
    const it = button()
    await it.trigger('keydown', { key: 'Enter' })
    await it.trigger('click')
    await down(it, 2)
    expect(held(it)).toBe('false')
    const off = button({ disabled: true })
    off.element.dispatchEvent(new Event('pointerdown'))
    await nextTick()
    expect(held(off)).toBe('false')
  })

  it('lets go when it turns off or goes away', async () => {
    const it = button()
    await down(it)
    await it.setProps({ disabled: true })
    expect(held(it)).toBe('false')
    const told: boolean[] = []
    const other = mount(HoldButton, {
      props: { held: true, 'onUpdate:held': (now: boolean) => told.push(now) },
    })
    other.unmount()
    expect(told).toEqual([false])
  })

  it('opens no menu for a long touch', async () => {
    const menu = new Event('contextmenu', { bubbles: true, cancelable: true })
    button().element.dispatchEvent(menu)
    expect(menu.defaultPrevented).toBe(true)
  })
})
