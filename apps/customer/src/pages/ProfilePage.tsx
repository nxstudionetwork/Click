import { tr } from '../i18n';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { maskPhone } from '@click/phone-auth';
import { useAuth } from '../auth/AuthProvider';
import { Button, Icon, Sheet, type IconName } from '../components/ui';
import type { Theme } from '../config/services';
import { ProfileBadges } from '../features/profile/ProfileBadges';
import { ProfileIdentity } from '../features/profile/ProfileIdentity';
import { DeleteAccount } from '../features/profile/DeleteAccount';
import { api } from '../lib/api';

interface Row { to: string; title: string; hint: string; icon: IconName; theme: Theme; badge?: number }

/**
 * Profile: the customer's identity and personal account. A dedicated page with its own header (no app header,
 * search, location or bottom navigation). Identity comes from /me (the backend resolves the signed-in customer);
 * counts come from /customer/profile/summary, and detail pages load their own data when opened.
 */
export function ProfilePage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const summary = useQuery({ queryKey: ['customer', 'profile', 'summary'], queryFn: api.customer.profileSummary });
  const [securityOpen, setSecurityOpen] = useState(false);
  const [logoutOpen, setLogoutOpen] = useState(false);
  const back = () => (window.history.state?.idx > 0 ? navigate(-1) : navigate('/'));

  // Everything the customer has ordered or booked, by service.
  const activity: Row[] = [
    { to: '/orders', get title() { return tr('quick.orders'); }, get hint() { return tr('s.k_food_groceries_shop_and_pharma'); }, icon: 'bag', theme: 'food' },
    { to: '/activity?category=ride', get title() { return tr('quick.rides'); }, get hint() { return tr('s.k_trips_and_receipts'); }, icon: 'ride', theme: 'ride' },
    { to: '/parcels/history', get title() { return tr('quick.parcels'); }, get hint() { return tr('s.k_sent_received_and_store_pickups'); }, icon: 'parcel', theme: 'parcel' },
    { to: '/bookings/mine', get title() { return tr('quick.bookings'); }, get hint() { return tr('s.k_shows_places_and_experiences'); }, icon: 'ticket', theme: 'bookings' },
    { to: '/hotels/bookings', get title() { return tr('s.k_hotel_stays'); }, get hint() { return tr('s.k_upcoming_and_past_stays'); }, icon: 'hotel', theme: 'hotels' },
    { to: '/travel/bookings', get title() { return tr('s.k_trips'); }, get hint() { return tr('s.k_bus_train_and_flight_tickets'); }, icon: 'bus', theme: 'travel' },
    { to: '/services/bookings', get title() { return tr('s.service_bookings'); }, get hint() { return tr('s.k_professionals_you_booked'); }, icon: 'wrench', theme: 'services' },
    { to: '/events/mine', get title() { return tr('s.events'); }, get hint() { return tr('s.k_plans_quotes_and_bookings'); }, icon: 'gift', theme: 'events' },
  ];
  const account: Row[] = [
    { to: '/account/card', get title() { return tr('s.k_my_click_id_card'); }, get hint() { return tr('s.k_your_digital_click_identity'); }, icon: 'card', theme: 'default' },
    { to: '/account/addresses', get title() { return tr('s.addresses'); }, hint: summary.data ? `${summary.data.addresses} saved` : tr('account.addressesHint'), icon: 'pin', theme: 'grocery' },
    { to: '/account/payments', get title() { return tr('wal.payments'); }, get hint() { return tr('s.k_payment_methods_and_history'); }, icon: 'card', theme: 'wallet' },
    { to: '/account/invoices', get title() { return tr('quick.invoices'); }, get hint() { return tr('s.k_invoices_for_your_orders_and_bookings'); }, icon: 'receipt', theme: 'wallet' },
    { to: '/account/reviews', get title() { return tr('s.reviews_ratings'); }, get hint() { return tr('s.k_rate_what_you_bought_and_booked'); }, icon: 'star', theme: 'rewards' },
    { to: '/gift-cards/mine', get title() { return tr('s.gift_cards'); }, get hint() { return tr('s.k_cards_you_received_and_sent'); }, icon: 'gift', theme: 'offers' },
    { to: '/safety', get title() { return tr('s.safety_center'); }, get hint() { return tr('s.k_emergency_help_reports_and_account_saf'); }, icon: 'shield', theme: 'ride' },
    { to: '/notifications', get title() { return tr('account.notifications'); }, get hint() { return tr('s.k_updates_about_orders_and_rewards'); }, icon: 'bell', theme: 'parcel', badge: summary.data?.unreadNotifications },
    { to: '/settings', get title() { return tr('settings.title'); }, get hint() { return tr('s.k_profile_appearance_and_privacy'); }, icon: 'settings', theme: 'profile' },
    { to: '/help', get title() { return tr('s.help_amp_support'); }, get hint() { return tr('s.k_faqs_and_support_requests'); }, icon: 'help', theme: 'services' },
  ];

  // Completeness counts only things the customer can actually do in the app and that genuinely help.
  const checks = [!!user?.avatarUrl, !!user?.phoneVerified, (summary.data?.addresses ?? 0) > 0];
  const complete = Math.round((checks.filter(Boolean).length / checks.length) * 100);
  const needsAddress = summary.data?.addresses === 0;

  return (
    <div className="profile" data-theme="profile">
      <header className="profile__head">
        <button type="button" className="icon-btn" aria-label={tr('common.back')} onClick={back}><Icon name="back" /></button>
        <h1>{tr('account.profile')}</h1>
        <span className="profile__head-spacer" aria-hidden="true" />
      </header>

      <main className="profile__main" id="main">
        <ProfileIdentity />

        {summary.isSuccess && complete < 100 && (
          <div className="pcomplete">
            <span className="pcomplete__text"><strong>Profile {complete}% complete</strong>
              <span>{!user?.avatarUrl ? tr('s.p_tap_your_photo_above_to_add') : tr('s.p_add_an_address_for_faster_checkout')}</span></span>
            <span className="pcomplete__bar" role="progressbar" aria-valuenow={complete} aria-valuemin={0} aria-valuemax={100} aria-label={tr('s.profile_completeness')}><span style={{ width: `${complete}%` }} /></span>
            {needsAddress && <Link to="/account/addresses" className="btn btn--secondary btn--sm">{tr('s.add_address')}</Link>}
          </div>
        )}

        {summary.isError ? (
          <div className="hstate" role="alert">
            <span className="hstate__icon hstate__icon--error"><Icon name="alert" size={18} /></span>
            <div><strong>{tr('s.we_couldn_t_load_your_profile')}</strong><span>{tr('s.your_details_are_safe_please_try_aga')}</span></div>
            <button className="btn btn--outline btn--sm" onClick={() => summary.refetch()}>{tr('common.retry')}</button>
          </div>
        ) : (
          <section aria-labelledby="yours-h" className="profile__sec">
            <h2 id="yours-h" className="profile__h">{tr('explore.yours')}</h2>
            <ProfileBadges summary={summary} />
          </section>
        )}

        <section aria-labelledby="activity-h" className="profile__sec">
          <h2 id="activity-h" className="profile__h">{tr('s.orders_amp_bookings')}</h2>
          <nav className="prows prows--grid" aria-labelledby="activity-h">
            {activity.map((r) => (
              <Link key={r.to} to={r.to} className="prow" data-theme={r.theme}>
                <span className="prow__icon"><Icon name={r.icon} size={19} /></span>
                <span className="prow__text"><strong>{r.title}</strong><span>{r.hint}</span></span>
                <Icon name="right" size={18} className="prow__chev" />
              </Link>
            ))}
          </nav>
        </section>

        <section aria-labelledby="account-h" className="profile__sec">
          <h2 id="account-h" className="profile__h">{tr('explore.account')}</h2>
          <nav className="prows" aria-labelledby="account-h">
            {account.map((r) => (
              <Link key={r.to} to={r.to} className="prow" data-theme={r.theme}>
                <span className="prow__icon"><Icon name={r.icon} size={19} /></span>
                <span className="prow__text"><strong>{r.title}</strong><span>{r.hint}</span></span>
                {!!r.badge && <span className="prow__badge" aria-label={`${r.badge} unread`}>{r.badge > 99 ? '99+' : r.badge}</span>}
                <Icon name="right" size={18} className="prow__chev" />
              </Link>
            ))}
          </nav>
        </section>

        <section aria-labelledby="security-h" className="profile__sec">
          <h2 id="security-h" className="profile__h">{tr('s.security')}</h2>
          <div className="prows">
            <button type="button" className="prow" data-theme="profile" onClick={() => setSecurityOpen(true)}>
              <span className="prow__icon"><Icon name="shield" size={19} /></span>
              <span className="prow__text"><strong>{tr('s.security')}</strong><span>{tr('s.how_you_sign_in_and_this_device_s_se')}</span></span>
              <Icon name="right" size={18} className="prow__chev" />
            </button>
            <button type="button" className="prow prow--logout" onClick={() => setLogoutOpen(true)}>
              <span className="prow__icon"><Icon name="logout" size={19} /></span>
              <span className="prow__text"><strong>{tr('account.logout')}</strong><span>{tr('s.sign_out_of_click_on_this_device')}</span></span>
            </button>
          </div>
        </section>

        <footer className="profile__brand">
          <span className="brand__word">Click<span className="brand__dot">.</span></span>
          <span>{tr('s.a_venture_of_ifx_group')}</span>
        </footer>
      </main>

      <SecuritySheet open={securityOpen} onClose={() => setSecurityOpen(false)} onLogout={() => { setSecurityOpen(false); setLogoutOpen(true); }} />
      <LogoutDialog open={logoutOpen} onClose={() => setLogoutOpen(false)} />
    </div>
  );
}

