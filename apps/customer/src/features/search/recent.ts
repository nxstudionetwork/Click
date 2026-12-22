import { tr } from '../../i18n';
/** Recent searches: a per-device convenience (never sent anywhere). */
const KEY = 'click.recentSearches';
const MAX = 6;

export function recentSearches(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(v) ? v.filter((s): s is string => typeof s === 'string').slice(0, MAX) : [];
  } catch {
    return [];
  }
}

export function rememberSearch(q: string) {
  const term = q.trim();
  if (!term) return;
  const next = [term, ...recentSearches().filter((s) => s.toLowerCase() !== term.toLowerCase())].slice(0, MAX);
  try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* storage unavailable */ }
}

export function clearRecentSearches() {
  try { localStorage.removeItem(KEY); } catch { /* storage unavailable */ }
}

/** Category hints shown before typing: each maps to a real Click. destination. */
export const SEARCH_HINTS: { label: string; to: string; theme: string }[] = [
  { get label() { return tr('s.k_biryani'); }, to: '/search?q=biryani', theme: 'food' },
  { get label() { return tr('s.k_pizza'); }, to: '/search?q=pizza', theme: 'food' },
  { get label() { return tr('s.k_groceries'); }, to: '/groceries', theme: 'grocery' },
  { get label() { return tr('s.k_earbuds'); }, to: '/search?q=earbuds', theme: 'shopping' },
  { label: 'Showtime', to: '/showtime', theme: 'movies' },
  { get label() { return tr('s.rail_offers'); }, to: '/offers', theme: 'rewards' },
];
