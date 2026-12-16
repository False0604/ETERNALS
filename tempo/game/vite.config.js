import { defineConfig } from 'vite'
// allow importing ../mocks
export default defineConfig({ server: { fs: { allow: ['..'] } } })
