// W29: the card copy's band in each state, and the store that polls the server and counts the
// time left down between polls.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '@/api/client'
import type { ProgressRun } from '@/api/types'
import CardProgress from '@/components/CardProgress.vue'
import { type CardView, cardView } from '@/lib/card'
import { DISMISSED_KEY, POLL_MS, useProgressStore } from '@/stores/progress'

import { analysisRun, ingestRun } from './fixtures'

const ROLL = '2026-12-13_x100vi_01'

function band(view: CardView | null, props: Record<string, unknown> = {}) {
  return mount(CardProgress, {
    props: {
      view,
      secondsLeft: view && 'eta' in view ? view.eta : null,
      stalledMinutes: 3,
      ...props,
    },
  })
}

const viewOf = (...runs: ProgressRun[]): CardView => {
  const view = cardView(runs)
  if (view === null) throw new Error('these runs make no band')
  return view
}

const finished = (overrides: Partial<ProgressRun> = {}): ProgressRun =>
  ingestRun({
    run_id: 'ingest-1',
    phase: 'finished',
    roll: ROLL,
    ended_at: '2026-12-13T10:00:00+00:00',
    card_removable: true,
    eta_seconds: null,
    ...overrides,
  })

describe('the band', () => {
  it('draws nothing but its status line with no card copy', () => {
    const wrapper = band(null)
    expect(wrapper.find('#card-progress').exists()).toBe(false)
    expect(wrapper.get('[data-part="card-status"]').attributes('role')).toBe('status')
    expect(wrapper.get('[data-part="card-status"]').text()).toBe('')
  })

  it('shows the copy: the step, the time until the card is free, the bar and the figures', () => {
    const wrapper = band(viewOf(ingestRun()))
    const section = wrapper.get('#card-progress')
    expect(section.element.tagName).toBe('SECTION')
    expect(section.attributes('aria-label')).toBe('Card copy')
    expect(section.attributes('data-state')).toBe('copying')
    expect(section.classes()).toContain('bg-notice')
    expect(wrapper.get('[data-part="card-step"]').text()).toBe('Copying the card')
    expect(wrapper.get('[data-part="card-left"]').text()).toBe(
      'The card can be removed in about 22 minutes',
    )
    expect(wrapper.get('[data-part="card-figures"]').text()).toBe(
      '81 of 1,844 files · 4.8 of 109 GB · 85 MB/s',
    )
    const bar = wrapper.get('[role="progressbar"]')
    expect(bar.attributes('aria-label')).toBe('Card copy')
    expect(bar.attributes('aria-valuenow')).toBe('4')
    expect(bar.attributes('aria-valuemin')).toBe('0')
    expect(bar.attributes('aria-valuemax')).toBe('100')
  })

  it('never says that a card mounted by hand can be removed, and gives the copy’s time left', () => {
    const phases = [
      { phase: 'copying' },
      { phase: 'reading_metadata', bytes_done: null, bytes_total: null },
      { phase: 'saving', files_done: null, files_total: null },
    ]
    for (const phase of phases) {
      const run = ingestRun({ source_path: '/mnt/card', card_unmounts: false, ...phase })
      const wrapper = band(viewOf(run))
      expect(wrapper.get('[data-part="card-left"]').text()).toBe('About 22 minutes left')
      expect(wrapper.text()).not.toContain('removed')
    }
  })

  it('promises nothing about the card when the server does not say who unmounts it', () => {
    const older: Partial<ProgressRun> = ingestRun()
    delete older.card_unmounts
    const wrapper = band(viewOf(older as ProgressRun))
    expect(wrapper.get('[data-part="card-left"]').text()).toBe('About 22 minutes left')
  })

  it('tells a screen reader the step once, and never the time left', () => {
    const wrapper = band(viewOf(ingestRun()))
    const status = wrapper.get('[data-part="card-status"]').text()
    expect(status).toBe('Copying the card')
    expect(status).not.toContain('minute')
    expect(wrapper.get('[data-part="card-left"]').attributes('role')).toBeUndefined()
  })

  it('says it is measuring the speed until the server has one', () => {
    const run = ingestRun({ bytes_per_second: null, eta_seconds: null })
    const wrapper = band(viewOf(run))
    expect(wrapper.get('[data-part="card-left"]').text()).toBe('Measuring the speed')
    expect(wrapper.get('[data-part="card-figures"]').text()).toBe(
      '81 of 1,844 files · 4.8 of 109 GB',
    )
  })

  it('shows the check, the grouping and the saving in the mockup’s words', () => {
    const checking = ingestRun({ phase: 'checksumming', files_done: 46, files_total: 120 })
    expect(band(viewOf(checking)).get('[data-part="card-step"]').text()).toBe(
      'Checking for files already in a roll',
    )
    expect(band(viewOf(checking)).get('[data-part="card-figures"]').text()).toBe('46 of 120 files')
    const grouping = ingestRun({ phase: 'reading_metadata', files_done: 1120 })
    expect(band(viewOf(grouping)).get('[data-part="card-step"]').text()).toBe(
      'Grouping the files into shots',
    )
    const saving = ingestRun({ phase: 'saving', eta_seconds: 4 })
    const saved = band(viewOf(saving))
    expect(saved.get('[data-part="card-step"]').text()).toBe('Saving the roll')
    expect(saved.get('[data-part="card-left"]').text()).toBe(
      'The card can be removed in under a minute',
    )
    expect(saved.find('[data-part="card-figures"]').exists()).toBe(false)
    expect(saved.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('100')
  })

  it('says the card can be removed while the analysis runs, with its own time left', () => {
    const analysis = analysisRun({ roll: ROLL })
    const wrapper = band(viewOf(finished(), analysis))
    expect(wrapper.get('#card-progress').attributes('data-state')).toBe('analysing')
    expect(wrapper.text()).toContain('The card can be removed.')
    expect(wrapper.text()).toContain('Don’t format it until the roll is in Immich.')
    expect(wrapper.get('[data-part="card-figures"]').text()).toBe(
      `Analysing 412 of 936 shots of ${ROLL}`,
    )
    expect(wrapper.get('[data-part="card-left"]').text()).toBe('About 6 minutes left')
    expect(wrapper.get('[role="progressbar"]').attributes('aria-label')).toBe('Analysis')
    expect(wrapper.get('[data-part="card-status"]').text()).toBe(
      'The card can be removed. Don’t format it until the roll is in Immich.',
    )
  })

  it('offers Open roll and Dismiss message once the roll is ready', async () => {
    const done = analysisRun({ roll: ROLL, phase: 'finished', ended_at: '2026-12-13T10:20:00Z' })
    const view = viewOf(finished(), done)
    const wrapper = band(view, { shots: 936 })
    expect(wrapper.get('#card-progress').attributes('data-state')).toBe('ready')
    expect(wrapper.get('[data-part="card-step"]').text()).toBe(`${ROLL} is ready for review.`)
    // A heading, then the facts as a list with on-notice bullets, then what not to do yet.
    const list = wrapper.get('ul[data-part="facts"]')
    expect(list.findAll('li').map((item) => item.text())).toEqual([
      'It holds 936 shots.',
      'The card can be removed.',
    ])
    expect(list.findAll('li')[0]!.classes()).toContain('before:text-on-notice')
    expect(wrapper.get('[data-part="closing"]').text()).toBe(
      'Don’t format it until the roll is in Immich.',
    )
    expect(wrapper.get('[data-part="card-status"]').text()).toBe(`${ROLL} is ready for review.`)
    const [open, dismiss] = wrapper.findAll('button')
    expect(open!.text()).toBe('Open roll')
    expect(open!.classes()).toContain('hover:bg-on-notice')
    expect(dismiss!.text()).toBe('Dismiss message')
    await open!.trigger('click')
    await dismiss!.trigger('click')
    expect(wrapper.emitted('open')).toEqual([[ROLL, 'ingest-1']])
    expect(wrapper.emitted('dismiss')).toEqual([['ingest-1']])
  })

  it('says the roll is saved before its analysis starts, and that nothing new made no roll', () => {
    const saved = band(viewOf(finished({ card_removable: false })))
    expect(saved.get('[data-part="card-step"]').text()).toBe(`${ROLL} is saved.`)
    expect(saved.text()).toContain('The analysis starts next.')
    expect(saved.text()).not.toContain('can be removed')
    const none = band(viewOf(finished({ roll: null })))
    expect(none.get('[data-part="card-step"]').text()).toBe('The card holds no new files.')
    expect(none.findAll('[data-part="facts"] > li').map((item) => item.text())).toEqual([
      'No roll was made.',
      'The card can be removed.',
    ])
  })

  it('says a stalled copy has made no progress, what is safe, and how to see why', () => {
    const wrapper = band(viewOf(ingestRun({ stalled: true, eta_seconds: null })), {
      stalledMinutes: 3,
    })
    const section = wrapper.get('#card-progress')
    expect(section.attributes('data-stalled')).toBe('true')
    expect(section.classes()).toContain('bg-notice')
    expect(wrapper.get('[data-part="card-left"]').text()).toBe('No progress for 3 minutes')
    const stalled = wrapper.get('[data-part="card-stalled"]')
    expect(stalled.findAll('[data-part="facts"] > li').map((item) => item.text())).toEqual([
      'The card reader may have stopped answering.',
      'Nothing on the card changed.',
    ])
    expect(stalled.get('[data-part="closing"]').text()).toBe(
      "To see why, on the server run: journalctl -u 'image-roll-ingest@*' -n 20",
    )
    expect(stalled.get('[data-part="closing"] code').text()).toBe(
      "journalctl -u 'image-roll-ingest@*' -n 20",
    )
    expect(wrapper.get('[data-part="card-status"]').text()).toBe(
      'Copying the card. The card reader may have stopped answering. Nothing on the card changed.',
    )
  })

  it('turns a failure into the usual error panel, with the server’s words and Dismiss', async () => {
    const error = {
      message: 'Couldn’t read DSCF4127.RAF: Input/output error.',
      hint: 'Run the ingest again.',
      phase: 'copying',
    }
    const run = ingestRun({ phase: 'failed', ended_at: '2026-12-13T10:00:00Z', error })
    const wrapper = band(viewOf(run))
    const section = wrapper.get('#card-progress')
    expect(section.attributes('data-state')).toBe('failed')
    expect(section.classes()).toContain('bg-panel')
    expect(section.classes()).not.toContain('bg-notice')
    const panel = wrapper.get('[data-part="error"]')
    expect(panel.attributes('role')).toBe('alert')
    expect(panel.text()).toContain('The card wasn’t copied.')
    expect(panel.text()).toContain('Nothing on the card changed.')
    expect(panel.text()).not.toContain('can be removed')
    expect(panel.text()).toContain(error.message)
    expect(panel.text()).toContain(error.hint)
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('dismiss')).toEqual([[run.run_id]])
  })
})

