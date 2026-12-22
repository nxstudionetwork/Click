/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const API = process.env.CLICK_API_PROXY ?? 'http://localhost:4000';

export default defineConfig({
  plugins: [react()],
  // Same-origin /api in development, so the httpOnly refresh cookie (shared with the Click apps on localhost) just works.
  server: { port: 5178, proxy: { '/api': { target: API, changeOrigin: false } } },
  preview: { port: 5178, proxy: { '/api': { target: API, changeOrigin: false } } },
  build: { outDir: 'dist', assetsInlineLimit: 2048 },
  ssr: { noExternal: ['@click/ui', '@click/api', '@click/phone-auth'] },
  test: { environment: 'jsdom', globals: true, setupFiles: ['./src/test/setup.ts'], css: false },
});
