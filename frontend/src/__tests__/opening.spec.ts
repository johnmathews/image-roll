// W14: a click or a tap on the focused shot opens it, the phone's bar offers "Open shot", and
// the tab has an icon.
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import PhoneActionBar from '@/components/PhoneActionBar.vue'
import ShotTile from '@/components/ShotTile.vue'

import { shot, video } from './fixtures'

beforeEach(() => setActivePinia(createPinia()))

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

  it('sets the words on a patch of canvas, over the loop of a kept shot', () => {
    const kept = shot(4, { decision: 'keep', thumb_url: null })
    const wrapper = mount(ShotTile, { props: { shot: kept, ranked: 0, focused: false } })
    const stack = wrapper.get('[data-part="no-photo"]')
    expect(wrapper.find('svg.pencil').exists()).toBe(true)
    expect(stack.classes()).toContain('z-10')
    expect(stack.get('[data-part="no-preview-words"]').classes()).toContain('bg-canvas')
  })
})

describe('a shot’s mark and its place for a photo', () => {
  const tile = (props: Partial<InstanceType<typeof ShotTile>['$props']> = {}) =>
    mount(ShotTile, { props: { shot: shot(4), ranked: 0, focused: false, ...props } })

  it('draws the loop round a kept shot, a cross on a rejected one and no mark on one not viewed', () => {
    const kept = tile({ shot: shot(4, { decision: 'keep' }) })
    expect(kept.findAll('svg.pencil')).toHaveLength(1)
    expect(kept.get('svg.pencil').attributes('data-state')).toBe('keep')
    expect(tile().find('svg.pencil').exists()).toBe(false)
  })

  it('never dims a photo, whatever the decision and the suggestion', () => {
    const skip = shot(4, { analysis: { ...shot(4).analysis!, suggestion: 'skip' } })
    for (const each of [shot(4), shot(4, { decision: 'keep' }), skip]) {
      const classes = tile({ shot: each }).get('img').classes().join(' ')
      expect(classes).not.toMatch(/opacity|grayscale/)
    }
  })

  it('draws the loop and says Kept for a shot the approval kept while it was undecided', () => {
    const wrapper = tile({ shot: shot(4, { outcome: 'kept' }) })
    expect(wrapper.findAll('svg.pencil')).toHaveLength(1)
    expect(wrapper.get('[data-part="state"]').text()).toBe('Kept')
    expect(wrapper.get('[data-part="state"]').classes()).toContain('text-keep')
    expect(wrapper.get('article').attributes('aria-label')).toMatch(/, kept,/)
  })

  it('says Rejected for a shot the approval did not keep, with a cross while its photo still shows', () => {
    for (const outcome of ['not_kept', 'set_aside', 'deleted'] as const) {
      const wrapper = tile({
        shot: shot(4, { outcome }),
        setAside: outcome === 'set_aside',
        deleted: outcome === 'deleted',
      })
      const gone = outcome !== 'not_kept'
      expect(wrapper.find('svg.pencil[data-state="reject"]').exists(), outcome).toBe(!gone)
      expect(wrapper.find('svg.pencil[data-state="keep"]').exists(), outcome).toBe(false)
      expect(wrapper.get('[data-part="state"]').text(), outcome).toBe('Rejected')
      expect(wrapper.get('[data-part="state"]').classes(), outcome).toContain('text-reject')
      expect(wrapper.get('article').attributes('aria-label'), outcome).toMatch(/, rejected,/)
    }
  })

  it('says Set aside where the photo was, for a shot whose files are set aside', () => {
    const wrapper = tile({
      shot: shot(4, { thumb_url: null, outcome: 'set_aside' }),
      setAside: true,
    })
    expect(wrapper.get('[data-part="state"]').text()).toBe('Rejected')
    expect(wrapper.get('[data-part="set-aside"]').text()).toBe('Set aside')
    expect(wrapper.get('article').attributes('aria-label')).toMatch(/, set aside/i)
    expect(wrapper.find('[data-part="deleted"]').exists()).toBe(false)
  })

  it('says Deleted where the photo was, for a shot whose files are deleted', () => {
    const wrapper = tile({ shot: shot(4, { thumb_url: null, outcome: 'deleted' }), deleted: true })
    expect(wrapper.get('[data-part="deleted"]').text()).toBe('Deleted')
    expect(wrapper.get('article').attributes('aria-label')).toMatch(/, deleted/i)
    expect(wrapper.find('[data-part="no-preview-words"]').exists()).toBe(false)
    expect(wrapper.find('[data-part="set-aside"]').exists()).toBe(false)
  })
})

describe('the phone’s bar', () => {
  const labels = (props: {
    deciding: boolean
    kept?: boolean
    canOpen?: boolean
    canEdit?: boolean
  }): string[] =>
    mount(PhoneActionBar, { props: { canEdit: true, ...props } })
      .findAll('button')
      .map((button) => button.text())

  it('has Keep shot, Open shot and Edit shot under the contact sheet', () => {
    expect(labels({ deciding: true, canOpen: true })).toEqual([
      'Keep shot',
      'Open shot',
      'Edit shot',
      'Turn photo',
      'Auto exposure',
    ])
  })

  it('has Keep shot and Edit shot under the shot detail view', () => {
    expect(labels({ deciding: true })).toEqual([
      'Keep shot',
      'Edit shot',
      'Turn photo',
      'Auto exposure',
    ])
  })

  it('has no second row and no Edit shot on a video', () => {
    expect(labels({ deciding: true, canEdit: false })).toEqual(['Keep shot'])
  })

  it('reads Clear keep in place of Keep shot when the focused shot is kept', () => {
    expect(labels({ deciding: true, kept: true, canOpen: true })).toEqual([
      'Clear keep',
      'Open shot',
      'Edit shot',
      'Turn photo',
      'Auto exposure',
    ])
    expect(labels({ deciding: true, kept: true })[0]).toBe('Clear keep')
  })

  it('keeps Open shot alone on a roll that takes no decision, kept shot or not', () => {
    expect(labels({ deciding: false, canOpen: true })).toEqual(['Open shot'])
    expect(labels({ deciding: false, kept: true, canOpen: true })).toEqual(['Open shot'])
  })

  it('keeps on an undecided shot and clears on a kept one, from the same button', async () => {
    const first = async (kept: boolean) => {
      const wrapper = mount(PhoneActionBar, { props: { deciding: true, kept, canOpen: true } })
      await wrapper.findAll('button')[0]!.trigger('click')
      return Object.keys(wrapper.emitted()).filter((name) => name !== 'click')
    }
    expect(await first(false)).toEqual(['keep'])
    expect(await first(true)).toEqual(['clear'])
  })

  it('says which button was pressed', async () => {
    const wrapper = mount(PhoneActionBar, {
      props: { deciding: true, canOpen: true, canEdit: true },
    })
    for (const button of wrapper.findAll('button')) await button.trigger('click')
    expect(Object.keys(wrapper.emitted()).filter((name) => name !== 'click')).toEqual([
      'keep',
      'open',
      'edit',
      'turn',
      'auto',
    ])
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
