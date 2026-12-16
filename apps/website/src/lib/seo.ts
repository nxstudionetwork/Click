import { CITIES, COMPANY, CONTACT, activeSocials, cityList } from '../content/site';
import { FAQS } from '../content/faq';
import { SITE_URL } from './config';

export interface PageMeta {
  path: string;
  title: string;
  description: string;
  /** Excluded from the sitemap and marked noindex (sign-in, account). */
  noindex?: boolean;
}

/** Every public page: one place for titles, descriptions, the sitemap and prerendering. */
export const PAGES: PageMeta[] = [
  { path: '/', title: 'Click. Everything you need. One Click. away.', description: COMPANY.description },
  { path: '/services', title: 'What you can do on Click.: food, rides, groceries, shopping and more', description: 'Food, groceries, pharma, shopping, rides, parcels, travel, shows, hotels, experiences, events and help at home, from local partners, in one Click. app.' },
  { path: '/partners', title: 'Partner with Click.: grow your business', description: 'Restaurants, drivers, shops, professionals, hotels, cinemas, pharmacies and more: join Click., get verified and reach customers across everything they need.' },
  { path: '/safety', title: 'Trust & safety at Click.', description: 'Phone sign-in without passwords, private numbers, verified partners, ride safety tools and privacy controls. How Click. keeps you safe.' },
  { path: '/about', title: 'About Click., a startup by IFX Group', description: `Our story, our vision and the team building Click., a startup by IFX Group, live in ${cityList()}. Plus how to join us.` },
  { path: '/download', title: 'Get the Click. app', description: 'Use Click. in your browser today on any phone or computer, and add it to your home screen in two taps.' },
  { path: '/faq', title: 'Frequently asked questions about Click.', description: 'Answers about using Click., where it is live, your account and security, partnering with Click. and the company.' },
  { path: '/contact', title: 'Contact Click.', description: `Questions, partnerships, careers or feedback: send the Click. team a message, or email ${CONTACT.email}.` },
  { path: '/privacy', title: 'Privacy policy | Click.', description: 'How Click. collects, uses and protects your personal information.' },
  { path: '/terms', title: 'Terms of use | Click.', description: 'The terms that apply when you use Click. and the services of its partners.' },
  { path: '/login', title: 'Log in to Click.', description: 'Log in to Click. with your mobile number.', noindex: true },
  { path: '/signup', title: 'Create your Click. account', description: 'Create your Click. account with your mobile number in under a minute.', noindex: true },
  { path: '/account', title: 'Your Click. account', description: 'Your Click. account.', noindex: true },
];

export const NOT_FOUND: PageMeta = { path: '/404', title: 'Page not found | Click.', description: 'This page does not exist.', noindex: true };

export const metaFor = (path: string) => PAGES.find((p) => p.path === path) ?? NOT_FOUND;

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');

/** Structured data: the organisation on every page, plus the FAQ on /faq. */
function jsonLd(path: string) {
  const org = {
    '@context': 'https://schema.org', '@type': 'Organization', name: COMPANY.name, url: SITE_URL, logo: `${SITE_URL}/brand/click-icon-512.png`,
    alternateName: COMPANY.brand, slogan: COMPANY.tagline, description: COMPANY.description, email: CONTACT.email,
    parentOrganization: { '@type': 'Organization', name: COMPANY.parent },
    areaServed: CITIES.map((c) => ({ '@type': 'City', name: c.name })),
    contactPoint: { '@type': 'ContactPoint', contactType: 'customer support', email: CONTACT.email, areaServed: 'IN', availableLanguage: ['en'] },
    ...(activeSocials().length ? { sameAs: activeSocials().map(([, url]) => url) } : {}),
  };
  const blocks: object[] = [org];
  if (path === '/') blocks.push({ '@context': 'https://schema.org', '@type': 'WebSite', name: COMPANY.name, url: SITE_URL });
  if (path === '/faq') {
    blocks.push({ '@context': 'https://schema.org', '@type': 'FAQPage',
      mainEntity: FAQS.map((f) => ({ '@type': 'Question', name: f.q, acceptedAnswer: { '@type': 'Answer', text: f.a } })) });
  }
  return blocks.map((b) => `<script type="application/ld+json">${JSON.stringify(b).replace(/</g, '\u003c')}</script>`).join('\n    ');
}

/** The <head> tags for a page, written into each prerendered HTML file. */
export function headTags(meta: PageMeta) {
  const url = `${SITE_URL}${meta.path === '/' ? '/' : meta.path}`;
  const image = `${SITE_URL}/brand/og-card.png`;
  return [
    `<title>${esc(meta.title)}</title>`,
    `<meta name="description" content="${esc(meta.description)}" />`,
    meta.noindex ? '<meta name="robots" content="noindex" />' : `<link rel="canonical" href="${url}" />`,
    '<meta property="og:type" content="website" />',
    '<meta property="og:site_name" content="Click." />',
    `<meta property="og:title" content="${esc(meta.title)}" />`,
    `<meta property="og:description" content="${esc(meta.description)}" />`,
    `<meta property="og:url" content="${url}" />`,
    `<meta property="og:image" content="${image}" />`,
    '<meta property="og:image:width" content="1200" />',
    '<meta property="og:image:height" content="630" />',
    '<meta property="og:image:alt" content="Click. Everything you need. One Click. away." />',
    '<meta property="og:locale" content="en_IN" />',
    '<meta name="twitter:card" content="summary_large_image" />',
    `<meta name="twitter:image" content="${image}" />`,
    `<meta name="twitter:title" content="${esc(meta.title)}" />`,
    `<meta name="twitter:description" content="${esc(meta.description)}" />`,
    jsonLd(meta.path),
  ].join('\n    ');
}
