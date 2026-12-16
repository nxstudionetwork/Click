import type { IconName } from '@click/ui';
import type { PartnerMode } from '@click/api';
import { levelFor, type Level } from '../lib/access';

export interface MenuLink { to: string; label: string; hint: string; icon: IconName }
export interface MenuSection { key: string; title: string; links: MenuLink[] }

/** Tools specific to the partner's mode (server-derived). Everything else is common to every partner type. */
const MODE_TOOLS: Partial<Record<PartnerMode, MenuLink[]>> = {
  restaurant: [
    { to: '/restaurant/kitchen', label: 'Kitchen', hint: 'Live orders by stage', icon: 'food' },
    { to: '/restaurant/orders', label: 'Orders', hint: 'Search, filter and update orders', icon: 'receipt' },
    { to: '/restaurant/menu', label: 'Menu & availability', hint: 'Items, prices, add-ons, in stock', icon: 'book' },
    { to: '/restaurant/offers', label: 'Offers', hint: 'Create and pause offers', icon: 'tag' },
    { to: '/restaurant/insights', label: 'Insights', hint: 'Sales, kitchen performance, best sellers', icon: 'chart' },
  ],
  hotel: [
    { to: '/hotel/reservations', label: 'Reservations', hint: 'Arrivals, in house, departures, upcoming', icon: 'ticket' },
    { to: '/hotel/calendar', label: 'Calendar & availability', hint: 'Prices, rooms for sale, closures', icon: 'history' },
    { to: '/hotel/rooms', label: 'Rooms & rates', hint: 'Room types, rate plans, policies', icon: 'hotel' },
    { to: '/hotel/housekeeping', label: 'Housekeeping', hint: 'Room numbers, cleaning, out of order', icon: 'sparkle' },
    { to: '/hotel/offers', label: 'Offers', hint: 'Early booking, long stay, coupons', icon: 'tag' },
    { to: '/hotel/insights', label: 'Insights', hint: 'Occupancy, ADR, RevPAR, cancellations', icon: 'chart' },
  ],
  parcel: [
    { to: '/parcel/deliveries', label: 'Deliveries', hint: 'Requests, active delivery, history', icon: 'parcel' },
    { to: '/parcel/preferences', label: 'Delivery preferences', hint: 'Distance, services, weight, cash', icon: 'settings' },
    { to: '/parcel/earnings', label: 'Earnings & performance', hint: 'Value, cash, on-time and success rates', icon: 'chart' },
  ],
  pharmacy: [
    { to: '/work', label: 'Orders', hint: 'New, packing, ready, history', icon: 'receipt' },
    { to: '/pharmacy/prescriptions', label: 'Prescriptions', hint: 'Review uploads from customers', icon: 'card' },
    { to: '/pharmacy/medicines', label: 'Medicines & stock', hint: 'Prices, MRP, Rx flag, stock, expiry', icon: 'plus' },
    { to: '/pharmacy/compliance', label: 'Compliance', hint: 'Pharmacist on record, licences, rules', icon: 'shield' },
    { to: '/pharmacy/insights', label: 'Insights', hint: 'Sales, review time, best sellers', icon: 'chart' },
  ],
  services: [
    { to: '/services/jobs', label: 'Jobs', hint: 'Requests, jobs in progress, history', icon: 'wrench' },
    { to: '/services/schedule', label: 'Schedule', hint: 'Working hours and days off', icon: 'clock' },
    { to: '/services/catalog', label: 'Services & prices', hint: 'What you offer, your prices', icon: 'tag' },
    { to: '/services/portfolio', label: 'Portfolio', hint: 'Photos of your work', icon: 'camera' },
  ],
  store: [
    { to: '/work', label: 'Orders', hint: 'New, packing, ready, history', icon: 'receipt' },
    { to: '/shop/products', label: 'Products & stock', hint: 'Prices, MRP, stock, variants, photos, deals', icon: 'bag' },
    { to: '/shop/hours', label: 'Opening hours', hint: 'When customers can order', icon: 'clock' },
    { to: '/shop/stock-history', label: 'Stock history', hint: 'Deliveries received, counts, damage', icon: 'history' },
    { to: '/shop/insights', label: 'Insights', hint: 'Sales, top products, busy hours, repeat customers', icon: 'chart' },
  ],
  cinema: [
    { to: '/cinema/schedule', label: 'Shows', hint: 'Schedule, seats sold, create and cancel shows', icon: 'film' },
    { to: '/cinema/bookings', label: 'Bookings', hint: 'Today, upcoming, cancelled and refunded', icon: 'ticket' },
    { to: '/cinema/entry', label: 'Ticket entry', hint: 'Scan or type tickets at the door', icon: 'scan' },
    { to: '/cinema/screens', label: 'Screens & seats', hint: 'Seat layouts, categories, blocked seats', icon: 'grid' },
    { to: '/cinema/titles', label: 'Movies & titles', hint: 'Titles you can schedule', icon: 'play' },
    { to: '/cinema/food', label: 'Food & drinks', hint: 'Combos, popcorn, snacks, drinks', icon: 'food' },
    { to: '/cinema/offers', label: 'Offers', hint: 'Ticket discounts for your shows', icon: 'tag' },
    { to: '/cinema/insights', label: 'Insights', hint: 'Revenue, occupancy, best titles, busy times', icon: 'chart' },
  ],
  driver: [
    { to: '/driver/rides', label: 'Rides', hint: 'Requests, active trip, history', icon: 'ride' },
    { to: '/driver/profile', label: 'Vehicle & rider view', hint: 'What riders see, vehicle, performance', icon: 'car' },
    { to: '/driver/safety', label: 'Safety', hint: 'Emergency help and reporting', icon: 'shield' },
  ],
};

