import { useEffect } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type PaymentIntent } from '@click/api';
import { Button, Icon } from '../../components/ui';
import { useAuth } from '../../auth/AuthProvider';
import { api } from '../../lib/api';
import { ProviderCheckout } from './ProviderCheckout';
import { formatMoney } from '../../lib/format';
import { useT } from '../../i18n';

/** Online methods a checkout may offer: only those the backend says a connected provider supports right now. */
export function useOnlineMethods() {
  const { status } = useAuth();
  const q = useQuery({ queryKey: ['payments', 'overview'], queryFn: api.money.payments.overview, enabled: status === 'authenticated', staleTime: 60_000 });
  return q.data?.onlineMethods ?? null;
}

export function OnlineMethodOptions({ value, onChange }: { value: string; onChange: (m: string) => void }) {
  const t = useT();
  const online = useOnlineMethods();
  if (!online) return null;
  if (!online.available) return <p className="small muted"><Icon name="shield" size={14} /> {online.note}</p>;
  return (
    <>
      {online.methods.map((m) => (
        <label key={m.code} className="option">
          <input type="radio" name="payment" checked={value === m.code} onChange={() => onChange(m.code)} />
          <div><strong>{m.label}</strong><div className="muted small">Pay on the payment provider’s page. Your order is placed once the payment is confirmed.</div></div>
        </label>
      ))}
      <p className="small muted"><Icon name="shield" size={14} /> {t('pay.safe')}</p>
    </>
  );
}

/** The "complete your payment" step for orders waiting on an online payment. It reads the payment state from the
 *  server (polling while pending) and only reports success once the provider's confirmation has been verified. */
export function PayOnline({ intent, onSettled, what = 'order' }: { intent: PaymentIntent; onSettled?: (status: PaymentIntent['status']) => void; what?: string }) {
  const qc = useQueryClient();
  const t = useT();
  const live = useQuery({
    queryKey: ['payments', 'intent', intent.reference], queryFn: () => api.money.payments.intent(intent.reference),
    initialData: intent, refetchInterval: (q) => (q.state.data?.status === 'pending' ? 4000 : false),
  });
  const decide = useMutation({
    mutationFn: (outcome: 'succeeded' | 'failed') => api.money.payments.sandbox(intent.reference, outcome),
    onSuccess: (d) => qc.setQueryData(['payments', 'intent', intent.reference], d),
  });
  const p = live.data;
  useEffect(() => {
    if (p.status !== 'pending') {
      qc.invalidateQueries({ queryKey: ['customer', 'orders'] });
      qc.invalidateQueries({ queryKey: ['customer', 'checkouts'] });
      qc.invalidateQueries({ queryKey: ['customer', 'wallet'] });
      onSettled?.(p.status);
    }
  }, [p.status, qc, onSettled]);

  if (p.status === 'succeeded') {
    return <div className="pay-online pay-online--ok" role="status"><Icon name="check" size={22} /><div><strong>{t('payon.received')}</strong><p className="small">{t(p.booking ? 'payon.doneBooking' : 'payon.doneOrder', { amount: formatMoney(p.amount), method: p.methodLabel })}</p></div></div>;
  }
  if (p.status === 'failed' || p.status === 'cancelled') {
    return <div className="pay-online pay-online--bad" role="alert"><Icon name="alert" size={22} /><div><strong>{p.status === 'failed' ? t('payon.failed') : t('payon.notCompleted')}</strong>
      <p className="small">{p.booking ? t('payon.failBooking') : t('payon.failOrder')} {t('payon.bankReturns')}</p></div></div>;
  }
  return (
    <section className="pay-online" aria-labelledby="pay-online-h">
      <div className="pay-online__head"><Icon name="card" size={22} /><div><strong id="pay-online-h">{t('payon.complete')}</strong>
        <p className="small">{t('payon.ref', { amount: formatMoney(p.amount), method: p.methodLabel })} <span className="mono">{p.reference}</span></p></div></div>
      {p.client?.provider === 'sandbox' ? (
        <>
          <p className="small pay-online__test"><Icon name="alert" size={14} /> {p.client.instructions}</p>
          {decide.isError && <p className="small" role="alert">{decide.error instanceof ApiError ? decide.error.message : 'The payment provider didn’t respond. Try again.'}</p>}
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <Button variant="secondary" loading={decide.isPending && decide.variables === 'failed'} onClick={() => decide.mutate('failed')}>{t('payon.decline')}</Button>
            <Button loading={decide.isPending && decide.variables === 'succeeded'} onClick={() => decide.mutate('succeeded')}>{t('payon.approve')}</Button>
          </div>
        </>
      ) : p.client ? <ProviderCheckout client={p.client} description={p.booking ? `Click. ${what}` : `Click. order ${p.orders.map((o) => o.number).join(', ')}`} />
        : <p className="small">{t('payon.window')}</p>}
      <p className="small muted">{t(p.booking ? 'payon.notPaidBooking' : 'payon.notPaidOrder', { time: new Date(p.expiresAt).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit' }) })}</p>
    </section>
  );
}
