import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // 개발 중 /api 요청을 Rust 서버로 넘긴다. 배포에서는 Vercel rewrite가 같은 일을 한다.
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
