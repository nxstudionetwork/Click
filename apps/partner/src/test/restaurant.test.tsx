import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { ToastProvider } from '@click/ui';
import type { KitchenBoard, Partner, PartnerHome, RestaurantOperations } from '@click/api';

const api = vi.hoisted(() => ({
  partner: { home: vi.fn(), act: vi.fn() },
  restaurant: { kitchen: vi.fn(), menu: vi.fn(), updateItem: vi.fn() },
}));
vi.mock('../lib/api', () => ({ api }));

const partner = {
  partnerCode: 'CLK-PT-000009', status: 'active', statusLabel: 'Active', isVerified: true, businessName: 'Basil & Lime', mode: 'restaurant',
  partnerType: { slug: 'food', name: 'Food & Dining', icon: 'food' },
  category: { slug: 'restaurant', name: 'Restaurant', icon: 'food', description: '', imageUrl: '', configuration: {} },
} as unknown as Partner;
vi.mock('../session/PartnerSession', () => ({
  PARTNER_QUERY_KEY: ['partner', 'me'],
  usePartnerSession: () => ({ partner: { state: { partner, onboardingStep: 'complete' } }, logout: vi.fn() }),
}));

import { navItems } from '../components/AppShell';
import { KitchenPage } from '../pages/restaurant/KitchenPage';
import { MenuPage } from '../pages/restaurant/MenuPage';

const ops: RestaurantOperations = { state: 'open', label: 'Open', prepTimeMinutes: 20, busyExtraMinutes: 0, busyUntil: null, pausedUntil: null, pauseReason: '',
  deliveryWindow: '30–45 min', busyChoices: [10, 20, 30], pauseChoices: [30], pauseReasons: [] };
const liveHome = { workspace: { kind: 'orders', state: 'live', workNoun: 'order' }, notifications: { unread: 0 } } as unknown as PartnerHome;

function renderPage(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}><ToastProvider><MemoryRouter>{ui}</MemoryRouter></ToastProvider></QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  api.partner.home.mockResolvedValue(liveHome);
});

