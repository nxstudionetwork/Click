import type { IconName } from '@click/ui';

/** The partner types offered at Click. Partner sign-up (backend/apps/partners/catalog.py). */
export const PARTNER_TYPES: { name: string; icon: IconName; line: string }[] = [
  { name: 'Restaurant & Food', icon: 'food', line: 'Restaurants, cloud kitchens, cafés and bakeries' },
  { name: 'Driver & Ride', icon: 'car', line: 'Cab, auto and bike drivers, and delivery riders' },
  { name: 'Shop & Retail', icon: 'store', line: 'Groceries, fashion, electronics and every local shop' },
  { name: 'Services', icon: 'wrench', line: 'Plumbers, electricians, cleaners, salons and more' },
  { name: 'Hotel & Stay', icon: 'hotel', line: 'Hotels, guest houses and serviced stays' },
  { name: 'Show & Cinema', icon: 'film', line: 'Cinemas, theatres and live venues' },
  { name: 'Travel', icon: 'bus', line: 'Bus operators and travel agencies' },
  { name: 'Pharmacy', icon: 'plus', line: 'Licensed pharmacies and health stores' },
  { name: 'Parcel & Delivery', icon: 'parcel', line: 'Couriers and local delivery fleets' },
  { name: 'Manpower', icon: 'team', line: 'Skilled and on-demand workforce providers' },
  { name: 'Events', icon: 'gift', line: 'Venues, decorators, caterers and event teams' },
];

/**
 * Partners shown under "Growing with Click." — only businesses that are live on Click. AND have approved
 * being shown publicly. `logo` is a file in public/media/partners/ (SVG or WebP); without one the name is set in type.
 * Example: { name: 'Business name', type: 'Restaurant', city: 'Hyderabad', logo: '/media/partners/business.svg' }
 */
export interface ShowcasePartner { name: string; type: string; city: string; logo?: string }
export const PARTNER_SHOWCASE: ShowcasePartner[] = [];

export const PARTNER_BENEFITS: { icon: IconName; title: string; line: string }[] = [
  { icon: 'globe', title: 'Customers across every service', line: 'A customer who orders dinner on Click. can find your salon, your shop or your cab the same evening.' },
  { icon: 'chart', title: 'One workspace, your whole team', line: 'Orders, bookings, menus, stock, payouts and reviews. Add managers and staff with the right access.' },
  { icon: 'sparkle', title: 'Buddy, for your business', line: 'Ask Buddy about today’s orders, stock or payouts. It answers from your own workspace, within your role.' },
  { icon: 'shield', title: 'Verified and protected', line: 'Every partner is verified before going live, and customers’ numbers stay private on both sides.' },
];

export const PARTNER_STEPS = [
  { title: 'Sign up with your phone', line: 'Verify your number and pick your business type. No paperwork to start.' },
  { title: 'Tell us about your business', line: 'Add your details, location, hours and documents. You get a Partner ID right away.' },
  { title: 'Get verified', line: 'The Click. team checks your details. You can track the status in the app.' },
  { title: 'Go live and grow', line: 'Start receiving orders and bookings, and follow your performance every day.' },
];
