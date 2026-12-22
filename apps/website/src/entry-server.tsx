import type { ReactNode } from 'react';
import { renderToString } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { Root } from './Root';
import { headTags, metaFor, PAGES, NOT_FOUND } from './lib/seo';
import { SITE_URL } from './lib/config';

/** Renders one page to HTML for the static build (scripts/prerender.mjs). */
export function render(url: string) {
  const Router = ({ children }: { children: ReactNode }) => <StaticRouter location={url}>{children}</StaticRouter>;
  const html = renderToString(<Root router={Router} />);
  const meta = url === '/404' ? NOT_FOUND : metaFor(url);
  return { html, head: headTags(meta) };
}

export const siteUrl = SITE_URL;
export const robots = () => `User-agent: *
Allow: /
Disallow: /account
Disallow: /login
Disallow: /signup

Sitemap: ${SITE_URL}/sitemap.xml
`;
export const routes = [...PAGES.map((p) => p.path), '/404'];
export const sitemap = () => {
  const urls = PAGES.filter((p) => !p.noindex).map((p) => `  <url><loc>${SITE_URL}${p.path === '/' ? '/' : p.path}</loc></url>`).join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`;
};
