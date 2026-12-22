/**
 * Explore banners. Each time Explore opens, the next banner in this list is shown (a deterministic rotation,
 * remembered per device), never a random pick and never an auto-advancing carousel.
 *
 * Imagery is real: the supplied Click. app icon (assets/, see public/brand/) or the licensed service photographs
 * already in the app (public/media/onboarding/, see CREDITS.md). Later, backend campaigns (seasonal, partner,
 * personalised) can supply items of this same shape; the page does not change.
 */
import type { IconName } from '../components/ui';
import type { Theme } from './services';
import { tr } from '../i18n';

export interface ExploreBanner {
  id: string;
  eyebrow: string;
  title: string;
  /** Second line of the headline (rendered on its own line). */
  titleAccent?: string;
  subtitle: string;
  theme: Theme;
  /** 'brand' shows the Click. icon; otherwise a service photograph name from public/media/onboarding. */
  visual: 'brand' | 'food' | 'shopping' | 'market' | 'entertainment' | 'groceries' | 'rides';
  icons?: IconName[];
  /** Optional call to action; it must point at a real route. */
  action?: { label: string; to: string };
}

export const EXPLORE_BANNERS: ExploreBanner[] = [
  { id: 'everything', eyebrow: 'Click.', get title() { return tr('s.everything_you_need'); }, titleAccent: 'One Click. away.', get subtitle() { return tr('s.xb_everything_sub'); }, theme: 'default', visual: 'brand', icons: ['food', 'ride', 'shop', 'film', 'wrench'] },
  { id: 'discover', get eyebrow() { return tr('s.xb_discover_eyebrow'); }, get title() { return tr('s.xb_discover_title'); }, titleAccent: 'Do more.', get subtitle() { return tr('s.xb_discover_sub'); }, theme: 'food', visual: 'food', action: { get label() { return tr('s.xb_discover_cta'); }, to: '/food' } },
  { id: 'everyday', get eyebrow() { return tr('s.xb_everyday_eyebrow'); }, get title() { return tr('s.xb_everyday_title'); }, titleAccent: 'Shop. More.', get subtitle() { return tr('s.xb_everyday_sub'); }, theme: 'shopping', visual: 'shopping', action: { get label() { return tr('s.xb_everyday_cta'); }, to: '/shopping' } },
  { id: 'connected', eyebrow: 'Click. Buzz', get title() { return tr('s.xb_connected_title'); }, titleAccent: 'Connected by Click.', get subtitle() { return tr('s.xb_connected_sub'); }, theme: 'buzz', visual: 'market', action: { get label() { return tr('s.xb_connected_cta'); }, to: '/buzz' } },
  { id: 'new', eyebrow: 'Showtime', get title() { return tr('s.xb_new_title'); }, titleAccent: 'something new on Click.', get subtitle() { return tr('s.xb_new_sub'); }, theme: 'movies', visual: 'entertainment', action: { get label() { return tr('s.book_a_show'); }, to: '/showtime' } },
  { id: 'possibilities', get eyebrow() { return tr('s.rail_offers'); }, get title() { return tr('s.xb_possibilities_title'); }, titleAccent: 'Countless possibilities.', get subtitle() { return tr('s.xb_possibilities_sub'); }, theme: 'offers', visual: 'groceries', action: { get label() { return tr('s.rail_see_offers'); }, to: '/offers' } },
];

const KEY = 'click.exploreBanner';

/** The banner for this opening of Explore (reads the device's rotation position). */
export function currentBannerIndex(count = EXPLORE_BANNERS.length): number {
  try {
    const n = Number.parseInt(localStorage.getItem(KEY) ?? '0', 10);
    return Number.isFinite(n) && n >= 0 ? n % count : 0;
  } catch {
    return 0;
  }
}

/** Advance the rotation so the next opening shows the following banner. Idempotent for the same index. */
export function advanceBanner(shownIndex: number, count = EXPLORE_BANNERS.length) {
  try { localStorage.setItem(KEY, String((shownIndex + 1) % count)); } catch { /* storage unavailable: always the first banner */ }
}
