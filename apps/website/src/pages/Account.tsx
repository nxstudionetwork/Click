import { Link, Navigate, useLocation } from 'react-router-dom';
import { ClickMark, Icon } from '@click/ui';
import { initials, useAuth } from '../auth/AuthProvider';
import { SERVICES } from '../content/services';
import { appLink, partnerLink } from '../lib/config';
import { vars } from '../lib/style';
import { maskPhone } from '@click/phone-auth';

/** The signed-in visitor's home on the website: their Click ID and the way into the app. */
export function AccountPage() {
  const { status, user, logout, signedOut } = useAuth();
  const welcome = (useLocation().state as { welcome?: boolean } | null)?.welcome;

  if (status === 'loading') return <section className="page-hero page-hero--short"><div className="container"><div className="acct-skeleton" aria-busy="true" aria-label="Loading your account" /></div></section>;
  if (status !== 'authenticated' || !user) return <Navigate to={signedOut ? '/' : '/login?next=/account'} replace />;

  const first = user.fullName.split(' ')[0];
  const isCustomer = user.roles.includes('customer') || !!user.customerCode;
  const isPartner = user.roles.includes('partner');

  return (
    <>
      <section className="page-hero page-hero--short">
        <div className="hero-glow" aria-hidden="true" />
        <div className="container acct-hero">
          <div className="acct-hero__who">
            <span className="acct-avatar">{user.avatarUrl ? <img src={user.avatarUrl} alt="" /> : initials(user.fullName)}</span>
            <div>
              <p className="eyebrow eyebrow--dark">{welcome ? 'Welcome back' : 'Your account'}</p>
              <h1 className="display">Hi, {first}.</h1>
            </div>
          </div>
          <div className="id-card id-card--hero">
            <div className="id-card__top"><ClickMark size={34} /><span>Click ID</span></div>
            <div className="id-card__name">{user.fullName}</div>
            {user.customerCode ? <div className="id-card__code">{user.customerCode}</div> : <div className="id-card__code" aria-hidden="true" />}
            <div className="id-card__row"><span><Icon name="check" size={14} /> {user.phoneVerified ? 'Phone verified' : 'Phone'}</span><span>{maskPhone(user.phone)}</span></div>
          </div>
        </div>
      </section>

      <section className="section section--tight">
        <div className="container acct-grid">
          <a href={appLink('/')} className="acct-card acct-card--primary">
            <Icon name="grid" size={26} /><h2 className="h4">Open Click.</h2><p>Order, ride, book and track everything in the Click. app. You’re already signed in.</p>
            <span className="arrow-link arrow-link--light">Open the app<Icon name="right" size={16} /></span>
          </a>
          <a href={appLink('/activity')} className="acct-card"><Icon name="history" size={24} /><h2 className="h4">Activity</h2><p>Your orders, trips, tickets and bookings.</p></a>
          <a href={appLink('/wallet')} className="acct-card"><Icon name="wallet" size={24} /><h2 className="h4">Wallet</h2><p>Refunds, cashback and credits.</p></a>
          <a href={appLink('/rewards')} className="acct-card"><Icon name="star" size={24} /><h2 className="h4">Rewards</h2><p>Points, tiers and missions.</p></a>
          <a href={appLink('/settings')} className="acct-card"><Icon name="settings" size={24} /><h2 className="h4">Profile & settings</h2><p>Addresses, notifications, privacy and account deletion.</p></a>
          <a href={appLink('/help')} className="acct-card"><Icon name="help" size={24} /><h2 className="h4">Help & Support</h2><p>Get help with an order or booking.</p></a>
        </div>
      </section>

      {isCustomer && (
        <section className="section section--mist section--tight">
          <div className="container">
            <h2 className="h3">Jump straight in</h2>
            <div className="chip-row chip-row--left">
              {SERVICES.map((s) => <a key={s.id} href={appLink(s.appPath)} className="svc-chip" style={vars({ '--c': s.color })}><Icon name={s.icon} size={18} />{s.name}</a>)}
            </div>
          </div>
        </section>
      )}

      <section className="section section--tight">
        <div className="container acct-foot">
          <div className="partner-strip">
            <span className="partner-strip__icon"><Icon name="store" size={26} /></span>
            <div><h2 className="h4">{isPartner ? 'Your partner workspace' : 'Have a business?'}</h2><p>{isPartner ? 'Manage orders, bookings and payouts in Click. Partner.' : 'List it on Click. with the same phone number.'}</p></div>
            {isPartner ? <a href={partnerLink('/')} className="cta">Open Click. Partner</a> : <Link to="/partners" className="cta">Partner with Click.</Link>}
          </div>
          <button type="button" className="cta cta--outline" onClick={() => void logout()}><Icon name="logout" size={18} /> Sign out</button>
        </div>
      </section>
    </>
  );
}