describe('the progress store', () => {
  let answers: (ProgressRun[] | Error)[]
  let asked: number

  beforeEach(() => {
    setActivePinia(createPinia())
    sessionStorage.clear()
    vi.useFakeTimers({
      toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date', 'performance'],
    })
    answers = []
    asked = 0
    vi.spyOn(api, 'getProgress').mockImplementation(async () => {
      asked += 1
      const next = answers.length > 1 ? answers.shift()! : answers[0]!
      if (next instanceof Error) throw next
      return next
    })
  })
  afterEach(() => {
    useProgressStore().stop()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('asks at once, every 3 seconds while a run is under way, every 15 seconds without one', async () => {
    answers = [[ingestRun()], [], []]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    expect(asked).toBe(1)
    expect(progress.view?.state).toBe('step')
    await vi.advanceTimersByTimeAsync(POLL_MS.active - 1)
    expect(asked).toBe(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(asked).toBe(2)
    expect(progress.view).toBeNull()
    await vi.advanceTimersByTimeAsync(POLL_MS.active)
    expect(asked).toBe(2)
    await vi.advanceTimersByTimeAsync(POLL_MS.idle - POLL_MS.active)
    expect(asked).toBe(3)
    expect(POLL_MS).toEqual({ active: 3000, idle: 15000 })
  })

  it('counts the time left down each second, and each poll replaces the count', async () => {
    answers = [[ingestRun({ eta_seconds: 125 })], [ingestRun({ eta_seconds: 200 })]]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    expect(progress.secondsLeft).toBe(125)
    await vi.advanceTimersByTimeAsync(1000)
    expect(progress.secondsLeft).toBe(124)
    await vi.advanceTimersByTimeAsync(1000)
    expect(progress.secondsLeft).toBe(123)
    await vi.advanceTimersByTimeAsync(1000)
    expect(progress.secondsLeft).toBe(200)
    await vi.advanceTimersByTimeAsync(1000)
    expect(progress.secondsLeft).toBe(199)
  })

  it('never counts below zero, and has no count without a speed', async () => {
    answers = [[ingestRun({ eta_seconds: 1 })]]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    await vi.advanceTimersByTimeAsync(2500)
    expect(progress.secondsLeft).toBe(0)
    answers = [[ingestRun({ eta_seconds: null })]]
    await vi.advanceTimersByTimeAsync(POLL_MS.active)
    expect(progress.secondsLeft).toBeNull()
  })

  it('keeps the band and the pace when a poll fails', async () => {
    answers = [[ingestRun({ eta_seconds: 125 })], new ApiError(0, 'unreachable', 'gone')]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    await vi.advanceTimersByTimeAsync(POLL_MS.active)
    expect(asked).toBe(2)
    expect(progress.view?.state).toBe('step')
    expect(progress.secondsLeft).toBe(122)
    await vi.advanceTimersByTimeAsync(POLL_MS.active)
    expect(asked).toBe(3)
  })

  it('stops asking when stopped', async () => {
    answers = [[ingestRun()]]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    progress.stop()
    await vi.advanceTimersByTimeAsync(POLL_MS.idle * 2)
    expect(asked).toBe(1)
  })

  it('counts a stall’s minutes from the record’s last change, never below 1', async () => {
    vi.setSystemTime(new Date('2026-12-13T10:03:30Z'))
    answers = [[ingestRun({ stalled: true, updated_at: '2026-12-13T10:00:00+00:00' })]]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    expect(progress.stalledMinutes).toBe(3)
    vi.setSystemTime(new Date('2026-12-13T09:00:00Z'))
    await vi.advanceTimersByTimeAsync(1000)
    expect(progress.stalledMinutes).toBe(1)
  })

  it('hides a dismissed copy, and remembers it for the tab’s session', async () => {
    const error = { message: 'No.', hint: null, phase: 'copying' }
    answers = [[ingestRun({ run_id: 'gone', phase: 'failed', ended_at: 'x', error })]]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    expect(progress.view?.state).toBe('failed')
    progress.dismiss('gone')
    expect(progress.view).toBeNull()
    expect(JSON.parse(sessionStorage.getItem(DISMISSED_KEY)!)).toEqual(['gone'])
    setActivePinia(createPinia())
    const again = useProgressStore()
    again.start()
    await flushPromises()
    expect(again.view).toBeNull()
    again.stop()
  })

  it('gives the roll list the figures of a running analysis', async () => {
    answers = [[finished(), analysisRun({ roll: ROLL })]]
    const progress = useProgressStore()
    progress.start()
    await flushPromises()
    expect(progress.analysing).toEqual({ [ROLL]: { done: 412, total: 936 } })
  })
})
