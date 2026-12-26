/** Makes one script of the app's own code, for a test that runs it in a page without the app. */
import { fileURLToPath } from 'node:url'

import { build } from 'vite'

const here = (path: string): string => fileURLToPath(new URL(path, import.meta.url))

export async function bundle(entry: string): Promise<string> {
  const made = await build({
    configFile: false,
    logLevel: 'error',
    publicDir: false,
    resolve: { alias: { '@': here('../../src') } },
    define: { 'process.env.NODE_ENV': JSON.stringify('production') },
    build: {
      write: false,
      minify: false,
      lib: { entry: here(entry), formats: ['iife'], name: 'page' },
    },
  })
  const [first] = Array.isArray(made) ? made : [made]
  if (first === undefined || !('output' in first)) throw new Error(`Vite made nothing of ${entry}.`)
  return first.output[0].code
}
