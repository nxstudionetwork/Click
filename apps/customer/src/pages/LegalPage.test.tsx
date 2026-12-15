import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../test/utils';
import { LegalPage } from './LegalPage';
import { WEBSITE_LINKS, WEBSITE_URL } from '../config/website';

describe('About Click.', () => {
  it('links to the Click. website for the story, partnering, careers and contact, tagged as coming from the app', () => {
    renderWithProviders(<LegalPage doc="about" />);
    for (const l of WEBSITE_LINKS) {
      const a = screen.getByRole('link', { name: new RegExp(l.title.replace('.', '\\.')) });
      const href = a.getAttribute('href')!;
      expect(href.startsWith(`${WEBSITE_URL}${l.path.split('#')[0]}`)).toBe(true);
      expect(href).toContain('utm_source=click_app');
      expect(a.getAttribute('target')).toBe('_blank');
      if (l.path.includes('#')) expect(href.endsWith(`#${l.path.split('#')[1]}`)).toBe(true);
    }
  });

  it('keeps the terms page free of website links', () => {
    renderWithProviders(<LegalPage doc="terms" />);
    expect(screen.queryByRole('link', { name: /Partner with Click\./ })).toBeNull();
  });
});