test('restaurant navigation is Home | Orders | Kitchen | Menu | More on the phone, and only for restaurants', () => {
  expect(navItems(liveHome, 'restaurant').filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Orders', 'Kitchen', 'Menu', 'More']);
  expect(navItems(liveHome, 'events').map((i) => i.label)).toEqual(['Home', 'Requests', 'Packages', 'Dates', 'Profile', 'Portfolio', 'Earnings', 'Buzz', 'Menu']);
  expect(navItems(liveHome, 'travel').map((i) => i.label)).toEqual(['Home', 'Today', 'Boarding', 'Upcoming', 'History', 'Routes and fares', 'Earnings', 'Buzz', 'Menu']);
  const notConnected = { ...liveHome, workspace: { ...liveHome.workspace, state: 'not_connected' } } as PartnerHome;
  expect(navItems(notConnected, 'restaurant').map((i) => i.label)).toEqual(['Home', 'Menu']);
});

test('kitchen tickets show items, notes and the next step, and the step goes to the server', async () => {
  const board: KitchenBoard = {
    prepTimeMinutes: 20, operations: ops,
    columns: [
      { key: 'new', label: 'New', items: [] },
      { key: 'accepted', label: 'Accepted', items: [] },
      { key: 'preparing', label: 'Preparing', items: [{
        kind: 'order', id: 'o1', ref: 'CLK-K3WQM62Q', title: 'Order CLK-K3WQM62Q', subtitle: '2 items', status: 'preparing',
        statusLabel: 'Preparing', tone: 'active', at: new Date().toISOString(), amount: '729.90', currency: 'INR', fields: [],
        actions: [{ key: 'ready', label: 'Mark ready', style: 'primary', confirm: '', needsReason: false }], navigate: null, link: '',
        kitchen: { lines: [{ quantity: 2, name: 'Green Curry', options: '', note: 'Less spicy please' }], note: '', orderType: 'Delivery',
          placedAt: new Date().toISOString(), readyBy: new Date(Date.now() - 60_000).toISOString(), late: true, readyAt: null, handover: '' },
      }] },
      { key: 'ready', label: 'Ready', items: [] },
    ],
  };
  api.restaurant.kitchen.mockResolvedValue(board);
  api.partner.act.mockResolvedValue({ ok: true, item: null });
  renderPage(<KitchenPage />);

  const col = await screen.findByRole('region', { name: /preparing/i });
  expect(within(col).getByText('Green Curry')).toBeInTheDocument();
  expect(within(col).getByText('“Less spicy please”')).toBeInTheDocument();
  expect(within(col).getByText(/Late — target was/)).toBeInTheDocument();
  await userEvent.click(within(col).getByRole('button', { name: 'Mark ready' }));
  await waitFor(() => expect(api.partner.act).toHaveBeenCalledWith(expect.objectContaining({ id: 'o1' }), 'ready', undefined));
});

test('marking a menu item unavailable is one tap and is saved on the server', async () => {
  const item = { id: 'i1', categoryId: 'c1', name: 'Pad Thai', description: '', imageUrl: '', price: '349.00', dietary: 'non_veg',
    isAvailable: true, isActive: true, isFeatured: false, position: 1, unitsSold: 0, ratingAverage: 0, ratingCount: 0, optionGroups: [] };
  api.restaurant.menu.mockResolvedValue({
    store: { id: 's1', name: 'Basil & Lime', operations: ops, stores: [] }, uncategorised: [], dietary: [],
    counts: { items: 1, available: 1, unavailable: 0, hidden: 0 },
    categories: [{ id: 'c1', name: 'Thai', position: 1, isActive: true, items: [item] }],
  });
  api.restaurant.updateItem.mockResolvedValue({ ...item, isAvailable: false });
  renderPage(<MenuPage />);

  const toggle = await screen.findByRole('switch', { name: 'Pad Thai available to order' });
  await userEvent.click(toggle);
  await waitFor(() => expect(api.restaurant.updateItem).toHaveBeenCalledWith('i1', { isAvailable: false }));
});

test('driver navigation is Home | Rides | Buzz | Earnings | Menu on the phone', () => {
  expect(navItems(liveHome, 'driver').filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Rides', 'Buzz', 'Earnings', 'Menu']);
});

test('a ride request counts down to its deadline', async () => {
  const { WorkCard } = await import('../features/work/WorkCard');
  renderPage(<WorkCard item={{
    kind: 'ride', id: 'r1', ref: 'CLK-R1', title: 'Home → Office', subtitle: 'Cab', status: 'request', statusLabel: 'New ride request',
    tone: 'urgent', at: new Date().toISOString(), amount: '180.00', currency: 'INR', fields: [], navigate: null, link: '',
    actions: [{ key: 'accept', label: 'Accept', style: 'primary', confirm: '', needsReason: false }],
    deadline: new Date(Date.now() + 30_000).toISOString(),
  }} />);
  expect(screen.getByRole('timer')).toHaveTextContent(/Respond in (29|30)s/);
});

test('hotel navigation is Home | Reservations | Calendar | Rooms | Menu on the phone, with operations on the rail', () => {
  const nav = navItems(liveHome, 'hotel');
  expect(nav.filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Reservations', 'Calendar', 'Rooms', 'Menu']);
  expect(nav.map((i) => i.label)).toEqual(expect.arrayContaining(['Housekeeping', 'Offers', 'Insights', 'Buzz', 'Earnings']));
});

test('parcel navigation is Home | Deliveries | Earnings | Buzz | Menu with preferences on the rail', () => {
  const nav = navItems(liveHome, 'parcel');
  expect(nav.filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Deliveries', 'Earnings', 'Buzz', 'Menu']);
  expect(nav.map((i) => i.label)).toContain('Preferences');
});

test('pharmacy navigation is Home | Orders | Prescriptions | Medicines | Menu with compliance on the rail', () => {
  const nav = navItems(liveHome, 'pharmacy');
  expect(nav.filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Orders', 'Prescriptions', 'Medicines', 'Menu']);
  expect(nav.map((i) => i.label)).toEqual(expect.arrayContaining(['Compliance', 'Insights']));
});

test('services navigation is Home | Jobs | Schedule | Services | Menu with portfolio and earnings on the rail', () => {
  const nav = navItems(liveHome, 'services');
  expect(nav.filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Jobs', 'Schedule', 'Services', 'Menu']);
  expect(nav.map((i) => i.label)).toEqual(expect.arrayContaining(['Portfolio', 'Earnings']));
});

test('shop navigation is Home | Orders | Products | Insights | Menu with hours and stock history on the rail', () => {
  const nav = navItems(liveHome, 'store');
  expect(nav.filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Orders', 'Products', 'Insights', 'Menu']);
  expect(nav.map((i) => i.label)).toEqual(expect.arrayContaining(['Hours', 'Stock history', 'Earnings']));
});

test('cinema navigation is Home | Shows | Bookings | Entry | Menu with screens, food, offers and insights on the rail', () => {
  const nav = navItems(liveHome, 'cinema');
  expect(nav.filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Shows', 'Bookings', 'Entry', 'Menu']);
  expect(nav.map((i) => i.label)).toEqual(expect.arrayContaining(['Screens', 'Titles', 'Food & drinks', 'Offers', 'Insights']));
});

test('travel navigation is Home | Trips | Bookings | Check-in | Menu, and temples read Visits / Tickets & slots', () => {
  const nav = navItems(liveHome, 'experiences', 'travel');
  expect(nav.filter((i) => i.tab).map((i) => i.label)).toEqual(['Home', 'Trips', 'Bookings', 'Check-in', 'Menu']);
  expect(nav.map((i) => i.label)).toEqual(expect.arrayContaining(['Packages', 'Photos', 'Offers', 'Reviews', 'Insights']));
  const temple = navItems(liveHome, 'experiences', 'events');
  expect(temple.map((i) => i.label)).toEqual(expect.arrayContaining(['Visits', 'Tickets & slots']));
});
