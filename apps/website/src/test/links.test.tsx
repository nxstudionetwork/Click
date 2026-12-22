import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { CUSTOMER, CUSTOMER_APP_URL, PARTNER, PARTNER_APP_URL } from '../lib/config';
import { SOCIALS, STORES } from '../content/site';
import { StoreBadges } from '../components/StoreBadges';
import { SocialLinks } from '../components/SocialLinks';
import { Footer } from '../components/Footer';
import { PartnersPage } from '../pages/Partners';

const hrefs = () => [...document.querySelectorAll('a')].map((a) => a.getAttribute('href') ?? '');

describe('destinations', () => {
  it('keeps customer links in the customer app and partner links in the partner app', () => {
    Object.values(CUSTOMER).forEach((u) => expect(u.startsWith(CUSTOMER_APP_URL)).toBe(true));
    Object.values(PARTNER).forEach((u) => expect(u.startsWith(PARTNER_APP_URL)).toBe(true));
    expect(CUSTOMER_APP_URL).not.toBe(PARTNER_APP_URL);
  });

  it('never sends partners on the Partners page to the customer app', () => {
    render(<MemoryRouter><PartnersPage /></MemoryRouter>);
    const external = hrefs().filter((h) => /^https?:/.test(h));
    expect(external.length).toBeGreaterThan(0);
    external.forEach((h) => expect(h.startsWith(PARTNER_APP_URL)).toBe(true));
  });

  it('links every footer item somewhere real', () => {
    render(<MemoryRouter><Footer /></MemoryRouter>);
    hrefs().forEach((h) => expect(h).toMatch(/^(\/|https?:|mailto:)/));
    expect(hrefs()).toContain(PARTNER.open);
    expect(hrefs()).toContain(CUSTOMER.home);
  });
});

describe('no invented destinations', () => {
  it('shows store buttons as “coming soon” (not links) until a listing exists', () => {
    render(<StoreBadges />);
    if (!STORES.android) expect(screen.getByLabelText('Google Play: coming soon').tagName).toBe('SPAN');
    if (!STORES.ios) expect(screen.getByLabelText('App Store: coming soon').tagName).toBe('SPAN');
    expect(hrefs()).toEqual([CUSTOMER.home]);
  });

  it('links only the social accounts that are set', () => {
    render(<SocialLinks />);
    const set = Object.values(SOCIALS).filter(Boolean);
    expect(hrefs()).toEqual(set);
    expect(screen.getAllByRole('listitem')).toHaveLength(5);
  });
});

describe('social attribution', () => {
  beforeEach(() => sessionStorage.clear());

  it('keeps the first utm tags of a visit and adds them to the contact page', async () => {
    const { captureAttribution, withAttribution } = await import('../lib/attribution');
    captureAttribution('?utm_source=instagram&utm_medium=social&utm_campaign=hyd_launch&x=1');
    captureAttribution('?utm_source=facebook');
    expect(withAttribution('/contact')).toBe('/contact?utm_source=instagram&utm_medium=social&utm_campaign=hyd_launch');
    expect(withAttribution('/contact?about=city')).toContain('/contact?about=city&utm_source=instagram');
  });

  it('leaves the page untouched without tags, and tags every share link', async () => {
    const { withAttribution, shareLinks } = await import('../lib/attribution');
    expect(withAttribution('/contact')).toBe('/contact');
    const links = shareLinks('https://click.example/', 'Hi');
    expect(links.map((l) => l.id)).toEqual(['whatsapp', 'x', 'facebook', 'linkedin']);
    links.forEach((l) => expect(decodeURIComponent(l.href)).toContain(`utm_source=${l.id}&utm_medium=social`));
  });
});
