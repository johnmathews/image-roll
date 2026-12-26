import { fileURLToPath } from 'node:url'

import { configDefaults, defineConfig, mergeConfig } from 'vitest/config'

import viteConfig from './vite.config.ts'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      exclude: [...configDefaults.exclude, 'e2e/**'],
      // The second project runs two specs again on a clock that is far from UTC, also where the
      // machine's own is UTC, as in CI: there a local time read as UTC would pass every test.
      projects: [
        { extends: true, test: { name: 'unit' } },
        {
          extends: true,
          test: {
            name: 'far-from-utc',
            include: ['src/__tests__/finishedPhotos.spec.ts', 'src/__tests__/format.spec.ts'],
            env: { TZ: 'Pacific/Chatham' },
          },
        },
      ],
      root: fileURLToPath(new URL('./', import.meta.url)),
      coverage: {
        provider: 'v8',
        reporter: ['text', 'html'],
        reportsDirectory: './coverage',
        include: ['src/**/*.{ts,vue}'],
        exclude: ['src/**/__tests__/**', 'src/main.ts', 'src/**/*.d.ts'],
      },
    },
  }),
)
