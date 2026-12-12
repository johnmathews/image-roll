// W14: a click or a tap on the focused shot opens it, the phone's bar offers "Open shot", and
// the tab has an icon.
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import PhoneActionBar from '@/components/PhoneActionBar.vue'
import ShotTile from '@/components/ShotTile.vue'

import { shot, video } from './fixtures'

const FRONTEND = join(dirname(fileURLToPath(import.meta.url)), '..', '..')

describe('a click or a tap on a shot', () => {
  const tile = (focused: boolean) =>
    mount(ShotTile, { props: { shot: shot(7), ranked: 3, focused } })
  const press = (wrapper: ReturnType<typeof tile>, event: 'click' | 'dblclick') =>
    wrapper.get('article').trigger(event)

  it('gives focus to a shot that does not have it, and opens nothing', async () => {
    const wrapper = tile(false)
    await press(wrapper, 'click')
    expect(wrapper.emitted('pick')).toEqual([[7]])
    expect(wrapper.emitted('open')).toBeUndefined()
  })

  it('opens the shot that has focus', async () => {
    const wrapper = tile(true)
    await press(wrapper, 'click')
    expect(wrapper.emitted('open')).toEqual([[7]])
    expect(wrapper.emitted('pick')).toBeUndefined()
  })

  it('gives a double click no meaning of its own', async () => {
    const wrapper = tile(false)
    await press(wrapper, 'dblclick')
    expect(wrapper.emitted('open')).toBeUndefined()
  })
})

describe('a shot with no preview', () => {
  it('draws a video’s play disc and its words as one stack, so neither covers the other', () => {
    const wrapper = mount(ShotTile, { props: { shot: video(9), ranked: 0, focused: false } })
    const stack = wrapper.get('[data-part="no-photo"]')
    expect(stack.find('[data-part="play"]').exists()).toBe(true)
    expect(stack.text()).toBe('No preview')
    expect(wrapper.findAll('[data-part="play"]')).toHaveLength(1)
  })

  it('keeps the disc in the middle of a video that has a poster', () => {
    const poster = video(9, { thumb_url: '/api/shots/9/preview?size=thumb' })
    const wrapper = mount(ShotTile, { props: { shot: poster, ranked: 0, focused: false } })
    expect(wrapper.find('[data-part="no-photo"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-part="play"]')).toHaveLength(1)
  })

  it('sets the words on a patch of canvas, over the cross of a rejected shot', () => {
    const rejected = shot(4, { decision: 'reject', thumb_url: null })
    const wrapper = mount(ShotTile, { props: { shot: rejected, ranked: 0, focused: false } })
    const stack = wrapper.get('[data-part="no-photo"]')
    expect(stack.classes()).toContain('z-10')
    expect(stack.get('[data-part="no-preview-words"]').classes()).toContain('bg-canvas')
  })
})

describe('the phone’s bar', () => {
  // Edit shot carries its hidden description ("Edit is coming."): only its label is read here.
  const labels = (props: { deciding: boolean; canOpen?: boolean }): string[] =>
    mount(PhoneActionBar, { props })
      .findAll('button')
      .map((button) => {
        const copyOf = button.element.cloneNode(true) as HTMLElement
        copyOf.querySelector('.sr-only')?.remove()
        return (copyOf.textContent ?? '').trim()
      })

  it('has Keep shot, Reject shot, Open shot and Edit shot under the contact sheet', () => {
    expect(labels({ deciding: true, canOpen: true })).toEqual([
      'Keep shot',
      'Reject shot',
      'Open shot',
      'Edit shot',
    ])
  })

  it('has Keep shot, Reject shot and Edit shot under the shot detail view', () => {
    expect(labels({ deciding: true })).toEqual(['Keep shot', 'Reject shot', 'Edit shot'])
  })

  it('keeps Open shot alone on a roll that takes no decision', () => {
    expect(labels({ deciding: false, canOpen: true })).toEqual(['Open shot'])
  })

  it('says which button was pressed', async () => {
    const wrapper = mount(PhoneActionBar, { props: { deciding: true, canOpen: true } })
    // Edit shot is left out: its press goes to the toast, which needs the store.
    const real = wrapper.findAll('button').filter((b) => b.attributes('aria-disabled') !== 'true')
    for (const button of real) await button.trigger('click')
    expect(Object.keys(wrapper.emitted())).toEqual(
      expect.arrayContaining(['keep', 'reject', 'open']),
    )
    expect(wrapper.emitted('open')).toHaveLength(1)
  })
})

describe('the tab icon', () => {
  it('is the design system’s, byte for byte', () => {
    const served = readFileSync(join(FRONTEND, 'public', 'favicon.svg'), 'utf8')
    const source = readFileSync(
      join(FRONTEND, '..', 'brand', 'design-system', 'project', 'assets', 'Icons', 'tab-icon.svg'),
      'utf8',
    )
    expect(served).toBe(source)
  })

  it('is named by the page, so no browser asks for a favicon.ico that is not there', () => {
    const page = readFileSync(join(FRONTEND, 'index.html'), 'utf8')
    expect(page).toMatch(/<link rel="icon" href="\/favicon\.svg" type="image\/svg\+xml" \/>/)
  })
})
