import { tr } from '../i18n';
import { useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { Button, ErrorState, Icon, Skeleton, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { fmtDay, fmtSlot } from '../features/bookings/parts';
import { useWallet, walletKey } from '../features/wallet/useWallet';
import { PayMethodPicker, type PayMethod } from '../features/payments/BookingPay';
import { api } from '../lib/api';
import { ClaimedCodes } from '../features/offers/ClaimedCodes';
import { formatMoney } from '../lib/format';

const newKey = () => (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`);

/** Booking summary → visitor details → Pay & book. Prices, places left, offer and tax are re-checked on the server; a
 *  changed price must be confirmed; a free darshan registration confirms without payment. */
export function ExperienceBookPage() {
  useThemeOverride('bookings');
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const { user } = useAuth();
  const wallet = useWallet();
  const tickets = useMemo(() => Object.fromEntries((sp.get('tickets') ?? '').split(',').filter(Boolean).map((x) => { const [v, n] = x.split(':'); return [v!, Number(n) || 0]; })), [sp]);
  const [coupon, setCoupon] = useState('');
  const [applied, setApplied] = useState('');
  const input = { offeringId: sp.get('offering') ?? '', visitDate: sp.get('date') ?? '', slotTime: sp.get('slot'), tickets, pickupPoint: sp.get('pickup') ?? undefined, coupon: applied || undefined };
  const review = useQuery({ queryKey: ['bookings', 'review', input], queryFn: () => api.bookings.review(input), enabled: !!input.offeringId, retry: false });
  const [lead, setLead] = useState({ name: user?.fullName ?? '', phone: user?.phone ?? '', email: user?.email ?? '' });
  const [names, setNames] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const idem = useRef(newKey());
  const [method, setMethod] = useState<PayMethod>('wallet');
  const book = useMutation({
    mutationFn: () => api.bookings.book({ ...input, leadName: lead.name.trim(), leadPhone: lead.phone.trim(), leadEmail: lead.email.trim(),
      visitorNames: names.split(',').map((x) => x.trim()).filter(Boolean), paymentMethod: method, expectedTotal: review.data?.total ?? null, idempotencyKey: idem.current }),
    onSuccess: (b) => {
      qc.invalidateQueries({ queryKey: ['bookings'] }); qc.invalidateQueries({ queryKey: walletKey });
      nav(`/bookings/r/${b.id}`, { replace: true, state: { justBooked: true, paymentError: b.paymentError, onlinePayment: b.onlinePayment } });
    },
    onError: (e) => {
      if (e instanceof ApiError && ['price_changed', 'not_available'].includes(e.code)) { qc.invalidateQueries({ queryKey: ['bookings', 'review'] }); idem.current = newKey(); }
      toast(e instanceof ApiError ? (e.code === 'price_changed' ? tr('s.p_the_price_changed_check_the_new') : e.message) : tr('s.p_couldnt_book'), 'error');
    },
  });
  const r = review.data;
  const balance = wallet.data ? Number(wallet.data.balance) : null;
  const short = r != null && balance != null && Number(r.total) > 0 && balance < Number(r.total);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const err: Record<string, string> = {};
    if (lead.name.trim().length < 2) err.name = tr('s.k_enter_the_lead_visitor_s_name');
    if (!/^\+?[0-9 ]{8,16}$/.test(lead.phone.trim())) err.phone = tr('s.p_enter_a_valid_phone_number');
    if (lead.email && !/^\S+@\S+\.\S+$/.test(lead.email.trim())) err.email = tr('s.p_enter_a_valid_email_or_leave');
    setErrors(err);
    if (!Object.keys(err).length) book.mutate();
  };
  const back = sp.get('place') ? `/bookings/places/${sp.get('place')}` : '/bookings';

  return (
    <div className="bk-page bk-bookflow" data-theme="bookings">
      <Link to={back} className="bk-back"><Icon name="back" size={18} /> {tr('s.change_date_or_tickets')}</Link>
      <ol className="bk-steps" aria-label={tr('s.booking_steps')}>{['Date & tickets', tr('s.details'), tr('order.payment')].map((s, i) => <li key={s} className={i === 0 ? 'is-done' : i === 1 ? 'is-now' : ''}>{s}</li>)}</ol>
      {review.isError ? <ErrorState error={review.error} onRetry={() => review.refetch()} /> : !r ? <Skeleton height={300} radius={22} /> : (
        <form onSubmit={submit} noValidate className="bk-form">
          <section className="bk-sec bk-summary" style={{ ['--bk-accent' as string]: r.attraction.accent }}>
            <span className="bk-kicker">{r.offering.kindLabel} · {r.attraction.kindLabel}</span>
            <h1 className="bk-title">{r.offering.name}</h1>
            <p className="bk-muted">{r.attraction.name}, {r.attraction.city}</p>
            <dl className="bk-dl">
              <dt>{tr('s.date')}</dt><dd>{fmtDay(r.visitDate, { weekday: 'long', day: 'numeric', month: 'long' })}</dd>
              <dt>{tr('s.time')}</dt><dd>{fmtSlot(r.slotTime)}</dd>
              {r.pickupPoint && <><dt>{tr('s.pickup')}</dt><dd>{r.pickupPoint}</dd></>}
              <dt>{r.attraction.kind === 'temple' ? tr('s.p_devotees') : tr('s.p_visitors')}</dt><dd>{r.visitors}</dd>
            </dl>
            <ul className="bk-lines">
              {r.lines.map((l) => <li key={l.visitor}><span>{l.label} × {l.qty}</span><span>{Number(l.amount) ? formatMoney(l.amount) : tr('s.p_free')}</span></li>)}
              {Number(r.discount) > 0 && <li className="bk-ok"><span>{r.offer}</span><span>−{formatMoney(r.discount)}</span></li>}
              {Number(r.tax) > 0 && <li><span>{tr('s.taxes_gst')}</span><span>{formatMoney(r.tax)}</span></li>}
              <li className="bk-lines__total"><span>{tr('order.total')}</span><span>{Number(r.total) ? formatMoney(r.total) : tr('s.p_free')}</span></li>
            </ul>
            <p className="small bk-muted">{r.policy}</p>
            {r.points > 0 && <p className="small"><Icon name="star" size={12} /> You’ll earn {r.points} Click. Rewards points after your visit.</p>}
            {r.offering.requirements && <p className="small bk-note"><Icon name="alert" size={12} /> {r.offering.requirements}</p>}
            {r.dressCode && <p className="small bk-muted">Dress: {r.dressCode}</p>}
          </section>
          {!r.bookable && <p className="bk-alert" role="alert"><Icon name="alert" size={14} /> {r.problem} <Link to={back} className="bk-link">{tr('s.choose_again')}</Link></p>}

          <fieldset className="bk-fs"><legend className="bk-h3">{tr('s.lead_visitor')}</legend>
            <label className="bk-field"><span className="small">{tr('settings.fullName')}</span><input value={lead.name} autoComplete="name" onChange={(e) => setLead({ ...lead, name: e.target.value })} aria-invalid={!!errors.name} /></label>
            {errors.name && <p className="bk-error small">{errors.name}</p>}
            <label className="bk-field"><span className="small">{tr('help.phone')}</span><input type="tel" autoComplete="tel" value={lead.phone} onChange={(e) => setLead({ ...lead, phone: e.target.value })} aria-invalid={!!errors.phone} /></label>
            {errors.phone && <p className="bk-error small">{errors.phone}</p>}
            <label className="bk-field"><span className="small">{tr('s.email_optional')}</span><input type="email" autoComplete="email" value={lead.email} onChange={(e) => setLead({ ...lead, email: e.target.value })} /></label>
            {errors.email && <p className="bk-error small">{errors.email}</p>}
            {r.visitors > 1 && <label className="bk-field"><span className="small">{tr('s.other_visitors_names_optional_comma')}</span><input value={names} onChange={(e) => setNames(e.target.value)} /></label>}
          </fieldset>

          {Number(r.subtotal) > 0 && (
            <div className="bk-coupon"><input value={coupon} onChange={(e) => setCoupon(e.target.value.toUpperCase())} placeholder={tr('s.offer_code')} aria-label={tr('s.offer_code')} />
              <Button variant="secondary" size="sm" onClick={() => setApplied(coupon.trim())}>{tr('s.apply')}</Button></div>
          )}
          {Number(r.subtotal) > 0 && <ClaimedCodes service="bookings" current={applied} onPick={(c) => { setCoupon(c); setApplied(c); }} />}
          {r.couponError && <p className="small bk-warn">{r.couponError}</p>}

          {Number(r.total) > 0 && (
            <section className="bk-sec"><h2 className="bk-h3">{tr('order.payment')}</h2>
              <PayMethodPicker total={r.total} value={method} onChange={setMethod} />
              {method === 'wallet' && short && <p className="small bk-warn">Your balance is lower than the total. If you continue, your places are held for {r.holdMinutes} minutes so you can pay another way.</p>}
            </section>
          )}
          <div className="bk-cta">
            <div><strong>{Number(r.total) ? formatMoney(r.total) : tr('s.p_free')}</strong></div>
            <button type="submit" className="bk-btn" disabled={!r.bookable || book.isPending}>{book.isPending ? tr('s.p_booking') : Number(r.total) ? tr('s.p_pay_book') : tr('s.confirm_booking')}</button>
          </div>
        </form>
      )}
    </div>
  );
}
