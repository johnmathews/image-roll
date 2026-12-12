import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// Where the dev server sends /api. The review API serves no CORS headers (docs/api.md §1), so
// the dev server proxies it. Set IMAGE_ROLL_API when `image-roll serve` runs on another port.
const apiTarget = new URL(process.env.IMAGE_ROLL_API ?? 'http://127.0.0.1:8420').origin

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  build: {
    // The folder create_app serves by default (src/image_roll/web/app.py, DEFAULT_STATIC_DIR).
    // It is git-ignored, and pyproject.toml lists it as a build artifact so the wheel holds it.
    outDir: fileURLToPath(new URL('../src/image_roll/web/static', import.meta.url)),
    emptyOutDir: true,
  },
  server: {
    proxy: {
      // The API refuses a write whose Origin is not its own host and port, and any request
      // whose Host is off its allow-list. The browser's Origin here is the dev server's, so the
      // proxy sends both headers as the API's own. Development only: the built app is served
      // by the API itself and needs none of this.
      '/api': {
        target: apiTarget,
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq) => {
            if (proxyReq.getHeader('origin') !== undefined) proxyReq.setHeader('origin', apiTarget)
          })
        },
      },
    },
  },
})
