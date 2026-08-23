import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Fail loudly rather than silently moving to another port, so the
    // backend's CORS_ALLOWED_ORIGINS stays accurate.
    strictPort: true,
  },
  test: {
    // jsdom, because every test renders real components and asserts on the
    // DOM they produce rather than on their return values.
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    restoreMocks: true,
    // jsdom setup plus React rendering is slow on a contended machine; the
    // 5s default was tripping under parallel load, not on any real hang.
    testTimeout: 20000,
    hookTimeout: 20000,
  },
});
