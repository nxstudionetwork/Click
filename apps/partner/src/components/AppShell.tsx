import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ClickMark, Icon, type IconName } from '@click/ui';
import type { Partner, PartnerHome, PartnerMode } from '@click/api';
import { useHome } from '../features/home/queries';
import { Empty } from '../features/home/sections';
import { useNewWorkChime } from '../features/account/useNewWorkChime';
import { canOpen, levelFor, levelOf, NEEDS } from '../lib/access';
import { useT } from '../lib/i18n';
import { api } from '../lib/api';
import { usePartnerSession } from '../session/PartnerSession';
import { initials } from './PartnerCard';

/** The Work tab per workspace noun (server-decided by the partner's type; the app only labels it). */
export const WORK_LABEL: Record<string, { label: string; title: string; icon: IconName }> = {
  ride: { label: 'Rides', title: 'Rides', icon: 'ride' },
  order: { label: 'Orders', title: 'Orders', icon: 'receipt' },
  booking: { label: 'Bookings', title: 'Shows & bookings', icon: 'ticket' },
  delivery: { label: 'Deliveries', title: 'Deliveries', icon: 'parcel' },
  stay: { label: 'Stays', title: 'Stays & bookings', icon: 'hotel' },
  job: { label: 'Jobs', title: 'Jobs', icon: 'wrench' },
  event: { label: 'Events', title: 'Events', icon: 'gift' },
  visit: { label: 'Visits', title: 'Visits & entry', icon: 'compass' },
  trip: { label: 'Trips', title: 'Trips & runs', icon: 'bus' },
};

type NavItem = { to: string; label: string; icon: IconName; tab: boolean };

