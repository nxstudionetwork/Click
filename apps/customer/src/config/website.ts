/**
 * The public Click. website (apps/website). The app links to it for the company story, partnering, careers and
 * contact; it never embeds website code. Set VITE_WEBSITE_URL per environment (see .env.example).
 */
export const WEBSITE_URL = (import.meta.env.VITE_WEBSITE_URL ?? 'http://localhost:5178').replace(/\/$/, '');

/** A website page, tagged so the website can tell visits that came from inside the app. */
export const websiteLink = (path: string) => {
  const [base = '', hash] = path.split('#');
  const tags = 'utm_source=click_app&utm_medium=app&utm_campaign=about';
  return `${WEBSITE_URL}${base}${base.includes('?') ? '&' : '?'}${tags}${hash ? `#${hash}` : ''}`;
};

export const WEBSITE_LINKS = [
  { id: 'story', icon: 'book', title: 'Our story', hint: 'Who we are, the vision and the team', path: '/about' },
  { id: 'partners', icon: 'store', title: 'Partner with Click.', hint: 'Run a business? Reach customers on Click.', path: '/partners' },
  { id: 'careers', icon: 'briefcase', title: 'Join Click.', hint: 'Work with the team building Click.', path: '/about#careers' },
  { id: 'contact', icon: 'send', title: 'Contact Click.', hint: 'Partnerships, press, feedback and ideas', path: '/contact' },
] as const;
