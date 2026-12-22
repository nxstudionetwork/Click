import { tr } from '../../i18n';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../auth/AuthProvider';
import { Icon } from '../../components/ui';
import { api } from '../../lib/api';

/** Checkout's Rewards step. Points can't be spent directly on an order: they're redeemed for Click. Wallet credit,
 *  which then pays at checkout. This shows what this order will earn and what you can redeem — nothing invented. */
export function CheckoutRewards({ subtotal }: { subtotal: string | number }) {
  const { status } = useAuth();
  const q = useQuery({ queryKey: ['customer', 'rewards'], queryFn: api.money.rewards.get, enabled: status === 'authenticated', staleTime: 60_000 });
  if (!q.data) return null;
  const r = q.data;
  const earn = Math.floor((Number(subtotal) / 100) * r.rules.pointsPer100 * Number(r.tier.multiplier));
  const redeemable = r.catalog.filter((c) => c.available).sort((a, b) => b.pointsCost - a.pointsCost)[0];
  return (
    <section className="card card--pad stack" aria-labelledby="rw-h">
      <h3 id="rw-h"><Icon name="star" size={16} /> {tr('quick.rewards')}</h3>
      <p className="small">{tr('s.you_ll_earn_about')} <strong>{tr('s.c_n_points', { n: earn.toLocaleString('en-IN') })}</strong> {tr('s.c_when_delivered', { tier: r.tier.name, mult: r.tier.multiplier })}</p>
      <p className="small muted">{tr('s.c_you_have_points', { n: r.balance.toLocaleString('en-IN') })}{redeemable ? ` ${tr('s.c_redeem_for', { cost: redeemable.pointsCost.toLocaleString('en-IN'), title: redeemable.title })}` : ''}</p>
      {redeemable && <Link to="/rewards?tab=redeem" className="small" style={{ color: 'var(--c-brand)', fontWeight: 600 }}>{tr('s.redeem_points')}</Link>}
    </section>
  );
}