/** The full menu: the Menu page, the account menu and the desktop rail all read this one list. */
function travelTools(travel: boolean): MenuLink[] {
  return [
    { to: '/trips/day', label: travel ? 'Trips' : 'Visits', hint: 'Who is coming, pickup points, check-ins', icon: 'compass' },
    { to: '/trips/bookings', label: 'Bookings', hint: 'Today, upcoming, completed, cancelled', icon: 'ticket' },
    { to: '/trips/check-in', label: 'Check-in', hint: 'Verify entry codes', icon: 'scan' },
    { to: '/trips/packages', label: travel ? 'Packages' : 'Tickets & slots', hint: 'Itinerary, prices, days, times, closures, policy', icon: 'list' },
    { to: '/trips/photos', label: 'Photos', hint: 'Gallery customers see', icon: 'camera' },
    { to: '/trips/offers', label: 'Offers', hint: 'Discounts and codes', icon: 'tag' },
    { to: '/trips/reviews', label: 'Reviews', hint: 'Ratings from customers', icon: 'star' },
    { to: '/trips/insights', label: 'Insights', hint: 'Bookings, occupancy, best sellers', icon: 'chart' },
  ];
}

export function menuSections(mode: PartnerMode | undefined, workLabel?: string, typeSlug?: string, level: Level = 3): MenuSection[] {
  return allSections(mode, workLabel, typeSlug)
    .map((s) => ({ ...s, links: s.links.filter((l) => level >= levelFor(l.to)) }))
    .filter((s) => s.links.length > 0);
}

function allSections(mode: PartnerMode | undefined, workLabel?: string, typeSlug?: string): MenuSection[] {
  const tools = (mode === 'experiences' ? travelTools(typeSlug === 'travel') : mode && MODE_TOOLS[mode]) || (workLabel ? [{ to: '/work', label: workLabel, hint: 'Requests, active work and history', icon: 'briefcase' as IconName }] : []);
  return [
    ...(tools.length ? [{ key: 'work', title: 'Your work', links: tools }] : []),
    { key: 'business', title: 'Your business', links: [
      { to: '/profile', label: 'Business profile', hint: 'Name, logo, photos, hours, address', icon: 'store' },
      { to: '/buzz', label: 'Click Buzz', hint: 'Promote with photos and videos', icon: 'sparkle' },
      { to: '/documents', label: 'Documents', hint: 'Licences and verification', icon: 'card' },
      { to: '/card', label: 'Partner card', hint: 'Your Partner ID and verification', icon: 'key' },
      { to: '/team', label: 'Team', hint: 'Managers and staff, what each can do', icon: 'team' },
      ...(mode === 'experiences' ? [] : [{ to: '/reviews', label: 'Reviews', hint: 'Ratings and comments from customers', icon: 'star' as IconName }]),
    ] },
    { key: 'money', title: 'Money', links: [
      { to: mode === 'driver' ? '/driver/earnings' : mode === 'parcel' ? '/parcel/earnings' : mode === 'services' ? '/services/earnings' : '/earnings', label: 'Earnings', hint: 'Sales and completed work', icon: 'chart' },
      { to: '/wallet', label: 'Wallet', hint: 'Balance, payouts and transactions', icon: 'wallet' },
      { to: '/payments', label: 'Payments & payouts', hint: 'Payout account, commission, settlements', icon: 'card' },
    ] },
    { key: 'account', title: 'Account', links: [
      { to: '/notifications', label: 'Notifications', hint: 'New work and account updates', icon: 'bell' },
      { to: '/settings', label: 'Settings', hint: 'Alerts, language, sign-in', icon: 'settings' },
      { to: '/buddy', label: 'Ask Buddy', hint: 'Today’s work, delays, stock and bookings — your business only', icon: 'sparkle' },
      { to: '/help', label: 'Help & support', hint: 'How things work, contact Click', icon: 'help' },
    ] },
  ];
}
