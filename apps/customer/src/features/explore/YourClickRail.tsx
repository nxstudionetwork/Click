import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../auth/AuthProvider';
import { Icon, type IconName } from '../../components/ui';
import type { Theme } from '../../config/services';
import { tr } from '../../i18n';
import type { Key } from '../../i18n/en';
import { api } from '../../lib/api';
import { formatMoney } from '../../lib/format';
import { useWallet } from '../wallet/useWallet';

function Card({ to, theme, icon, title, value, label }: { to: string; theme: Theme; icon: IconName; title: string; value: ReactNode; label?: string }) {
  return (
    <Link to={to} className="ycard" data-theme={theme} aria-label={label}>
      <span className="ycard__icon"><Icon name={icon} size={22} /></span>
      <span className="ycard__title">{title}</span>
      <span className="ycard__value">{value}</span>
      <Icon name="right" size={18} className="ycard__go" />
    </Link>
  );
}

const Loading = () => <span className="skeleton ycard__skel" aria-hidden="true" />;

/**
 * "Your Click.": big, short cards in a sideways-scrolling rail (snaps card by card; arrows on wider screens).
 * Every figure is the customer's own, from the server: wallet credits (hidden until asked), reward points, live offers.
 */
export function YourClickRail() {
  const { status } = useAuth();
  const signedIn = status === 'authenticated';
  const [showBalance, setShowBalance] = useState(false);
  const wallet = useWallet(signedIn);
  const rewards = useQuery({ queryKey: ['customer', 'rewards'], queryFn: api.customer.rewards, enabled: signedIn });
  const offers = useQuery({ queryKey: ['offers', 'all'], queryFn: () => api.catalog.offers() });

  const rail = useRef<HTMLDivElement>(null);
  const [edge, setEdge] = useState({ start: true, end: false });
  useEffect(() => {
    const el = rail.current;
    if (!el) return;
    const update = () => setEdge({ start: el.scrollLeft <= 4, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 4 });
    update();
    el.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);
    return () => { el.removeEventListener('scroll', update); window.removeEventListener('resize', update); };
  }, []);
  const move = (dir: 1 | -1) => rail.current?.scrollBy({ left: dir * rail.current.clientWidth * 0.8, behavior: 'smooth' });

  const balance = wallet.data ? formatMoney(wallet.data.balance, wallet.data.currency) : '';
  const offerCount = offers.data?.count ?? offers.data?.results.length ?? 0;
  const t = (k: Key, vars?: Record<string, string | number>) => tr(k, vars);

  return (
    <div className={`yrail ${edge.start ? 'is-start' : ''} ${edge.end ? 'is-end' : ''}`}>
      <button type="button" className="yrail__arrow yrail__arrow--prev" aria-label={t('s.rail_prev')} onClick={() => move(-1)} disabled={edge.start}><Icon name="back" size={18} /></button>
      <div ref={rail} className="yrail__track" role="list" aria-label={t('s.rail_label')}>
        <div role="listitem" className="ycard-wrap">
          <Card to="/wallet" theme="wallet" icon="wallet" title={t('s.rail_wallet')}
            value={!signedIn ? t('s.open_wallet') : wallet.isPending ? <Loading /> : wallet.isError ? t('s.open_wallet') : showBalance ? balance : '₹ ••••'} />
          {wallet.data && (
            <button type="button" className="ycard__reveal" aria-pressed={showBalance} aria-label={showBalance ? t('s.rail_hide_balance') : t('s.rail_show_balance')} onClick={() => setShowBalance((v) => !v)}>
              <Icon name={showBalance ? 'eyeOff' : 'eye'} size={14} />
            </button>
          )}
        </div>
        <div role="listitem" className="ycard-wrap">
          <Card to="/rewards" theme="rewards" icon="star" title={t('s.rail_rewards')}
            value={!signedIn || rewards.isError ? t('s.rail_view_rewards') : rewards.isPending ? <Loading /> : t('s.rail_points', { n: rewards.data.balance.toLocaleString('en-IN') })} />
        </div>
        <div role="listitem" className="ycard-wrap">
          <Card to="/activity" theme="activity" icon="history" title={t('s.rail_activity')} value={t('s.rail_orders_bookings')} />
        </div>
        <div role="listitem" className="ycard-wrap">
          <Card to="/offers" theme="offers" icon="tag" title={t('s.rail_offers')}
            value={offers.isPending ? <Loading /> : offers.isError ? t('s.rail_see_offers') : offerCount === 0 ? t('s.rail_none_now') : t('s.rail_live', { n: offerCount })} />
        </div>
        <div role="listitem" className="ycard-wrap">
          <Card to="/referrals" theme="rewards" icon="gift" title={t('s.rail_refer')} value={t('s.rail_invite')} />
        </div>
        <div role="listitem" className="ycard-wrap">
          <Card to="/gift-cards" theme="offers" icon="gift" title={t('s.rail_gifts')} value={t('s.rail_gift_hint')} />
        </div>
      </div>
      <button type="button" className="yrail__arrow yrail__arrow--next" aria-label={t('s.rail_next')} onClick={() => move(1)} disabled={edge.end}><Icon name="right" size={18} /></button>
    </div>
  );
}
