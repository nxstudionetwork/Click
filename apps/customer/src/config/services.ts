/**
 * The Click service catalogue: the single source of truth for which services
 * exist, which are live, where they route and which visual theme they use. Home's quick services use
 * SERVICES; Explore uses CLICK_FEATURES (services plus the customer's personal Click. features). Launching a service is a config change plus
 * its feature routes, not a redesign.
 */
import type { StoreType } from '@click/api';
import type { IconName } from '../components/ui';
import { tr } from '../i18n';

export type ServiceStatus = 'live' | 'soon';
export type Theme = 'default' | 'food' | 'grocery' | 'shopping' | 'ride' | 'parcel' | 'movies' | 'services' | 'events' | 'hotels' | 'travel' | 'bookings' | 'rewards' | 'wallet' | 'buzz' | 'buddy' | 'explore' | 'profile' | 'activity' | 'offers' | 'pharma' | 'live';

export interface ClickService {
  id: string;
  name: string;
  tagline: string;
  icon: IconName;
  path: string;
  status: ServiceStatus;
  theme: Theme;
  /** Commerce services browse stores of this type through the shared catalogue. */
  storeType?: StoreType;
  /** What will exist when a 'soon' service launches (shown honestly, never as bookable). */
  upcoming?: string[];
  /** Short label for compact rows (Home quick services). Defaults to `name`. */
  short?: string;
}

export const SERVICES: ClickService[] = [
  { id: 'food', get name() { return tr('s.xb_discover_eyebrow'); }, get tagline() { return tr('s.k_restaurants_near_you'); }, icon: 'food', path: '/food', status: 'live', theme: 'food', storeType: 'restaurant' },
  { id: 'groceries', get name() { return tr('s.k_groceries'); }, get tagline() { return tr('s.k_daily_essentials_fast'); }, icon: 'grocery', path: '/groceries', status: 'live', theme: 'grocery', storeType: 'grocery' },
  { id: 'shopping', get name() { return tr('s.xb_everyday_eyebrow'); }, get short() { return tr('s.xb_everyday_eyebrow'); }, get tagline() { return tr('s.k_electronics_fashion_home'); }, icon: 'shop', path: '/shopping', status: 'live', theme: 'shopping', storeType: 'retail' },
  { id: 'rides', get name() { return tr('quick.rides'); }, get short() { return tr('nav.ride'); }, get tagline() { return tr('s.k_bike_auto_and_cab_rides'); }, icon: 'ride', path: '/rides', status: 'live', theme: 'ride',
    upcoming: ['Pickup and drop with saved places', 'Ride options with upfront fare estimates', 'Driver and vehicle details', 'Ride history and receipts'] },
  { id: 'parcels', get name() { return tr('s.parcel'); }, get short() { return tr('s.parcel'); }, get tagline() { return tr('s.k_send_receive_and_store_pickup_across_t'); }, icon: 'parcel', path: '/parcels', status: 'live', theme: 'parcel' },
  { id: 'movies', name: 'Showtime', get tagline() { return tr('s.k_cinema_and_live_shows_near_you'); }, icon: 'film', path: '/showtime', status: 'live', theme: 'movies' },
  { id: 'events', get name() { return tr('s.events'); }, get tagline() { return tr('s.k_plan_events_find_teams_and_venues'); }, icon: 'gift', path: '/events', status: 'live', theme: 'events' },
  { id: 'hotels', get name() { return tr('s.hotels'); }, get tagline() { return tr('s.k_find_a_place_compare_it_book_it'); }, icon: 'hotel', path: '/hotels', status: 'live', theme: 'hotels' },
  { id: 'live', name: 'Live', get tagline() { return tr('s.k_series_episodes_films_and_live_streams'); }, icon: 'tv', path: '/live', status: 'live', theme: 'live' },
  { id: 'liveshows', get name() { return tr('s.k_live_shows'); }, get tagline() { return tr('s.k_concerts_comedy_theatre_and_more'); }, icon: 'ticket', path: '/showtime/search?kind=event', status: 'live', theme: 'movies' },
  { id: 'travel', get name() { return tr('s.travel'); }, get tagline() { return tr('s.k_buses_trains_and_flights_all_in_one_jo'); }, icon: 'bus', path: '/travel', status: 'live', theme: 'travel' },
  { id: 'bookings', get name() { return tr('quick.bookings'); }, get tagline() { return tr('s.k_temples_attractions_experiences_and_al'); }, icon: 'temple', path: '/bookings', status: 'live', theme: 'bookings' },
  { id: 'pharma', get name() { return tr('s.k_pharma'); }, get tagline() { return tr('s.k_medicines_and_health_essentials_from_l'); }, icon: 'plus', path: '/pharma', status: 'live', theme: 'pharma', storeType: 'pharmacy' },
  { id: 'services', get name() { return tr('s.services'); }, get short() { return tr('s.services'); }, get tagline() { return tr('s.k_plumbers_electricians_cleaners_and_mor'); }, icon: 'wrench', path: '/services', status: 'live', theme: 'services' },
  { id: 'buzz', name: 'Buzz', get tagline() { return tr('s.k_instants_you_can_act_on'); }, icon: 'play', path: '/buzz', status: 'live', theme: 'buzz' },
];

/**
 * The customer's own Click. features (not services you buy from). Explore lists them alongside the services;
 * they need a signed-in customer and are always live.
 */
