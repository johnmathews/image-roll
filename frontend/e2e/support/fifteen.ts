/**
 * A made-up preset check of 15 photos a preset, as a real shoot has. The demo has 6, which fit in
 * one row on a desktop. The names and results are made up, and every picture is one of the demo's.
 */
import type { Page } from '@playwright/test'

import type {
  Preset,
  PresetCheck,
  PresetLook,
  PresetPhoto,
  PresetState,
} from '../../src/api/types.ts'

const FILES = [4103, 4108, 4112, 4116, 4121, 4127, 4131, 4134, 4139, 4142, 4146, 4150, 4155, 4158]
  .concat(4163)
  .map((n) => `DSCF${n}`)

type How = PresetState | 'badly'

/** The five states of the mockup 261225-preset-verdict, by preset. What is not named passes. */
const PRESETS: { name: string | null; how: Record<string, How>; waits?: number }[] = [
  { name: null, how: { DSCF4139: 'fails', DSCF4155: 'fails' } },
  { name: 'Clean sky', how: { DSCF4139: 'fails', DSCF4146: 'not_judged' } },
  {
    name: 'Faded green',
    how: {
      DSCF4103: 'fails',
      DSCF4108: 'fails',
      DSCF4142: 'fails',
      DSCF4155: 'fails',
      DSCF4163: 'fails',
    },
  },
  { name: 'Low lamp', how: { DSCF4108: 'fails' }, waits: 6 },
  { name: 'Soft mono', how: { DSCF4121: 'badly' } },
  { name: 'Warm evening', how: { DSCF4142: 'fails', DSCF4155: 'fails' } },
]

const PLAIN: PresetLook = {
  shadows: 0,
  midtone_contrast: 0,
  highlights: 0,
  darkest: null,
  lightest: null,
  points: [],
  black_point: 0,
  white_point: 0,
}

/** `looks` are saved ones, by the made-up preset's id. */
export function fifteen(check: PresetCheck, looks: Record<string, PresetLook> = {}): PresetCheck {
  const of = (state: How): PresetPhoto[] =>
    check.presets
      .flatMap((preset) => preset.photos)
      .filter((photo) => (photo.badly ? 'badly' : photo.state) === state)
  const found = { passes: of('passes'), fails: of('fails'), badly: of('badly') }
  const photo = (name: string, how: How, at: number): PresetPhoto => {
    const none = { name, badly: false, reason: null, hint: null, result: null }
    if (how === 'not_judged') {
      const reason = 'The two pictures show the same thing and don’t line up.'
      return { ...none, state: how, reason }
    }
    if (how !== 'passes' && how !== 'fails' && how !== 'badly') return { ...none, state: how }
    const like = found[how]
    return { ...like[at % like.length]!, name }
  }
  const presets = PRESETS.map(({ name, how, waits = 0 }, index): Preset => {
    const photos = FILES.map((file, at) =>
      photo(file, at >= FILES.length - waits ? 'waiting' : (how[file] ?? 'passes'), at + index),
    )
    const out = photos.filter((each) => !['passes', 'waiting'].includes(each.state)).length
    const bad = photos.some((each) => each.badly)
    const verdict = bad || out > 3 ? 'fails' : waits > 0 ? null : 'passes'
    return {
      id: `made-up-${index}`,
      name,
      state: verdict ?? 'waiting',
      verdict,
      count: photos.length,
      not_passing: out,
      may_fail: 3,
      unjudged: photos.filter((each) => each.result === null).length,
      remarks: name === 'Warm evening' ? ['Warm evening uses Clarity, which no LUT can hold.'] : [],
      reason: null,
      hint: null,
      look: name === null ? null : { ...PLAIN, ...looks[`made-up-${index}`] },
      photos,
    }
  })
  return { ...check, presets }
}

/**
 * Answers the page's question with {@link fifteen}, and with `more` changed in it. A preset's
 * look is kept here, for the server knows no made-up preset. The object it returns holds
 * each, by the preset's id: `made-up-0` and on.
 */
export async function answerFifteen(
  page: Page,
  more: Partial<PresetCheck> = {},
  looks: Record<string, PresetLook> = {},
): Promise<Record<string, PresetLook>> {
  await page.route('**/api/presets', async (route) => {
    const check = (await (await route.fetch()).json()) as PresetCheck
    await route.fulfill({ json: { ...fifteen(check, looks), ...more } })
  })
  await page.route('**/api/presets/made-up-*/look', async (route) => {
    const id = new URL(route.request().url()).pathname.split('/').at(-2)!
    looks[id] = route.request().postDataJSON() as PresetLook
    await route.fulfill({ json: looks[id] })
  })
  return looks
}
