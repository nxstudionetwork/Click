import { useEffect, useRef, useState, type RefObject } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { Icon, Logo } from '@click/ui';
import { initials, useAuth } from '../auth/AuthProvider';
import { CUSTOMER } from '../lib/config';
import { vars } from '../lib/style';

const PRIMARY = [
  { to: '/services', label: 'Explore' },
  { to: '/partners', label: 'Partners' },
];
const COMPANY = [
  { to: '/about', label: 'About Click.', line: 'Our story, vision and IFX Group' },
  { to: '/about#team', label: 'Our Team', line: 'The people building Click.' },
  { to: '/about#careers', label: 'Join Click.', line: 'Work with us' },
  { to: '/safety', label: 'Trust & safety', line: 'How we keep you safe' },
  { to: '/faq', label: 'FAQ', line: 'Quick answers' },
];

function useOutside(ref: RefObject<HTMLElement | null>, open: boolean, close: () => void) {
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) close(); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [ref, open, close]);
}

export function Header() {
  const { pathname, hash } = useLocation();
  const { status, user, logout } = useAuth();
  const [scrolled, setScrolled] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [company, setCompany] = useState(false);
  const [account, setAccount] = useState(false);
  const companyRef = useRef<HTMLDivElement>(null);
  const accountRef = useRef<HTMLDivElement>(null);
  useOutside(companyRef, company, () => setCompany(false));
  useOutside(accountRef, account, () => setAccount(false));

  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 12);
    on();
    window.addEventListener('scroll', on, { passive: true });
    return () => window.removeEventListener('scroll', on);
  }, []);
  // Close menus on navigation.
  useEffect(() => { setDrawer(false); setCompany(false); setAccount(false); }, [pathname, hash]);
  useEffect(() => {
    document.body.classList.toggle('no-scroll', drawer);
    if (!drawer) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setDrawer(false); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [drawer]);

  const companyActive = ['/about', '/safety', '/faq'].some((p) => pathname.startsWith(p));
  const solid = scrolled || drawer;

  return (
    <>
    <header className={`site-header ${solid ? 'site-header--solid' : ''}`}>
      <a className="skip-link" href="#main">Skip to content</a>
      <div className="container site-header__bar">
        <Link to="/" className="site-header__logo" aria-label="Click. home"><Logo tone={solid ? 'light' : 'dark'} size={34} /></Link>

        <nav className="site-nav" aria-label="Main">
          {PRIMARY.map((l) => <NavLink key={l.to} to={l.to} className="site-nav__link">{l.label}</NavLink>)}
          <div className="site-nav__group" ref={companyRef}>
            <button type="button" className={`site-nav__link ${companyActive ? 'active' : ''}`} aria-expanded={company} aria-controls="company-menu"
              onClick={() => setCompany((v) => !v)}>
              Company <Icon name="chevron" size={16} className={`chev ${company ? 'chev--up' : ''}`} />
            </button>
            <div id="company-menu" className={`menu ${company ? 'menu--open' : ''}`} hidden={!company}>
              {COMPANY.map((c) => (
                <Link key={c.to} to={c.to} className="menu__item"><strong>{c.label}</strong><span>{c.line}</span></Link>
              ))}
            </div>
          </div>
          <NavLink to="/download" className="site-nav__link">Download</NavLink>
          <NavLink to="/contact" className="site-nav__link">Contact</NavLink>
        </nav>

        <div className="site-header__actions">
          {status === 'authenticated' && user ? (
            <div className="site-nav__group" ref={accountRef}>
              <button type="button" className="avatar-btn" aria-expanded={account} aria-controls="account-menu" onClick={() => setAccount((v) => !v)}
                aria-label={`Account menu for ${user.fullName}`}>
                {user.avatarUrl ? <img src={user.avatarUrl} alt="" /> : <span>{initials(user.fullName)}</span>}
              </button>
              <div id="account-menu" className={`menu menu--right ${account ? 'menu--open' : ''}`} hidden={!account}>
                <div className="menu__head"><strong>{user.fullName}</strong>{user.customerCode && <span>{user.customerCode}</span>}</div>
                <Link to="/account" className="menu__item menu__item--row"><Icon name="user" size={18} /> Your account</Link>
                <a href={CUSTOMER.home} className="menu__item menu__item--row"><Icon name="grid" size={18} /> Open Click.</a>
                <button type="button" className="menu__item menu__item--row" onClick={() => void logout()}><Icon name="logout" size={18} /> Sign out</button>
              </div>
            </div>
          ) : (
            <>
              <Link to="/login" className="btn-link hide-sm">Log in</Link>
              <a href={CUSTOMER.home} className="cta cta--sm">Use Click.</a>
            </>
          )}
          <button type="button" className="burger" aria-label={drawer ? 'Close menu' : 'Open menu'} aria-expanded={drawer} aria-controls="drawer"
            onClick={() => setDrawer((v) => !v)}>
            <span /><span /><span />
          </button>
        </div>
      </div>
    </header>

    {/* Outside <header>: its backdrop-filter would otherwise become the containing block of this fixed panel. */}
    <div id="drawer" className={`drawer ${drawer ? 'drawer--open' : ''}`} hidden={!drawer}>
        <nav aria-label="Mobile" className="drawer__nav">
          {[...PRIMARY, ...COMPANY, { to: '/download', label: 'Download' }, { to: '/contact', label: 'Contact' }].map((l, i) => (
            l.to.includes('#')
              ? <Link key={l.to} to={l.to} className="drawer__link" style={vars({ '--i': i })}>{l.label}<Icon name="right" size={18} /></Link>
              : <NavLink key={l.to} to={l.to} end className="drawer__link" style={vars({ '--i': i })}>{l.label}<Icon name="right" size={18} /></NavLink>
          ))}
        </nav>
        <div className="drawer__foot">
          {status === 'authenticated' ? (
            <>
              <Link to="/account" className="cta cta--block">Your account</Link>
              <a href={CUSTOMER.home} className="cta cta--ghost-dark cta--block">Open Click.</a>
            </>
          ) : (
            <>
              <a href={CUSTOMER.home} className="cta cta--block">Use Click.</a>
              <div className="drawer__pair">
                <Link to="/signup" className="cta cta--ghost-dark cta--block">Create account</Link>
                <Link to="/login" className="cta cta--ghost-dark cta--block">Log in</Link>
              </div>
            </>
          )}
        </div>
    </div>
    </>
  );
}
