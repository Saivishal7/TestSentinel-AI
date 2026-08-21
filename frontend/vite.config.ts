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
});
