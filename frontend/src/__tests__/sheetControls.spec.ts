// How the contact sheet shows (docs/frontend.md §5.2; brand-design.md §10, calls 176 to 192): the photo
// size and the rows this browser keeps, their buttons in the header, and the tooltip of Suggestions.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import SheetControls from '@/components/SheetControls.vue'
import {
  PHOTO_SIZES,
  readSheetLayout,
  ROWS_KEY,
  SIZE_KEY,
  useSheetLayout,
} from '@/composables/sheetLayout'
import * as copy from '@/lib/copy'

const layout = useSheetLayout()
const mounted: VueWrapper[] = []

beforeEach(() => {
  localStorage.clear()
  readSheetLayout()
})
afterEach(() => {
  for (const each of mounted.splice(0)) each.unmount()
  vi.restoreAllMocks()
  vi.useRealTimers()
  document.body.innerHTML = ''
})

function controls(props: Partial<InstanceType<typeof SheetControls>['$props']> = {}) {
  const wrapper = mount(SheetControls, {
    props: { keptOnly: false, approving: false, suggestions: false, ...props },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  return wrapper
}

describe('the photo size', () => {
  it('has six steps and starts at 220', () => {
    expect(PHOTO_SIZES).toEqual([150, 180, 220, 270, 330, 420])
    expect(layout.size.value).toBe(220)
  })
  it('goes one step at a time, stops at both ends, and is kept in this browser', () => {
    const seen = [layout.size.value]
    while (layout.canGrow.value) {
      layout.grow()
      seen.push(layout.size.value)
    }
    layout.grow()
    expect(seen).toEqual([220, 270, 330, 420])
    expect(localStorage.getItem(SIZE_KEY)).toBe('420')
    while (layout.canShrink.value) layout.shrink()
    layout.shrink()
    expect(layout.size.value).toBe(150)
    layout.grow()
    readSheetLayout()
    expect(layout.size.value).toBe(180)
  })
  it.each(['', '0', '221', 'big', '1e9', '-150'])('takes %j in the storage as nothing', (value) => {
    localStorage.setItem(SIZE_KEY, value)
    readSheetLayout()
    expect(layout.size.value).toBe(220)
  })
  it('works with the storage off, for as long as the page is open', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError')
    })
    layout.grow()
    expect(layout.size.value).toBe(270)
  })
})

describe('one group per row', () => {
  it('is on until it is switched off, and is kept in this browser', () => {
    expect(layout.rows.value).toBe(true)
    layout.toggleRows()
    expect(localStorage.getItem(ROWS_KEY)).toBe('off')
    readSheetLayout()
    expect(layout.rows.value).toBe(false)
    layout.toggleRows()
    readSheetLayout()
    expect(layout.rows.value).toBe(true)
  })
})

describe('the controls in the header', () => {
  const words = (wrapper: VueWrapper): string[] =>
    wrapper
      .findAll('button')
      .map((each) => each.attributes('aria-label') ?? each.text().replace(/\s+/g, ' '))

  it('come in the card’s order, each with its name', () => {
    const wrapper = controls()
    expect(wrapper.findAll('button').map((each) => each.attributes('id'))).toEqual([
      'photos-smaller',
      'photos-larger',
      'kept-only',
      'group-rows',
      'weights-toggle',
    ])
    expect(words(wrapper).slice(0, 2)).toEqual(['Smaller photos', 'Larger photos'])
    expect(wrapper.get('[role="group"]').attributes('aria-label')).toBe('Photo size')
    expect(wrapper.get('#weights-toggle').text()).toBe('Suggestions')
  })
  it('switch the size’s buttons off at its ends', async () => {
    const wrapper = controls()
    const off = (id: string): boolean => wrapper.get(id).attributes('disabled') !== undefined
    for (let press = 0; press < 5; press += 1) await wrapper.get('#photos-smaller').trigger('click')
    expect([off('#photos-smaller'), off('#photos-larger')]).toEqual([true, false])
    for (let press = 0; press < 9; press += 1) await wrapper.get('#photos-larger').trigger('click')
    expect([off('#photos-smaller'), off('#photos-larger')]).toEqual([false, true])
  })
  it('say what is on, and switch off what does nothing', async () => {
    const wrapper = controls()
    const rows = wrapper.get('#group-rows')
    expect(rows.attributes('aria-pressed')).toBe('true')
    await rows.trigger('click')
    expect(rows.attributes('aria-pressed')).toBe('false')
    await wrapper.setProps({ keptOnly: true })
    expect(wrapper.get('#kept-only').attributes('aria-pressed')).toBe('true')
    expect(rows.attributes('disabled')).toBeDefined()
    await wrapper.setProps({ keptOnly: false, approving: true })
    expect(wrapper.get('#kept-only').attributes('disabled')).toBeDefined()
    expect(rows.attributes('disabled')).toBeUndefined()
  })
  it('leave Suggestions out on a roll that has none', () => {
    expect(controls({ suggestions: null }).find('#weights-toggle').exists()).toBe(false)
  })
})

describe('the tooltip of Suggestions', () => {
  const tooltip = (): HTMLElement | null => document.querySelector('[data-part="tooltip"]')
  const escape = (): KeyboardEvent => {
    const event = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
    ;(document.activeElement ?? document.body).dispatchEvent(event)
    return event
  }

  it('describes the button while it is closed', () => {
    const button = controls().get('#weights-toggle')
    const id = button.attributes('aria-describedby')!
    expect(document.getElementById(id)!.textContent).toBe(copy.weights.about)
    expect(tooltip()).toBeNull()
  })
  it('waits half a second under a pointer, and closes as it leaves', async () => {
    vi.useFakeTimers()
    const button = controls().get('#weights-toggle')
    const move = (type: string, pointerType: string): void => {
      const event = new MouseEvent(type, { bubbles: true })
      Object.defineProperty(event, 'pointerType', { value: pointerType })
      button.element.dispatchEvent(event)
    }
    move('pointermove', 'touch')
    await vi.advanceTimersByTimeAsync(2000)
    expect(tooltip(), 'a finger opens nothing').toBeNull()
    move('pointermove', 'mouse')
    await vi.advanceTimersByTimeAsync(450)
    expect(tooltip()).toBeNull()
    await vi.advanceTimersByTimeAsync(100)
    expect(tooltip()!.textContent).toContain(copy.weights.about)
  })
  it('Esc closes the tooltip and nothing else, and the next Esc is the screen’s', async () => {
    const heard = vi.fn()
    window.addEventListener('keydown', heard)
    const button = controls().get('#weights-toggle').element as HTMLElement
    vi.spyOn(button, 'matches').mockImplementation(
      (selector) =>
        selector === ':focus-visible' || Element.prototype.matches.call(button, selector),
    )
    button.focus()
    await nextTick()
    await nextTick()
    expect(tooltip()).not.toBeNull()
    escape()
    await flushPromises()
    expect(tooltip()).toBeNull()
    expect(heard).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(button)
    escape()
    expect(heard).toHaveBeenCalledOnce()
    window.removeEventListener('keydown', heard)
  })
})
