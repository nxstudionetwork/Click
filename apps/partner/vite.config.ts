/// <reference types="vitest/config" />
import { defineConfig, loadEnv, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

/**
 * Production Content-Security-Policy (build only; the dev server needs inline HMR). Scripts come only from the app
 * itself, network calls only go to the app and the Click API, and nothing can be framed or posted elsewhere — so an
 * injected script can neither run nor send data out. Hosting should also send `frame-ancestors 'none'` as a header
 * (a meta tag can't), plus HSTS. Partner photos and Buzz media are served by the API, so its origin is allowed for them.
 */
function contentSecurityPolicy(apiBase: string, mapStyle: string): Plugin {
  let api = '';
  // Trip maps load their style, tiles, fonts and icons from the map host (OpenFreeMap unless VITE_MAP_STYLE_URL says otherwise).
  let maps = 'https://tiles.openfreemap.org';
  try { if (mapStyle) maps = new URL(mapStyle).origin; } catch { /* keep the default */ }
  try { api = /^https?:\/\//.test(apiBase) ? new URL(apiBase).origin : ''; } catch { api = ''; }
  const src = (...extra: string[]) => ["'self'", ...extra, api].filter(Boolean).join(' ');
  const policy = [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'", // React style={{}} attributes
    `img-src ${src('data:', 'blob:', maps)}`,
    `media-src ${src('blob:')}`,
    `connect-src ${src(maps)}`,
    "font-src 'self' data:",
    "worker-src 'self' blob:",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    'upgrade-insecure-requests',
  ].join('; ');
  return {
    name: 'click-csp',
    apply: 'build',
    transformIndexHtml: (html) => html.replace('<head>', `<head>\n    <meta http-equiv="Content-Security-Policy" content="${policy}" />`),
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  return {
    plugins: [react(), contentSecurityPolicy(env.VITE_API_BASE_URL ?? '', env.VITE_MAP_STYLE_URL ?? '')],
    server: {
      port: 5174,
      // Same-origin in development so the httpOnly refresh cookie just works.
      proxy: {
        '/api': { target: process.env.CLICK_API_PROXY ?? 'http://localhost:4000', changeOrigin: false },
        // Uploaded media (always in a subfolder, e.g. /media/buzz/…) is served by Django in development; public/media/*.webp are the app's own images.
        '^/media/[^/]+/': { target: process.env.CLICK_API_PROXY ?? 'http://localhost:4000', changeOrigin: false },
      },
    },
    preview: { port: 4174 },
    test: {
      environment: 'jsdom',
      globals: true,
      setupFiles: ['./src/test/setup.ts'],
      css: false,
    },
  };
});
