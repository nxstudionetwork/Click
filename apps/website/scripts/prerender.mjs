/**
 * Static prerender: every page becomes real HTML (with its own title, description, canonical link, Open Graph tags and
 * structured data), then React hydrates it in the browser. Search engines and link previews see full content.
 * Output: dist/<page>/index.html (+ dist/<page>.html), dist/404.html, dist/sitemap.xml, dist/robots.txt.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dist = path.join(root, 'dist');
const template = fs.readFileSync(path.join(dist, 'index.html'), 'utf8');
const server = await import(pathToFileURL(path.join(root, 'dist-ssr', 'entry-server.js')).href);

// Pages that only make sense in the browser (session-dependent) still get their head tags, with an empty shell.
const CLIENT_ONLY = new Set(['/login', '/signup', '/account']);

for (const url of server.routes) {
  const { html, head } = server.render(url);
  const page = template.replace('<!--app-head-->', head)
    .replace('<div id="root"><!--app-html-->', `<div id="root" data-route="${url}">${CLIENT_ONLY.has(url) ? '' : html}`);
  // Each page is written as /page/index.html and /page.html, so clean URLs work with or without a trailing slash
  // on any static host (and in `vite preview`).
  const files = url === '/' ? [path.join(dist, 'index.html')] : url === '/404' ? [path.join(dist, '404.html')]
    : [path.join(dist, url.slice(1), 'index.html'), path.join(dist, `${url.slice(1)}.html`)];
  for (const file of files) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, page);
  }
  console.log(`  prerendered ${url}`);
}
fs.writeFileSync(path.join(dist, 'sitemap.xml'), server.sitemap());
fs.writeFileSync(path.join(dist, 'robots.txt'), server.robots());
fs.rmSync(path.join(root, 'dist-ssr'), { recursive: true, force: true });
console.log(`  wrote sitemap.xml and robots.txt for ${server.siteUrl}`);
