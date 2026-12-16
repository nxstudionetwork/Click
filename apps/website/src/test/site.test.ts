import { safeNext } from '../auth/flow';
import { headTags, metaFor, PAGES } from '../lib/seo';
import { SERVICES } from '../content/services';
import { CITIES, COMPANY, FACTS, cityList } from '../content/site';
import { FAQS } from '../content/faq';
import { TEAM } from '../content/team';
import { VOICES } from '../content/voices';
import { checkEmail, checkPhone, TOPICS } from '../lib/contact';

describe('SEO', () => {
  it('gives every page a unique title and a description', () => {
    expect(new Set(PAGES.map((p) => p.title)).size).toBe(PAGES.length);
    PAGES.filter((p) => !p.noindex).forEach((p) => expect(p.description.length).toBeGreaterThan(50));
  });

  it('keeps sign-in pages out of search engines and canonicalises public ones', () => {
    expect(headTags(metaFor('/login'))).toContain('noindex');
    expect(headTags(metaFor('/about'))).toContain('rel="canonical"');
    expect(headTags(metaFor('/faq'))).toContain('FAQPage');
    expect(metaFor('/does-not-exist').noindex).toBe(true);
  });

  it('escapes text written into the head', () => {
    expect(headTags({ path: '/x', title: 'A "quoted" <b>', description: 'd & e' })).toContain('A &quot;quoted&quot; &lt;b>');
  });
});

describe('content', () => {
  it('states the real number of services', () => {
    expect(FACTS[0].value).toBe(String(SERVICES.length));
  });
});

describe('safeNext', () => {
  it('only allows same-site paths', () => {
    expect(safeNext('/contact')).toBe('/contact');
    expect(safeNext('//evil.example')).toBe('/account');
    expect(safeNext('https://evil.example')).toBe('/account');
    expect(safeNext(null)).toBe('/account');
  });
});

describe('contact form rules', () => {
  it('checks email', () => {
    expect(checkEmail('')).not.toBe('');
    expect(checkEmail('name@')).not.toBe('');
    expect(checkEmail('name@example')).not.toBe('');
    expect(checkEmail(' name@example.com ')).toBe('');
  });
  it('checks phone (optional, Indian mobile or international)', () => {
    expect(checkPhone('')).toBe('');
    expect(checkPhone('98765 43210')).toBe('');
    expect(checkPhone('+91 98765-43210')).toBe('');
    expect(checkPhone('12345 67890')).not.toBe('');
    expect(checkPhone('98765')).not.toBe('');
    expect(checkPhone('abc')).not.toBe('');
  });
  it('offers the agreed types', () => {
    expect(TOPICS.map((t) => t.label)).toEqual(['General', 'Customer', 'Partner', 'Business', 'Feedback', 'Partnership', 'Want to be a Partner', 'Careers', 'Other']);
  });
});

describe('public content stays honest', () => {
  it('names only real people, partners and voices', () => {
    expect(TEAM.map((p) => p.name)).toEqual(['Hemanth Chinthala', 'Sandeep', 'Arjun Rao', 'Shiva']);
    VOICES.forEach((v) => expect(v.quote.length).toBeGreaterThan(0));
    expect(CITIES.length).toBeGreaterThan(0);
    expect(cityList()).toContain(CITIES[0]!.name);
  });
  it('never mentions the internal Business OS on public pages', () => {
    const all = JSON.stringify([PAGES, FAQS, COMPANY]);
    expect(all).not.toMatch(/business\s*os/i);
  });
});
