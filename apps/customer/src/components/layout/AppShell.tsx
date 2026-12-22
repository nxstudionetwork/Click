import { createContext, Suspense, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { themeForPath, type Theme } from '../../config/services';
import { useCart } from '../../features/cart/useCart';
import { ExploreSheet } from '../../features/explore/ExploreSheet';
import { useUnreadCount } from '../../features/notifications/hooks';
import { LocationSelector } from '../../location/LocationSelector';
import { BuddySelector } from '../shell/BuddySelector';
import { BuzzEntry } from '../shell/BuzzEntry';
import { GlobalSearch } from '../shell/GlobalSearch';
import { ProfileButton } from '../shell/ProfileButton';
import { Icon, type IconName } from '../ui';
import { Logo } from './Logo';
import { useT, tr } from '../../i18n';
import type { Key } from '../../i18n/en';
import { PageBoundary } from './PageBoundary';

/**
 * Primary navigation. Each destination carries its own service colour (inactive: subtle, active: strong).
 * Explore opens as a bottom sheet over the current page (`sheet`); the others are routes.
 */
export const PRIMARY: { to: string; label: Key; icon: IconName; theme: Theme; end?: boolean; sheet?: boolean }[] = [
  { to: '/', label: 'nav.home', icon: 'home', theme: 'default', end: true },
  { to: '/rides', label: 'nav.ride', icon: 'ride', theme: 'ride' },
  { to: '/food', label: 'nav.food', icon: 'food', theme: 'food' },
  { to: '/shopping', label: 'nav.shop', icon: 'shop', theme: 'shopping' },
  { to: '/explore', label: 'nav.explore', icon: 'compass', theme: 'explore', sheet: true },
];

const ThemeOverride = createContext<(t: Theme | null) => void>(() => {});
/** Pages whose theme depends on data (e.g. a store's vertical) set it here. */
export function useThemeOverride(theme: Theme | null) {
  const set = useContext(ThemeOverride);
  useEffect(() => { set(theme); return () => set(null); }, [theme, set]);
}

export function AppShell() {
  const { status } = useAuth();
  const t = useT();
  const online = useOnline();
  const { pathname } = useLocation();
  const { data: cart } = useCart();
  const { data: unread = 0 } = useUnreadCount();
  const [override, setOverride] = useState<Theme | null>(null);
  const [exploreOpen, setExploreOpen] = useState(false);
  const navigate = useNavigate();
  const closeExplore = useCallback(() => setExploreOpen(false), []);
  // Explore is for signed-in customers; others are sent to sign in first.
  const openExplore = () => (status === 'authenticated' ? setExploreOpen(true) : navigate('/login?next=/explore'));
  const count = cart?.itemCount ?? 0;
  const theme = override ?? themeForPath(pathname);
  // The global search lives in the header on Home only. The results page (/search) has its own full search bar, and
  // service pages have their own search, so it never appears twice on one screen.
  const showSearch = pathname === '/';
  // The active location is app-wide state (LocationProvider); only Home shows and changes it in the header.
  const showLocation = pathname === '/';
  const headerRef = useRef<HTMLElement>(null);

  // Sticky page elements sit below the real header height, which varies by breakpoint and page.
  useEffect(() => {
    const el = headerRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => document.documentElement.style.setProperty('--header-total', `${el.offsetHeight}px`));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => { window.scrollTo?.(0, 0); }, [pathname]);

  return (
    <ThemeOverride.Provider value={setOverride}>
      <div className="shell" data-theme={theme}>
        <a href="#main" className="skip-link">{tr('s.skip_to_content')}</a>
        <header className="header" ref={headerRef}>
          <div className="header__bar">
            <Link to="/" aria-label={tr('s.click_home')} className="header__logo"><Logo /></Link>
            {showLocation && <div className="header__location"><LocationSelector /></div>}
            {showSearch ? <div className="header__search"><GlobalSearch /></div> : <div className="header__spacer" />}
            <div className="header__actions">
              <BuddySelector />
              <Link to="/notifications" className="icon-btn" aria-label={unread ? tr('s.hdr_notifications_unread', { n: unread }) : tr('s.hdr_notifications')}>
                <Icon name="bell" />
                {status === 'authenticated' && unread > 0 && <span className="icon-btn__count">{unread > 99 ? '99+' : unread}</span>}
              </Link>
              <Link to="/cart" className="icon-btn" aria-label={count > 0 ? tr('s.hdr_cart_items', { n: count }) : tr('s.hdr_cart_empty')}>
                <Icon name="bag" />
                {count > 0 && <span key={count} className="icon-btn__count icon-btn__count--pop">{count > 99 ? '99+' : count}</span>}
              </Link>
              <ProfileButton />
            </div>
          </div>
          {showLocation && <div className="header__mobile-location"><LocationSelector compact /></div>}
          {showSearch && <div className="header__mobile-search"><GlobalSearch compact /></div>}
          <nav className="header__nav" aria-label={tr('nav.primary')}>
            {PRIMARY.map((n) => n.sheet ? (
              <button key={n.to} type="button" data-theme={n.theme} className={exploreOpen || pathname === n.to ? 'active' : ''}
                aria-haspopup="dialog" aria-expanded={exploreOpen} onClick={openExplore}><Icon name={n.icon} size={18} />{t(n.label)}</button>
            ) : (
              <NavLink key={n.to} to={n.to} end={n.end} data-theme={n.theme} className={({ isActive }) => (isActive && !exploreOpen ? 'active' : '')}><Icon name={n.icon} size={18} />{t(n.label)}</NavLink>
            ))}
          </nav>
        </header>

        {!online && <div className="offline-bar" role="status">{t('common.offline')}</div>}
        <main className="main" id="main">
          <div key={pathname} className="route">
            <PageBoundary key={pathname}><Suspense fallback={<PageLoading />}><Outlet /></Suspense></PageBoundary>
          </div>
        </main>

        <BuzzEntry />
        <nav className="bottom-nav" aria-label={tr('nav.primary')}>
          {PRIMARY.map((n) => n.sheet ? (
            <button key={n.to} type="button" data-theme={n.theme} className={`bottom-nav__item ${exploreOpen || pathname === n.to ? 'active' : ''}`}
              aria-haspopup="dialog" aria-expanded={exploreOpen} onClick={openExplore}>
              <span className="bottom-nav__icon"><Icon name={n.icon} /></span>
              <span className="bottom-nav__label">{t(n.label)}</span>
            </button>
          ) : (
            <NavLink key={n.to} to={n.to} end={n.end} data-theme={n.theme} className={({ isActive }) => `bottom-nav__item ${isActive && !exploreOpen ? 'active' : ''}`}>
              <span className="bottom-nav__icon"><Icon name={n.icon} /></span>
              <span className="bottom-nav__label">{t(n.label)}</span>
            </NavLink>
          ))}
        </nav>
        <ExploreSheet open={exploreOpen} onClose={closeExplore} />
      </div>
    </ThemeOverride.Provider>
  );
}

/** Tracks the browser's connectivity so the shell can say when actions will not go through. */
function useOnline() {
  const [online, setOnline] = useState(() => (typeof navigator === 'undefined' ? true : navigator.onLine !== false));
  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener('online', up);
    window.addEventListener('offline', down);
    return () => { window.removeEventListener('online', up); window.removeEventListener('offline', down); };
  }, []);
  return online;
}

/** Shown inside the shell while a page's code loads (header and navigation stay put). */
function PageLoading() {
  return (
    <div className="page-loading" role="status" aria-label={tr('s.loading')}>
      <div className="skeleton" style={{ height: 180, borderRadius: 24 }} />
      <div className="skeleton" style={{ height: 96, borderRadius: 20 }} />
      <div className="skeleton" style={{ height: 96, borderRadius: 20 }} />
    </div>
  );
}
