// #8: a video's tag reads its container and its resolution class, "MOV 4K", as the VideoTile
// spec draws it, and its tile shows the poster with the play disc over it.
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import ShotTile from '@/components/ShotTile.vue'
import { formatTagOf, resolutionClass } from '@/lib/shot'

import { shot, video } from './fixtures'

beforeEach(() => setActivePinia(createPinia()))

describe('resolutionClass', () => {
  it.each([
    [3840, 2160, '4K'],
    [2160, 3840, '4K'], // a phone's portrait clip
    [4096, 2160, '4K'],
    [5120, 2880, '5K'],
    [6240, 4160, '6K'],
    [7680, 4320, '8K'],
    [2560, 1440, '1440p'],
    [1920, 1080, '1080p'],
    [1080, 1920, '1080p'],
    [1280, 720, '720p'],
    [640, 360, '360p'],
  ])('reads %i by %i as %s', (width, height, expected) => {
    expect(resolutionClass({ width, height })).toBe(expected)
  })

  it('reads nothing without a resolution', () => {
    expect(resolutionClass(null)).toBeNull()
  })
})

describe('formatTagOf', () => {
  it('joins a video’s container and its resolution class', () => {
    expect(formatTagOf(video(1, { resolution: { width: 3840, height: 2160 } }))).toBe('MOV 4K')
    expect(formatTagOf(video(1, { resolution: { width: 1920, height: 1080 } }))).toBe('MOV 1080p')
  })

  it('is the container alone when the video’s size is unknown', () => {
    expect(formatTagOf(video(1, { resolution: null }))).toBe('MOV')
  })

  it('is the format label of every other shape', () => {
    expect(formatTagOf(shot(1))).toBe('RAW+JPG')
    const live = shot(2, {
      shape: 'live_photo',
      format_label: 'JPG+MOV',
      resolution: { width: 1920, height: 1080 },
    })
    expect(formatTagOf(live)).toBe('JPG+MOV')
  })
})

describe('a video’s tile', () => {
  const poster = video(9, {
    resolution: { width: 3840, height: 2160 },
    thumb_url: '/api/shots/9/preview?size=thumb',
  })

  it('tags it "MOV 4K" at the bottom left and its length at the bottom right', () => {
    const wrapper = mount(ShotTile, { props: { shot: poster, ranked: 0, focused: false } })
    const tags = wrapper.findAll('[data-part="tag"]').map((tag) => tag.text())
    expect(tags).toEqual(['MOV 4K', '0:42'])
  })

  it('draws the poster with the play disc over it and no "No preview"', () => {
    const wrapper = mount(ShotTile, { props: { shot: poster, ranked: 0, focused: false } })
    expect(wrapper.get('img').attributes('src')).toBe('/api/shots/9/preview?size=thumb')
    expect(wrapper.findAll('[data-part="play"]')).toHaveLength(1)
    expect(wrapper.find('[data-part="no-photo"]').exists()).toBe(false)
  })
})
