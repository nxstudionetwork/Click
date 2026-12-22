import { tr } from '../i18n';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ErrorState, Icon, Skeleton } from '../components/ui';
import { MoneyHead, Pill, dateTimeOf, money, signed } from '../features/money/parts';
import { api } from '../lib/api';

/** One wallet ledger entry: what happened, the balance before and after, and where it came from. */
export function WalletEntryPage() {
  const { id = '' } = useParams();
  const q = useQuery({ queryKey: ['wallet', 'transaction', id], queryFn: () => api.money.wallet.transaction(id) });
  if (q.isError) return <div className="mn-page"><MoneyHead title={tr('s.transaction')} back="/wallet" /><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  if (!q.data) return <div className="mn-page"><MoneyHead title={tr('s.transaction')} back="/wallet" /><Skeleton height={160} radius={20} /><Skeleton height={220} /></div>;
  const t = q.data;
  const credit = t.direction === 'credit';
  return (
    <div className="mn-page">
      <MoneyHead title={tr('s.transaction')} back="/wallet" />
      <section className="mn-card mn-hero-amt">
        <span className="small mn-muted">{t.kindLabel}</span>
        <strong className={credit ? 'mn-ok' : ''}>{signed(t.amount)}</strong>
        <span>{t.description}</span>
        <Pill tone={t.status === 'completed' ? 'ok' : 'pending'}>{t.statusLabel}</Pill>
      </section>

      <section className="mn-card">
        <dl className="mn-dl">
          <div><dt>{tr('s.date')}</dt><dd>{dateTimeOf(t.createdAt)}</dd></div>
          <div><dt>{tr('s.reference')}</dt><dd className="mn-mono">{t.reference}</dd></div>
          <div><dt>{tr('s.from_to')}</dt><dd>{t.bucketLabel}</dd></div>
          <div><dt>{tr('s.balance_before')}</dt><dd>{money(t.balanceBefore)}</dd></div>
          <div><dt>{tr('s.balance_after')}</dt><dd>{money(t.balanceAfter)}</dd></div>
          {t.expiresAt && <div><dt>{t.credit?.expired ? tr('s.p_expired_on') : tr('s.valid_till')}</dt><dd>{dateTimeOf(t.expiresAt)}</dd></div>}
          {t.credit && <div><dt>{tr('s.credit_left')}</dt><dd>{money(t.credit.remaining)} <span className="small mn-muted">({money(t.credit.used)} used)</span></dd></div>}
          {t.fromCredit && <div><dt>{tr('s.paid_from')}</dt><dd><Link to={`/wallet/activity/${t.fromCredit.id}`} className="mn-link">{t.fromCredit.description}</Link></dd></div>}
          {t.topup && <div><dt>{tr('s.added_via')}</dt><dd>{t.topup.method.toUpperCase()} · <span className="mn-mono">{t.topup.providerReference}</span></dd></div>}
          {t.refund && <div><dt>{tr('s.refund_of')}</dt><dd>{money(t.refund.originalAmount)} paid by {t.refund.originalMethod} · {t.refund.statusLabel}</dd></div>}
          {t.reward && <div><dt>{tr('quick.rewards')}</dt><dd>{t.reward.points.toLocaleString('en-IN')} points → {t.reward.item}</dd></div>}
        </dl>
      </section>

      {t.service && (
        <div className="mn-list">
          {t.service.service !== 'wallet' && <Link to={t.service.link} className="mn-row"><span className="mn-row__icon"><Icon name="receipt" size={18} /></span>
            <span className="mn-row__text"><strong>{t.service.label}</strong><span className="small mn-muted">{t.service.reference}</span></span><Icon name="right" size={16} /></Link>}
          <Link to={`/account/payments/${t.service.paymentId}`} className="mn-row"><span className="mn-row__icon"><Icon name="card" size={18} /></span>
            <span className="mn-row__text"><strong>{tr('s.payment_details')}</strong><span className="small mn-muted">{tr('s.breakdown_refunds_and_receipt')}</span></span><Icon name="right" size={16} /></Link>
        </div>
      )}

      <div className="mn-list">
        {t.tickets.map((x) => (
          <Link key={x.id} to={`/help/tickets/${x.id}`} className="mn-row"><span className="mn-row__icon"><Icon name="help" size={18} /></span>
            <span className="mn-row__text"><strong>Support request {x.reference}</strong><span className="small mn-muted">{x.status.replace('_', ' ')}</span></span><Icon name="right" size={16} /></Link>
        ))}
        <Link to={`/help/new?category=wallet&related=wallet_transaction:${t.id}`} className="mn-row"><span className="mn-row__icon"><Icon name="alert" size={18} /></span>
          <span className="mn-row__text"><strong>{tr('s.report_a_problem_with_this_transacti')}</strong><span className="small mn-muted">{tr('s.it_s_attached_to_your_request_automa')}</span></span><Icon name="right" size={16} /></Link>
      </div>
    </div>
  );
}
