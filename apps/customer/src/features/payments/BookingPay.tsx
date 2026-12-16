import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import type { PaymentIntent } from '@click/api';
import { Button, Icon } from '../../components/ui';
import { useWallet } from '../wallet/useWallet';
import { formatMoney } from '../../lib/format';
import { PayOnline, useOnlineMethods } from './OnlinePay';
import { useT } from '../../i18n';
import { withParts } from '../../i18n/parts';

const WHAT: Record<string, 'held.what.booking' | 'held.what.stay' | 'held.what.trip' | 'held.what.event'> = {
  booking: 'held.what.booking', stay: 'held.what.stay', trip: 'held.what.trip', 'event booking': 'held.what.event',
};

export type PayMethod = 'wallet' | 'upi' | 'card' | 'netbanking';
const ONLINE_HINT = { upi: 'pay.upiHint', card: 'pay.cardHint', netbanking: 'pay.netbankingHint' } as const;

/**
 * How to pay for a booking: the Click. Wallet (with its balance) and the online methods the server says a connected
 * provider supports right now. When the wallet can't cover the total, the first online method is suggested instead.
 */
export function PayMethodPicker({ total, value, onChange, name = 'pay-method' }: { total: string | number; value: PayMethod; onChange: (m: PayMethod) => void; name?: string }) {
  const t = useT();
  const wallet = useWallet();
  const online = useOnlineMethods();
  const balance = wallet.data ? Number(wallet.data.balance) : null;
  const short = balance != null && balance < Number(total);
  const methods = online?.available ? online.methods : [];
  const overview = useQueryClient().getQueryData<{ defaultMethod?: string }>(['payments', 'overview']);
  const preferred = overview?.defaultMethod;
  // Start on the customer's saved default (Account → Payments) when it's offered here; otherwise suggest a method that
  // can actually pay: online when the wallet is short.
  useEffect(() => {
    if (value !== 'wallet') return;
    if (preferred && preferred !== 'wallet' && methods.some((m) => m.code === preferred)) onChange(preferred as PayMethod);
    else if (short && methods[0]) onChange(methods[0].code as PayMethod);
  }, [short, methods.length, preferred]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="paypick" role="radiogroup" aria-label={t('pay.how')}>
      <label className={`paypick__opt${value === 'wallet' ? ' is-on' : ''}`}>
        <input type="radio" name={name} checked={value === 'wallet'} onChange={() => onChange('wallet')} />
        <span className="paypick__icon"><Icon name="wallet" size={18} /></span>
        <span className="paypick__text"><strong>{t('pay.wallet')}</strong>
          <span className={short ? 'paypick__warn' : ''}>{balance == null ? t('pay.chargedOnConfirm') : t(short ? 'pay.balanceShort' : 'pay.balance', { amount: formatMoney(String(balance)) })}</span></span>
      </label>
      {methods.map((m) => (
        <label key={m.code} className={`paypick__opt${value === m.code ? ' is-on' : ''}`}>
          <input type="radio" name={name} checked={value === m.code} onChange={() => onChange(m.code as PayMethod)} />
          <span className="paypick__icon"><Icon name={m.code === 'upi' ? 'phone' : m.code === 'card' ? 'card' : 'building'} size={18} /></span>
          <span className="paypick__text"><strong>{m.label}</strong><span>{m.code in ONLINE_HINT ? t(ONLINE_HINT[m.code as keyof typeof ONLINE_HINT]) : t('pay.onlineHint')}</span></span>
        </label>
      ))}
      {online && !online.available && <p className="small muted paypick__note"><Icon name="shield" size={14} /> {online.note}</p>}
      {methods.length > 0 && <p className="small muted paypick__note"><Icon name="shield" size={14} /> {t('pay.safe')}</p>}
    </div>
  );
}

/**
 * A held booking waiting for payment: countdown, method choice, pay, and — for UPI / card / net banking — the live
 * payment panel. The booking is confirmed only when the server has the provider's verified confirmation.
 */
export function HeldBookingPayment({ total, holdExpiresAt, message, intent, paying, onPay, onSettled, what = 'booking' }: {
  total: string; holdExpiresAt: string; message?: string; intent?: PaymentIntent | null; paying: boolean;
  onPay: (method: PayMethod) => void; onSettled: () => void; what?: string;
}) {
  const t = useT();
  const [method, setMethod] = useState<PayMethod>('wallet');
  const [left, setLeft] = useState(() => Math.max(0, new Date(holdExpiresAt).getTime() - Date.now()));
  useEffect(() => {
    const t = setInterval(() => {
      const l = Math.max(0, new Date(holdExpiresAt).getTime() - Date.now());
      setLeft(l);
      if (!l) { clearInterval(t); onSettled(); }
    }, 1000);
    return () => clearInterval(t);
  }, [holdExpiresAt, onSettled]);
  const mm = Math.floor(left / 60000), ss = Math.floor((left % 60000) / 1000);

  return (
    <section className="heldpay" aria-labelledby="heldpay-h">
      <div className="heldpay__head">
        <span className="heldpay__icon"><Icon name="clock" size={20} /></span>
        <div>
          <h2 id="heldpay-h">{t('held.title', { what: t(WHAT[what] ?? 'held.what.booking') })}</h2>
          <p className="small">{message ? `${message} ` : ''}{withParts(t('held.heldFor'), { time: <strong aria-live="off">{mm}:{String(ss).padStart(2, '0')}</strong> })}</p>
        </div>
      </div>
      {intent && intent.status === 'pending' ? (
        <PayOnline intent={intent} what={what} onSettled={onSettled} />
      ) : (
        <>
          {intent && intent.status !== 'succeeded' && <PayOnline intent={intent} what={what} />}
          <PayMethodPicker total={total} value={method} onChange={setMethod} name="heldpay-method" />
          <Button block loading={paying} onClick={() => onPay(method)}>{t('pay.amount', { amount: formatMoney(total) })}</Button>
        </>
      )}
    </section>
  );
}
