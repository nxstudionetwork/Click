import type { IconName } from '@click/ui';

/**
 * The services on Click., described for the website. Mirrors the customer app's catalogue
 * (apps/customer/src/config/services.ts): when a service launches or is renamed there, update it here too.
 * `color` is the service's accent from the app's theme tokens; `photo` is a file in public/media.
 */
export type ServiceGroup = 'everyday' | 'move' | 'out' | 'home';

export interface SiteService {
  id: string; name: string; icon: IconName; color: string; group: ServiceGroup;
  line: string; detail: string; photo?: string; appPath: string;
}

export const GROUPS: { id: ServiceGroup; title: string; blurb: string }[] = [
  { id: 'everyday', title: 'Everyday essentials', blurb: 'Meals, groceries, medicines and shopping from shops near you.' },
  { id: 'move', title: 'Getting around', blurb: 'Rides across the city, parcels across town and trips across the country.' },
  { id: 'out', title: 'Going out', blurb: 'Movies, live shows, stays, experiences and celebrations.' },
  { id: 'home', title: 'Help at home & more', blurb: 'Trusted professionals, entertainment and what’s happening near you.' },
];

export const SERVICES: SiteService[] = [
  { id: 'food', name: 'Food', icon: 'food', color: '#f76b1c', group: 'everyday', photo: 'food', appPath: '/food',
    line: 'Favourite kitchens, delivered hot', detail: 'Restaurants near you with real menus, veg filters, live order tracking and delivery instructions that reach the rider.' },
  { id: 'groceries', name: 'Groceries', icon: 'grocery', color: '#2fbf68', group: 'everyday', photo: 'groceries', appPath: '/groceries',
    line: 'Daily essentials, fast', detail: 'Fresh produce and household staples from local stores, with delivery slots, lists and one-tap buy again.' },
  { id: 'pharma', name: 'Pharma', icon: 'plus', color: '#14b8a6', group: 'everyday', appPath: '/pharma',
    line: 'Medicines from local pharmacies', detail: 'Upload a prescription for a pharmacist to review, order health essentials and get refill reminders.' },
  { id: 'shopping', name: 'Shop', icon: 'shop', color: '#7047ff', group: 'everyday', photo: 'shopping', appPath: '/shopping',
    line: 'Electronics, fashion, home', detail: 'Shop from verified sellers with clear delivery estimates, honest reviews and easy returns.' },
  { id: 'rides', name: 'Rides', icon: 'ride', color: '#0ea5e9', group: 'move', photo: 'rides', appPath: '/rides',
    line: 'Bike, auto and cab rides', detail: 'Upfront fares, verified drivers, live trip sharing and a safety centre one tap away.' },
  { id: 'parcels', name: 'Parcel', icon: 'parcel', color: '#22b8f0', group: 'move', photo: 'parcels', appPath: '/parcels',
    line: 'Send anything across town', detail: 'Instant quotes, the right vehicle for the load, PIN-verified pickup and drop, and a live tracking link to share.' },
  { id: 'travel', name: 'Travel', icon: 'bus', color: '#38bdf8', group: 'move', appPath: '/travel',
    line: 'Buses, trains and flights', detail: 'Search every way to get there, pick seats and berths, and keep tickets and fare alerts in one place.' },
  { id: 'movies', name: 'Showtime', icon: 'film', color: '#e5294b', group: 'out', photo: 'entertainment', appPath: '/showtime',
    line: 'Cinema and live shows', detail: 'Pick your seat, add food and drinks, and walk in with a ticket on your phone.' },
  { id: 'hotels', name: 'Hotels', icon: 'hotel', color: '#d9bf8c', group: 'out', appPath: '/hotels',
    line: 'Find it. Compare it. Book it.', detail: 'Stays with real room rates, clear cancellation rules and verified guest reviews.' },
  { id: 'bookings', name: 'Bookings', icon: 'temple', color: '#e9c46a', group: 'out', appPath: '/bookings',
    line: 'Temples, attractions, experiences', detail: 'Darshan slots, attraction tickets and local experiences, with entry codes ready at the gate.' },
  { id: 'events', name: 'Events', icon: 'gift', color: '#c084fc', group: 'out', appPath: '/events',
    line: 'Plan celebrations end to end', detail: 'Find venues, decorators, caterers and event teams, compare quotes and track every milestone.' },
  { id: 'services', name: 'Services', icon: 'wrench', color: '#2dd4bf', group: 'home', photo: 'services', appPath: '/services',
    line: 'Trusted help at home', detail: 'Plumbers, electricians, cleaners and more, with clear pricing, estimates and reviewed professionals.' },
  { id: 'live', name: 'Live', icon: 'tv', color: '#d946ef', group: 'home', appPath: '/live',
    line: 'Series, films and live channels', detail: 'Watch, pick up where you left off and keep a watchlist, inside the same app.' },
  { id: 'buzz', name: 'Buzz', icon: 'play', color: '#e11d8f', group: 'home', appPath: '/buzz',
    line: 'What’s happening near you', detail: 'A feed built from real offers, shows and stores around you, where every post is something you can act on.' },
];

/** What every Click. customer gets, whichever service they use. */
export const CONNECTED: { id: string; name: string; icon: IconName; color: string; line: string }[] = [
  { id: 'identity', name: 'One Click ID', icon: 'user', color: '#2f3cff', line: 'One account and one verified number for every service. No passwords.' },
  { id: 'wallet', name: 'Wallet', icon: 'wallet', color: '#1d4ed8', line: 'Refunds, cashback and credits land in one balance you can spend anywhere on Click.' },
  { id: 'rewards', name: 'Rewards', icon: 'star', color: '#f5a400', line: 'Points on every order, ride and booking, with tiers, missions and real redemptions.' },
  { id: 'activity', name: 'Activity', icon: 'history', color: '#0891b2', line: 'Every order, trip, ticket and booking on one timeline, with invoices built in.' },
  { id: 'buddy', name: 'Buddy', icon: 'sparkle', color: '#4f46e5', line: 'Your Click. assistant: ask in plain words and it finds, compares and tracks for you.' },
  { id: 'offers', name: 'Offers', icon: 'tag', color: '#f43f5e', line: 'Every live deal across every service in one place, with savings you can see.' },
  { id: 'search', name: 'Global search', icon: 'search', color: '#2f3cff', line: 'One search box across dishes, stores, rides, shows, stays and more.' },
  { id: 'safety', name: 'Safety Center', icon: 'shield', color: '#0ea5e9', line: 'Emergency help, trip sharing and reporting, available from every screen that needs it.' },
];

export const photoSrc = (key: string, w: 640 | 1280 = 640) => `/media/${key}-${w}.webp`;
export const photoSrcSet = (key: string) => `${photoSrc(key, 640)} 640w, ${photoSrc(key, 1280)} 1280w`;