export const PERSONAL_FEATURES: ClickService[] = [
  { id: 'activity', get name() { return tr('s.activity'); }, get tagline() { return tr('s.k_your_orders_and_bookings'); }, icon: 'history', path: '/activity', status: 'live', theme: 'activity' },
  { id: 'buddy', name: 'Buddy', get tagline() { return tr('s.k_your_click_assistant'); }, icon: 'sparkle', path: '/buddy', status: 'live', theme: 'buddy' },
  { id: 'offers', get name() { return tr('s.rail_offers'); }, get tagline() { return tr('s.k_live_deals_across_click'); }, icon: 'tag', path: '/offers', status: 'live', theme: 'offers' },
  { id: 'rewards', get name() { return tr('s.rail_rewards'); }, get tagline() { return tr('s.k_click_points_on_every_order'); }, icon: 'star', path: '/rewards', status: 'live', theme: 'rewards' },
  { id: 'wallet', get name() { return tr('s.rail_wallet'); }, get tagline() { return tr('s.k_balance_refunds_and_credits'); }, icon: 'wallet', path: '/wallet', status: 'live', theme: 'wallet' },
  { id: 'discover', get name() { return tr('s.discover'); }, get tagline() { return tr('s.k_new_popular_and_worth_trying_near_you'); }, icon: 'compass', path: '/discover', status: 'live', theme: 'explore' },
  { id: 'referrals', get name() { return tr('s.rail_refer'); }, get tagline() { return tr('s.k_invite_friends_both_get_points'); }, icon: 'gift', path: '/referrals', status: 'live', theme: 'rewards' },
  { id: 'giftcards', get name() { return tr('s.gift_cards'); }, get tagline() { return tr('s.k_give_something_they_ll_love'); }, icon: 'gift', path: '/gift-cards', status: 'live', theme: 'offers' },
  { id: 'safety', get name() { return tr('s.safety_center'); }, get tagline() { return tr('s.k_emergency_help_and_reporting'); }, icon: 'shield', path: '/safety', status: 'live', theme: 'ride' },
  { id: 'invoices', get name() { return tr('quick.invoices'); }, get tagline() { return tr('s.k_invoices_for_orders_and_bookings'); }, icon: 'receipt', path: '/account/invoices', status: 'live', theme: 'wallet' },
  { id: 'reviews', get name() { return tr('quick.reviews'); }, get tagline() { return tr('s.k_rate_what_you_bought_and_booked'); }, icon: 'star', path: '/account/reviews', status: 'live', theme: 'rewards' },
  { id: 'cart', get name() { return tr('quick.cart'); }, get tagline() { return tr('s.k_everything_you_picked_ready_when_you_a'); }, icon: 'bag', path: '/cart', status: 'live', theme: 'shopping' },
  { id: 'search', get name() { return tr('s.search'); }, get tagline() { return tr('s.k_search_all_of_click'); }, icon: 'search', path: '/search', status: 'live', theme: 'default' },
];

/** Every Click. feature, alphabetically by its customer-facing name (computed, never hand-ordered). */
export const CLICK_FEATURES: ClickService[] = [...SERVICES, ...PERSONAL_FEATURES]
  .sort((a, b) => a.name.localeCompare(b.name, 'en', { sensitivity: 'base' }));

export const serviceById = (id: string) => SERVICES.find((s) => s.id === id);
export const serviceForStoreType = (t: StoreType) => SERVICES.find((s) => s.storeType === t)!;

export const STORE_TYPE_LABEL: Record<StoreType, { singular: string; plural: string }> = {
  restaurant: { singular: 'restaurant', plural: 'restaurants' },
  grocery: { singular: 'grocery store', plural: 'grocery stores' },
  retail: { singular: 'shop', plural: 'shops' },
  pharmacy: { singular: 'pharmacy', plural: 'pharmacies' },
};

/** Route → visual theme. Every theme shares Click's type, spacing and components; only accents change. */
const THEME_ROUTES: [RegExp, Theme][] = [
  [/^\/pharma/, 'pharma'],
  [/^\/live/, 'live'],
  [/^\/food/, 'food'],
  [/^\/groceries/, 'grocery'],
  [/^\/shopping/, 'shopping'],
  [/^\/(rides|ride)/, 'ride'],
  [/^\/(parcels|track)/, 'parcel'],
  [/^\/events/, 'events'],
  [/^\/hotels/, 'hotels'],
  [/^\/travel/, 'travel'],
  [/^\/(bookings|experiences)/, 'bookings'],
  [/^\/(showtime|movies|shows|tickets)/, 'movies'],
  [/^\/services/, 'services'],
  [/^\/rewards/, 'rewards'],
  [/^\/wallet/, 'wallet'],
  [/^\/buzz/, 'buzz'],
  [/^\/buddy/, 'buddy'],
  [/^\/(explore|search)/, 'explore'],
  [/^\/activity/, 'activity'],
  [/^\/offers/, 'offers'],
  [/^\/(account|settings|orders|wishlist|notifications|help)/, 'profile'],
];

export function themeForPath(path: string, storeType?: StoreType): Theme {
  if (storeType) return serviceForStoreType(storeType).theme;
  return THEME_ROUTES.find(([re]) => re.test(path))?.[1] ?? 'default';
}
