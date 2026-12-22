/**
 * Data-driven Home: which "moment" sections appear depends on local time and day, and each section is a query
 * against the real catalogue. Adding a moment (e.g. "Late-night cravings") is a config change, not a component.
 */
import type { StoreQuery } from '@click/api';
import type { IconName } from '../components/ui';
import type { Theme } from './services';
import { tr } from '../i18n';

export type Daypart = 'morning' | 'afternoon' | 'evening' | 'night';

export interface HomeMoment {
  id: string;
  title: string;
  subtitle: string;
  icon: IconName;
  theme: Theme;
  /** Real store query; the section hides itself when it returns nothing. */
  query: StoreQuery;
  /** "See all" destination. */
  to: string;
}

export function daypart(d: Date = new Date()): Daypart {
  const h = d.getHours();
  return h >= 5 && h < 11 ? 'morning' : h >= 11 && h < 16 ? 'afternoon' : h >= 16 && h < 22 ? 'evening' : 'night';
}

export function greetingFor(d: Date = new Date()): string {
  const h = d.getHours();
  return h >= 5 && h < 12 ? tr('s.k_good_morning') : h >= 12 && h < 17 ? tr('s.k_good_afternoon') : tr('s.k_good_evening');
}

const MOMENTS: Record<Daypart, HomeMoment[]> = {
  morning: [
    { id: 'breakfast', get title() { return tr('s.k_breakfast_sorted'); }, get subtitle() { return tr('s.k_dosas_idlis_and_fresh_bakes'); }, icon: 'coffee', theme: 'food', query: { type: 'restaurant', category: 'south-indian', open: true }, to: '/food?category=south-indian' },
    { id: 'coffee', get title() { return tr('s.k_coffee_bakes'); }, get subtitle() { return tr('s.k_your_morning_cup_delivered'); }, icon: 'coffee', theme: 'food', query: { type: 'restaurant', category: 'cafe', open: true }, to: '/food?category=cafe' },
  ],
  afternoon: [
    { id: 'lunch', get title() { return tr('s.k_lunch_break'); }, get subtitle() { return tr('s.k_biryani_and_hearty_meals'); }, icon: 'food', theme: 'food', query: { type: 'restaurant', category: 'biryani', open: true }, to: '/food?category=biryani' },
    { id: 'healthy', get title() { return tr('s.k_light_healthy'); }, get subtitle() { return tr('s.k_bowls_and_salads'); }, icon: 'food', theme: 'grocery', query: { type: 'restaurant', category: 'healthy', open: true }, to: '/food?category=healthy' },
  ],
  evening: [
    { id: 'dinner', get title() { return tr('s.k_dinner_tonight'); }, get subtitle() { return tr('s.k_north_indian_favourites'); }, icon: 'food', theme: 'food', query: { type: 'restaurant', category: 'north-indian', open: true }, to: '/food?category=north-indian' },
    { id: 'pizza', get title() { return tr('s.k_pizza_night'); }, get subtitle() { return tr('s.k_wood_fired_and_loaded'); }, icon: 'food', theme: 'food', query: { type: 'restaurant', category: 'pizza', open: true }, to: '/food?category=pizza' },
  ],
  night: [
    { id: 'desserts', get title() { return tr('s.k_late_night_sweet_tooth'); }, get subtitle() { return tr('s.k_desserts_still_open'); }, icon: 'cake', theme: 'food', query: { type: 'restaurant', category: 'desserts', open: true }, to: '/food?category=desserts' },
  ],
};

const WEEKEND: HomeMoment = {
  id: 'weekend-shopping', get title() { return tr('s.k_weekend_shopping'); }, get subtitle() { return tr('s.k_fashion_home_and_gadgets'); }, icon: 'shop', theme: 'shopping',
  query: { type: 'retail', sort: 'popular' }, to: '/shopping',
};

export function momentsFor(d: Date = new Date()): HomeMoment[] {
  const weekend = d.getDay() === 0 || d.getDay() === 6;
  return [...MOMENTS[daypart(d)], ...(weekend ? [WEEKEND] : [])];
}
