/**
 * Main service pages (Food, Groceries, Shop) share one structure — intro, horizontal categories, search, filters,
 * discovery sections, full list — and differ only by this config. A new commerce service is a config entry here
 * plus its routes; Rides/Services will use the same building blocks with their own content.
 */
import type { StoreType } from '@click/api';
import type { IconName } from '../components/ui';
import { tr } from '../i18n';

export interface ServicePageConfig {
  storeType: StoreType;
  title: string;
  /** Fixed tagline (deliberately not rotated). */
  quote: string;
  searchPlaceholder: string;
  categoriesLabel: string;
  /** Noun for the store list, e.g. "restaurants". */
  plural: string;
  /** Show the vegetarian filter (only meaningful where dishes carry diet marks). */
  vegFilter: boolean;
  /** Icon per category slug; anything unlisted uses `fallbackIcon`. */
  categoryIcons: Record<string, IconName>;
  fallbackIcon: IconName;
  dishesLabel: string;
}

export const SERVICE_PAGES: Record<StoreType, ServicePageConfig> = {
  restaurant: {
    storeType: 'restaurant', get title() { return tr('s.xb_discover_eyebrow'); }, get quote() { return tr('s.k_good_food_great_moments_one_click_away'); },
    searchPlaceholder: 'Search restaurants, dishes & cuisines', categoriesLabel: 'Cuisines', plural: 'restaurants', vegFilter: true,
    categoryIcons: { cafe: 'coffee', bakery: 'cake', desserts: 'cake', healthy: 'heart', 'south-indian': 'food', biryani: 'food' },
    fallbackIcon: 'food', dishesLabel: 'Dishes',
  },
  grocery: {
    storeType: 'grocery', get title() { return tr('s.k_groceries'); }, get quote() { return tr('s.k_fresh_essentials_delivered_fast_one_cl'); },
    searchPlaceholder: 'Search groceries, brands & stores', categoriesLabel: 'Categories', plural: 'stores', vegFilter: false,
    categoryIcons: {}, fallbackIcon: 'grocery', dishesLabel: 'Products',
  },
  retail: {
    storeType: 'retail', get title() { return tr('s.xb_everyday_eyebrow'); }, get quote() { return tr('s.k_find_what_you_love_one_click_away'); },
    searchPlaceholder: 'Search products, brands & shops', categoriesLabel: 'Categories', plural: 'shops', vegFilter: false,
    categoryIcons: { electronics: 'device', fashion: 'shirt', 'home-kitchen': 'home', sports: 'ball', books: 'receipt' },
    fallbackIcon: 'shop', dishesLabel: 'Products',
  },
  pharmacy: {
    storeType: 'pharmacy', get title() { return tr('s.k_pharma'); }, get quote() { return tr('s.medicines_and_health_essentials_one'); },
    searchPlaceholder: 'Search medicines, health products & pharmacies', categoriesLabel: 'Categories', plural: 'pharmacies', vegFilter: false,
    categoryIcons: {}, fallbackIcon: 'plus', dishesLabel: 'Products',
  },
};

export type ServiceSort = '' | 'rating' | 'eta' | 'price_low' | 'price_high' | 'distance';
export const SORTS: { id: ServiceSort; label: string; needsLocation?: boolean }[] = [
  { id: '', get label() { return tr('s.recommended'); } },
  { id: 'rating', get label() { return tr('s.rating'); } },
  { id: 'eta', get label() { return tr('s.k_delivery_time'); } },
  { id: 'price_low', get label() { return tr('s.price_low_to_high'); } },
  { id: 'price_high', get label() { return tr('s.price_high_to_low'); } },
  { id: 'distance', get label() { return tr('s.distance'); }, needsLocation: true },
];