function SecuritySheet({ open, onClose, onLogout }: { open: boolean; onClose: () => void; onLogout: () => void }) {
  const { user } = useAuth();
  return (
    <Sheet open={open} onClose={onClose} label={tr('s.security')}>
      <div className="psheet">
        <h2>{tr('s.security')}</h2>
        <dl className="psec">
          <div><dt>{tr('s.sign_in_method')}</dt><dd>{tr('s.one_time_code_sent_to_your_phone')}</dd></div>
          {user?.phone && <div><dt>{tr('s.verified_phone')}</dt><dd>{maskPhone(user.phone.replace(/[^\d+]/g, ''))}{user.phoneVerified ? ' · verified' : ''}</dd></div>}
          <div><dt>{tr('s.this_device')}</dt><dd>{tr('s.signed_in_until_you_log_out_your_ses')}</dd></div>
        </dl>
        <p className="small muted">{tr('s.changing_your_phone_number_needs_a_f')} <Link to="/safety" onClick={onClose}>{tr('s.safety_center')}</Link>.</p>
        <div className="row" style={{ flexWrap: 'wrap' }}>
          <Link to="/help/new?category=account" className="btn btn--outline" onClick={onClose}>{tr('wal.contact')}</Link>
          <Button variant="ghost" onClick={onLogout}>{tr('account.logout')}</Button>
        </div>
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 12 }}><DeleteAccount onDone={onClose} /></div>
      </div>
    </Sheet>
  );
}

function LogoutDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  async function confirm() {
    setBusy(true);
    await logout();
    // Replace history so Back can't return to protected pages; they redirect to sign in anyway.
    navigate('/login', { replace: true });
  }
  return (
    <Sheet open={open} onClose={onClose} label={tr('s.log_out_of_click')}>
      <div className="psheet" role="alertdialog" aria-labelledby="logout-h" aria-describedby="logout-d">
        <h2 id="logout-h">{tr('s.log_out_of_click')}</h2>
        <p id="logout-d" className="muted">{tr('s.you_ll_need_to_sign_in_again_to_acce')}</p>
        <div className="row"><Button variant="outline" onClick={onClose} disabled={busy}>{tr('common.cancel')}</Button><Button variant="danger" onClick={confirm} loading={busy}>{tr('account.logout')}</Button></div>
      </div>
    </Sheet>
  );
}
