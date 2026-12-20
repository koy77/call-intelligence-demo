import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:18110',
      '/healthz': 'http://127.0.0.1:18110',
      '/readyz': 'http://127.0.0.1:18110',
      '/ws': { target: 'ws://127.0.0.1:18110', ws: true },
    },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
})
