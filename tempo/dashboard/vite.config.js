import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
// allow importing ../mocks
export default defineConfig({ plugins: [react()], server: { fs: { allow: ['..'] } } })
