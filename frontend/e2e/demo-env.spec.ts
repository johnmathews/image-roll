// The end-to-end servers and `npm run demo` must touch nothing but their own temporary dataset,
// whatever the shell they are started from has set.
import { existsSync } from 'node:fs'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { expect, test } from '@playwright/test'

import { demoEnv, imageRoll } from './support/demo.ts'

test('a demo command is given no IMAGE_ROLL_ variable from the shell: only its own dataset, the debug setting and no quiet hours', () => {
  const env = demoEnv('/tmp/demo-dataset', {
    PATH: '/usr/bin',
    HOME: '/home/someone',
    IMAGE_ROLL_PHOTOS_ROOT: '/mnt/photos',
    IMAGE_ROLL_CATALOGUE_DB: '/home/someone/catalogue.db',
    IMAGE_ROLL_IMMICH_SERVER: 'https://immich.example',
    IMAGE_ROLL_IMMICH_API_KEY: 'a-real-key',
    IMAGE_ROLL_NTFY_URL: 'https://ntfy.example/topic',
    IMAGE_ROLL_ALLOWED_HOSTS: '*',
    IMAGE_ROLL_REQUIRE_TOOLS: '1',
    IMAGE_ROLL_DEBUG: '0',
    IMAGE_ROLL_QUIET_HOURS: '00:00-09:00',
    IMAGE_ROLL_LOGIN_USER: 'someone',
    IMAGE_ROLL_LOGIN_PASSWORD_HASH: 'scrypt:a-real-hash',
    IMAGE_ROLL_SESSION_SECRET: 'a-real-secret',
  })

  expect(env).toEqual({
    PATH: '/usr/bin',
    HOME: '/home/someone',
    IMAGE_ROLL_PHOTOS_ROOT: '/tmp/demo-dataset',
    // A server with a login serves /api/openapi.json only with this (docs/api.md §1.3).
    IMAGE_ROLL_DEBUG: '1',
    // Or a test that sees a photo wait would depend on the time of day.
    IMAGE_ROLL_QUIET_HOURS: 'none',
  })
})

test('a catalogue the shell names is not written by a demo dataset', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'image-roll-env-'))
  const named = join(folder, 'developer-catalogue.db')
  const root = join(folder, 'dataset')
  await mkdir(root)
  const before = process.env.IMAGE_ROLL_CATALOGUE_DB
  process.env.IMAGE_ROLL_CATALOGUE_DB = named
  try {
    await imageRoll(root, ['init'])

    expect(existsSync(named)).toBe(false)
    expect(existsSync(join(root, '10_cull', 'catalogue.db'))).toBe(true)
  } finally {
    if (before === undefined) delete process.env.IMAGE_ROLL_CATALOGUE_DB
    else process.env.IMAGE_ROLL_CATALOGUE_DB = before
    await rm(folder, { recursive: true, force: true })
  }
})
