/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  build: {
    // Pages load on demand. The largest remaining files are single libraries fetched only by the screens that use
    // them (maps ~770 KB, the Live video player, ...), so warn only above that; a new bundle past it is a real regression.
    chunkSizeWarningLimit: 800,
  },
  server: {
    port: 5173,
    // Same-origin in development so the httpOnly refresh cookie just works.
    proxy: {
      '/api': { target: process.env.CLICK_API_PROXY ?? 'http://localhost:4000', changeOrigin: false },
      // Uploaded profile photos (served by Django in development; object storage/CDN in production).
      // public/media/onboarding/* are the app's own static images, so Vite serves those itself.
      '^/media/(?!onboarding/)': { target: process.env.CLICK_API_PROXY ?? 'http://localhost:4000', changeOrigin: false },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
});