/** Restaurant mode: Home | Orders | Kitchen | Menu (food) | More on the phone bar; the desktop rail lists every tool. */
const RESTAURANT_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/restaurant/orders', label: 'Orders', icon: 'receipt', tab: true },
  { to: '/restaurant/kitchen', label: 'Kitchen', icon: 'food', tab: true },
  { to: '/restaurant/menu', label: 'Menu', icon: 'book', tab: true },
  { to: '/restaurant/offers', label: 'Offers', icon: 'tag', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
  { to: '/restaurant/insights', label: 'Insights', icon: 'chart', tab: false },
  { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/menu', label: 'More', icon: 'menu', tab: true },
];

/** Driver mode: Home | Rides | Buzz | Earnings | Menu. */
const DRIVER_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/driver/rides', label: 'Rides', icon: 'ride', tab: true },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: true },
  { to: '/driver/earnings', label: 'Earnings', icon: 'wallet', tab: true },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Hotel mode: Home | Reservations | Calendar | Rooms | Menu on the phone; the rail adds housekeeping, offers, insights. */
const HOTEL_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/hotel/reservations', label: 'Reservations', icon: 'ticket', tab: true },
  { to: '/hotel/calendar', label: 'Calendar', icon: 'history', tab: true },
  { to: '/hotel/rooms', label: 'Rooms', icon: 'hotel', tab: true },
  { to: '/hotel/housekeeping', label: 'Housekeeping', icon: 'sparkle', tab: false },
  { to: '/hotel/offers', label: 'Offers', icon: 'tag', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'heart', tab: false },
  { to: '/hotel/insights', label: 'Insights', icon: 'chart', tab: false },
  { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Parcel mode: Home | Deliveries | Earnings | Buzz | Menu; preferences on the rail. */
const PARCEL_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/parcel/deliveries', label: 'Deliveries', icon: 'parcel', tab: true },
  { to: '/parcel/earnings', label: 'Earnings', icon: 'wallet', tab: true },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: true },
  { to: '/parcel/preferences', label: 'Preferences', icon: 'settings', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Pharmacy mode: Home | Orders | Prescriptions | Medicines | Menu; compliance, insights, Buzz and earnings on the rail. */
const PHARMACY_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/work', label: 'Orders', icon: 'receipt', tab: true },
  { to: '/pharmacy/prescriptions', label: 'Prescriptions', icon: 'card', tab: true },
  { to: '/pharmacy/medicines', label: 'Medicines', icon: 'plus', tab: true },
  { to: '/pharmacy/compliance', label: 'Compliance', icon: 'shield', tab: false },
  { to: '/pharmacy/insights', label: 'Insights', icon: 'chart', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
  { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Services mode: Home | Jobs | Schedule | Services | Menu; portfolio, earnings and Buzz on the rail. */
const SERVICES_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/services/jobs', label: 'Jobs', icon: 'wrench', tab: true },
  { to: '/services/schedule', label: 'Schedule', icon: 'clock', tab: true },
  { to: '/services/catalog', label: 'Services', icon: 'tag', tab: true },
  { to: '/services/portfolio', label: 'Portfolio', icon: 'camera', tab: false },
  { to: '/services/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Travel mode (bus operators, tour operators, travel agencies): today's departures, boarding, upcoming runs. Routes are
 *  set up by Click after the operator's permits are verified; the owner then runs fares, running days and sales from Routes and fares. */
const BUS_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/work?view=today', label: 'Today', icon: 'bus', tab: true },
  { to: '/work?view=boarding', label: 'Boarding', icon: 'check', tab: true },
  { to: '/work?view=upcoming', label: 'Upcoming', icon: 'calendar', tab: true },
  { to: '/work?view=history', label: 'History', icon: 'receipt', tab: false },
  { to: '/bus/routes', label: 'Routes and fares', icon: 'route', tab: false },
  { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Events mode (planners, decorators, photographers, entertainers, makeup, caterers, staff, venues): Home | Requests | Packages | Dates | Menu. */
const EVENTS_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/work?view=requests', label: 'Requests', icon: 'bell', tab: true },
  { to: '/events/packages', label: 'Packages', icon: 'tag', tab: true },
  { to: '/events/dates', label: 'Dates', icon: 'calendar', tab: true },
  { to: '/events/profile', label: 'Profile', icon: 'store', tab: false },
  { to: '/events/portfolio', label: 'Portfolio', icon: 'camera', tab: false },
  { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Shop mode (retail, grocery): Home | Orders | Products | Insights | Menu; hours, stock history, Buzz and earnings on the rail. */
const SHOP_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/work', label: 'Orders', icon: 'receipt', tab: true },
  { to: '/shop/products', label: 'Products', icon: 'bag', tab: true },
  { to: '/shop/insights', label: 'Insights', icon: 'chart', tab: true },
  { to: '/shop/hours', label: 'Hours', icon: 'clock', tab: false },
  { to: '/shop/stock-history', label: 'Stock history', icon: 'history', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
  { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Cinema mode: Home | Shows | Bookings | Entry | Menu; screens, titles, food, offers, insights, Buzz and earnings on the rail. */
const CINEMA_NAV: NavItem[] = [
  { to: '/home', label: 'Home', icon: 'home', tab: true },
  { to: '/cinema/schedule', label: 'Shows', icon: 'film', tab: true },
  { to: '/cinema/bookings', label: 'Bookings', icon: 'ticket', tab: true },
  { to: '/cinema/entry', label: 'Entry', icon: 'scan', tab: true },
  { to: '/cinema/screens', label: 'Screens', icon: 'grid', tab: false },
  { to: '/cinema/titles', label: 'Titles', icon: 'play', tab: false },
  { to: '/cinema/food', label: 'Food & drinks', icon: 'food', tab: false },
  { to: '/cinema/offers', label: 'Offers', icon: 'tag', tab: false },
  { to: '/cinema/insights', label: 'Insights', icon: 'chart', tab: false },
  { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
  { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
  { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
];

/** Travel mode (tours, packages, activities, ticketed places): Home | Trips | Bookings | Check-in | Menu; listings, photos,
 * offers, reviews and insights on the rail. Temples and attractions share the mode and read Visits / Tickets & slots. */
function travelNav(travel: boolean): NavItem[] {
  return [
    { to: '/home', label: 'Home', icon: 'home', tab: true },
    { to: '/trips/day', label: travel ? 'Trips' : 'Visits', icon: 'compass', tab: true },
    { to: '/trips/bookings', label: 'Bookings', icon: 'ticket', tab: true },
    { to: '/trips/check-in', label: 'Check-in', icon: 'scan', tab: true },
    { to: '/trips/packages', label: travel ? 'Packages' : 'Tickets & slots', icon: 'list', tab: false },
    { to: '/trips/photos', label: 'Photos', icon: 'camera', tab: false },
    { to: '/trips/offers', label: 'Offers', icon: 'tag', tab: false },
    { to: '/trips/reviews', label: 'Reviews', icon: 'star', tab: false },
    { to: '/trips/insights', label: 'Insights', icon: 'chart', tab: false },
    { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: false },
    { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: false },
    { to: '/menu', label: 'Menu', icon: 'menu', tab: true },
  ];
}

const MENU: NavItem = { to: '/menu', label: 'Menu', icon: 'menu', tab: true };

/**
 * Navigation follows the partner's server-derived mode. Home and Menu are common; Work, Buzz and Earnings appear only
 * when the partner's workspace is live (never as dead links). `tab` items fit the phone bar; the rail shows them all.
 * Notifications live in the header bell.
 */
export function navItems(home: PartnerHome | undefined, mode?: PartnerMode, typeSlug?: string): NavItem[] {
  // Mode tools stay in place while Home loads; they hide only when the business isn't connected yet.
  if (mode === 'restaurant' && (!home || home.workspace.state === 'live')) return RESTAURANT_NAV;
  if (mode === 'driver' && (!home || home.workspace.state === 'live')) return DRIVER_NAV;
  if (mode === 'hotel' && (!home || home.workspace.state === 'live')) return HOTEL_NAV;
  if (mode === 'parcel' && (!home || home.workspace.state === 'live')) return PARCEL_NAV;
  if (mode === 'pharmacy' && (!home || home.workspace.state === 'live')) return PHARMACY_NAV;
  if (mode === 'services' && (!home || home.workspace.state === 'live')) return SERVICES_NAV;
  if (mode === 'store' && (!home || home.workspace.state === 'live')) return SHOP_NAV;
  if (mode === 'cinema' && (!home || home.workspace.state === 'live')) return CINEMA_NAV;
  if (mode === 'travel' && (!home || home.workspace.state === 'live')) return BUS_NAV;
  if (mode === 'events' && (!home || home.workspace.state === 'live')) return EVENTS_NAV;
  if (mode === 'experiences' && (!home || home.workspace.state === 'live')) return travelNav(typeSlug === 'travel');
  const items: NavItem[] = [{ to: '/home', label: 'Home', icon: 'home', tab: true }];
  if (home?.workspace.state === 'live') {
    const work = WORK_LABEL[home.workspace.workNoun] ?? { label: 'Work', icon: 'briefcase' as IconName };
    items.push({ to: '/work', label: work.label, icon: work.icon, tab: true }, { to: '/buzz', label: 'Buzz', icon: 'sparkle', tab: true },
      { to: '/earnings', label: 'Earnings', icon: 'wallet', tab: true });
  }
  items.push(MENU);
  return items;
}

/** Closes a popover on outside click, Escape and route change. */
function usePopover() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);
  return { open, setOpen, ref };
}

const ago = (iso: string) => {
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60_000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} h ago`;
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
};

/** Status of the work at the top, then everything that happened: one place to see where things stand. */
function StatusActivity() {
  const { open, setOpen, ref } = usePopover();
  const q = useQuery({ queryKey: ['partner', 'activity'], queryFn: () => api.account.activity(), staleTime: 10_000, refetchInterval: open ? 15_000 : 60_000 });
  const s = q.data?.status;
  const tone = !s ? 'muted' : s.availability?.blockedReason ? 'danger' : s.actionRequired > 0 ? 'warn' : s.availability?.on ? 'ok' : 'muted';
  return (
    <div className="pop" ref={ref}>
      <button type="button" className="icon-btn pbar__status" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        aria-label={s ? `Status and activity${s.actionRequired ? `, ${s.actionRequired} need action` : ''}` : 'Status and activity'}>
        <Icon name="history" size={20} />
        <span className={`pbar__dot pbar__dot--${tone}`} aria-hidden="true" />
      </button>
      {open && (
        <div className="pop__panel sa" role="dialog" aria-label="Status and activity">
          <h2 className="sa__title">Status</h2>
          {q.isPending ? <p className="small muted">Loading…</p> : q.isError || !s ? <p className="small muted">Couldn’t load your status.</p> : (
            <ul className="sa__status">
              {s.availability && (
                <li><span className={`tag tag--${s.availability.on ? 'success' : 'muted'}`}>{s.availability.label}</span>
                  <span className="small muted">{s.availability.blockedReason || s.availability.hint}</span></li>
              )}
              <li><Link to="/home"><strong>{s.actionRequired}</strong> waiting for you · <strong>{s.active}</strong> in progress</Link></li>
              <li><Icon name="shield" size={14} /> {s.verification.verified ? 'Verified by Click' : s.verification.label}</li>
              {s.profileInInspection && <li><Link to="/profile"><Icon name="eye" size={14} /> Profile changes in inspection</Link></li>}
              {s.payoutInInspection && <li><Link to="/payments"><Icon name="eye" size={14} /> Payout account in inspection</Link></li>}
              {s.profilePercent < 100 && <li><Link to="/profile/edit"><Icon name="edit" size={14} /> Profile {s.profilePercent}% complete — finish it</Link></li>}
            </ul>
          )}
          <h2 className="sa__title">Activity</h2>
          {q.data && q.data.activity.length === 0 && <p className="small muted">Nothing yet. New work and account updates appear here.</p>}
          <ol className="sa__feed">
            {q.data?.activity.map((a, i) => (
              <li key={`${a.at}-${i}`}>
                <Link to={a.link || '/home'} className="sa__item">
                  <span className="sa__icon" aria-hidden="true"><Icon name={(a.icon as IconName) || 'history'} size={14} /></span>
                  <span className="sa__text"><strong>{a.title}</strong>{a.body && <span className="small muted">{a.body}</span>}</span>
                  <time className="small muted" dateTime={a.at}>{ago(a.at)}</time>
                </Link>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

function AccountMenu({ partner }: { partner: Partner }) {
  const { logout, partner: session } = usePartnerSession();
  const t = useT();
  const { open, setOpen, ref } = usePopover();
  const completion = partner.profile?.completion;
  const missing = !!completion && completion.percent < 100;
  const items: { to: string; label: string; icon: IconName }[] = [
    { to: '/profile', label: 'Business profile', icon: 'store' },
    { to: '/payments', label: 'Payments & payouts', icon: 'card' },
    { to: '/wallet', label: 'Wallet', icon: 'wallet' },
    { to: '/card', label: 'Partner card', icon: 'key' },
    { to: '/team', label: 'Team', icon: 'team' },
    { to: '/settings', label: 'Settings', icon: 'settings' },
    { to: '/help', label: 'Help & support', icon: 'help' },
  ].filter((i) => canOpen(session.state, i.to)) as { to: string; label: string; icon: IconName }[];
  const role = session.state?.membership;
  return (
    <div className="pop" ref={ref}>
      <button type="button" className="avatar-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        aria-label="Profile and account">
        {partner.profile?.logoUrl ? <img src={partner.profile.logoUrl} alt="" /> : initials(partner.businessName)}
        {missing && <span className="pbar__dot pbar__dot--warn" aria-hidden="true" />}
      </button>
      {open && (
        <div className="pop__panel menu__list" role="menu">
          <div className="menu__who">
            <strong>{partner.businessName}</strong>
            <span className="small muted">{partner.category.name}</span>
            <span className="mono small">{partner.partnerCode} · {partner.isVerified ? 'Verified' : partner.statusLabel}</span>
          </div>
          {role && role.role !== 'owner' && <span className="tag tag--info menu__role">{role.label}</span>}
          {missing && canOpen(session.state, '/profile/edit') && (
            <Link role="menuitem" to="/profile/edit" className="menu__item menu__item--cta"><Icon name="edit" size={18} /> Finish your profile ({completion?.percent}%)</Link>
          )}
          {items.map((i) => <Link key={i.to} role="menuitem" to={i.to} className="menu__item"><Icon name={i.icon} size={18} /> {t(i.label)}</Link>)}
          <button role="menuitem" type="button" className="menu__item" onClick={() => void logout()}><Icon name="logout" size={18} /> {t('Sign out')}</button>
        </div>
      )}
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { partner: state } = usePartnerSession();
  const partner = state.state?.partner;
  const home = useHome();
  useNewWorkChime(home.data);
  const { pathname } = useLocation();
  const t = useT();
  if (!partner) return null;
  const items = navItems(home.data, partner.mode, partner.partnerType.slug).filter((i) => canOpen(state.state, i.to));
  const locked = levelOf(state.state) < levelFor(pathname);
  const unread = home.data?.notifications.unread ?? 0;

  return (
    <div className="shell">
      <header className="pbar">
        <Link to="/home" className="pbrand" aria-label="Click Partner, Home">
          <ClickMark size={32} />
          <span className="pbrand__text" aria-hidden="true">
            <span className="pbrand__word">click</span>
            <span className="pbrand__product">Partner</span>
          </span>
        </Link>
        <div className="pbar__actions">
          {canOpen(state.state, '/earnings') && <StatusActivity />}
          <Link to="/notifications" className="icon-btn pbar__bell" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}>
            <Icon name="bell" size={20} />
            {unread > 0 && <span className="badge" aria-hidden="true">{unread > 99 ? '99+' : unread}</span>}
          </Link>
          <AccountMenu partner={partner} />
        </div>
      </header>

      <div className="shell__body">
        <nav className="rail" aria-label="Partner navigation">
          <div className="rail__who">
            <strong>{partner.businessName}</strong>
            <span className="small muted">{partner.category.name} · <span className="mono">{partner.partnerCode}</span></span>
          </div>
          {items.map((i) => (
            <NavLink key={i.to} to={i.to} className="rail__item">
              <Icon name={i.icon} size={20} /><span>{t(i.label)}</span>
            </NavLink>
          ))}
          <NavLink to="/notifications" className="rail__item">
            <Icon name="bell" size={20} /><span>{t('Alerts')}</span>
            {unread > 0 && <span className="badge badge--inline" aria-label={`${unread} unread`}>{unread}</span>}
          </NavLink>
        </nav>
        <main id="main" className="shell__main">
          {locked ? (
            <div className="page">
              <Empty icon="lock" title={`Only ${NEEDS[levelFor(pathname)]} can open this`}
                message={`You’re signed in as ${state.state?.membership?.label ?? 'a team member'} of ${partner.businessName}. Ask the owner if you need access.`}
                action={<Link to="/home" className="text-btn">{t('Back to Home')}</Link>} />
            </div>
          ) : children}
        </main>
      </div>

      <nav className="tabbar" aria-label="Partner navigation">
        {items.filter((i) => i.tab).map((i) => (
          <NavLink key={i.to} to={i.to} className="tabbar__item">
            <span className="tabbar__icon"><Icon name={i.icon} size={22} /></span>
            <span>{t(i.label)}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
