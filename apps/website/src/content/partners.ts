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

/** What a partner can do in the Click. Partner app (apps/partner). */
export const PARTNER_TOOLS: { icon: IconName; title: string; line: string }[] = [
  { icon: 'inbox', title: 'Orders & bookings', line: 'Accept, prepare and hand over, with live status for the customer.' },
  { icon: 'list', title: 'Menu, catalogue & stock', line: 'Prices, photos, availability and timings, updated in seconds.' },
  { icon: 'team', title: 'Your team, your roles', line: 'Owner, manager and staff access, so everyone sees what they need.' },
  { icon: 'wallet', title: 'Earnings & payouts', line: 'Every order and payout in one statement you can download.' },
  { icon: 'star', title: 'Reviews & ratings', line: 'See what customers say and reply in one place.' },
  { icon: 'sparkle', title: 'Buddy for business', line: '“How many orders today?” Buddy answers from your own workspace.' },
];

/** Documents asked for during verification, by business type (backend/apps/partners/catalog.py). */
export const PARTNER_DOCS: { type: string; icon: IconName; docs: string[] }[] = [
  { type: 'Restaurant & Food', icon: 'food', docs: ['FSSAI food licence', 'Government photo ID', 'GST registration (if registered)'] },
  { type: 'Shop & Retail', icon: 'store', docs: ['Shop & establishment licence', 'Government photo ID', 'GST registration (if registered)'] },
  { type: 'Pharmacy', icon: 'plus', docs: ['Retail drug licence', 'Pharmacist registration certificate', 'Government photo ID'] },
  { type: 'Hotel & Stay', icon: 'hotel', docs: ['Hotel / trade licence', 'Fire safety NOC', 'Government photo ID'] },
  { type: 'Services', icon: 'wrench', docs: ['Government photo ID', 'Trade or skill certificate (optional)'] },
  { type: 'Driver & Ride', icon: 'car', docs: ['Driving licence', 'Vehicle registration (RC)', 'Vehicle insurance', 'Government photo ID'] },
];

export const PARTNER_FAQ: { q: string; a: string }[] = [
  { q: 'How long does verification take?', a: 'Once your details and documents are in, the Click. team reviews them. You can follow the status in the Partner app, and we tell you if anything is missing.' },
  { q: 'Can I start before I have every document?', a: 'Yes. Sign up, get your Partner ID and set up your business. You go live once verification is complete.' },
  { q: 'Can my staff use the app too?', a: 'Yes. Invite managers and staff with their own phone numbers and the access their role needs. Only the owner manages payouts.' },
  { q: 'Do I need a smartphone app?', a: 'No. Click. Partner works in any phone or computer browser today. The Android and iPhone apps are on the way.' },
  { q: 'Do customers see my phone number?', a: 'No. Calls and messages about an order go through Click., so numbers stay private on both sides.' },
];
