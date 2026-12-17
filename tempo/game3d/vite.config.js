import { defineConfig } from 'vite'

// top-level await in main.js needs a modern target
export default defineConfig({ build: { target: 'esnext' }, esbuild: { target: 'esnext' } })
