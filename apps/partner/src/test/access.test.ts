import { describe, expect, it } from 'vitest';
import type { PartnerState } from '@click/api';
import { menuSections } from '../components/menuLinks';
import { canOpen, levelFor } from '../lib/access';
import { translate } from '../lib/i18n';

const as = (level: 1 | 2 | 3) => ({ partner: null, onboardingStep: 'complete', membership: { role: 'staff', label: 'Staff', level } }) as unknown as PartnerState;

describe('team access (mirror of the server rules)', () => {
  it('keeps money, documents and the profile for the owner', () => {
    for (const p of ['/payments', '/wallet', '/documents', '/profile', '/profile/edit']) expect(levelFor(p)).toBe(3);
  });
  it('lets managers run offers, insights, Buzz, reviews and the team', () => {
    for (const p of ['/restaurant/offers', '/shop/insights', '/buzz', '/reviews', '/team', '/earnings', '/help/requests/x']) expect(levelFor(p)).toBe(2);
  });
  it('lets staff handle the work in front of them', () => {
    for (const p of ['/home', '/work', '/restaurant/kitchen', '/cinema/entry', '/trips/check-in', '/shop/products', '/help']) {
      expect(canOpen(as(1), p)).toBe(true);
    }
    expect(canOpen(as(1), '/restaurant/offers')).toBe(false);
  });
  it('hides the links a role cannot open, and empty sections', () => {
    const staff = menuSections('restaurant', undefined, 'food', 1).flatMap((s) => s.links.map((l) => l.to));
    expect(staff).toContain('/restaurant/kitchen');
    expect(staff).not.toContain('/payments');
    expect(staff).not.toContain('/restaurant/insights');
    expect(menuSections('restaurant', undefined, 'food', 1).some((s) => s.key === 'money')).toBe(false);
    const owner = menuSections('restaurant', undefined, 'food').flatMap((s) => s.links.map((l) => l.to));
    expect(owner).toEqual(expect.arrayContaining(['/payments', '/team', '/reviews']));
  });
});

describe('translations', () => {
  it('translates known text and falls back to English', () => {
    expect(translate('hi', 'Home')).toBe('होम');
    expect(translate('te', 'Orders')).toBe('ఆర్డర్లు');
    expect(translate('kn', 'Home')).toBe('Home');
    expect(translate('hi', 'Spice Route Biryani')).toBe('Spice Route Biryani');
  });
});
