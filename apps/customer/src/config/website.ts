import { tr } from '../i18n';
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
  { id: 'story', icon: 'book', get title() { return tr('s.k_our_story'); }, get hint() { return tr('s.k_who_we_are_the_vision_and_the_team'); }, path: '/about' },
  { id: 'partners', icon: 'store', get title() { return tr('s.k_partner_with_click'); }, get hint() { return tr('s.k_run_a_business_reach_customers_on_clic'); }, path: '/partners' },
  { id: 'careers', icon: 'briefcase', get title() { return tr('s.k_join_click'); }, get hint() { return tr('s.k_work_with_the_team_building_click'); }, path: '/about#careers' },
  { id: 'contact', icon: 'send', get title() { return tr('s.k_contact_click'); }, get hint() { return tr('s.k_partnerships_press_feedback_and_ideas'); }, path: '/contact' },
] as const;
