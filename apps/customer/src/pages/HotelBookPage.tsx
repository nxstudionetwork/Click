import { tr } from '../i18n';
import { useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { Button, ErrorState, Icon, Skeleton, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { fmtDay, partyLabel, stayFrom, stayQs } from '../features/hotels/parts';
import { useWallet, walletKey } from '../features/wallet/useWallet';
import { PayMethodPicker, type PayMethod } from '../features/payments/BookingPay';
import { api } from '../lib/api';
import { ClaimedCodes } from '../features/offers/ClaimedCodes';
import { formatMoney } from '../lib/format';

const newKey = () => (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`);

/**
 * SELECT ROOM → GUEST DETAILS → REVIEW → PAYMENT → CONFIRMATION. Every number on Review comes from the server for this
 * room, rate, stay and party; the booking is sent with the total shown, so a price change is caught, never charged.
 */
export function HotelBookPage() {
  useThemeOverride('hotels');
  const [sp] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const { user } = useAuth();
  const stay = stayFrom(sp);
  const rateId = sp.get('rate') ?? '';
  const propertyId = sp.get('property') ?? '';
  const [step, setStep] = useState<'guest' | 'review'>('guest');
  const [g, setG] = useState({ name: user?.fullName ?? '', email: user?.email ?? '', phone: user?.phone ?? '', others: '', requests: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [coupon, setCoupon] = useState('');
  const [applied, setApplied] = useState('');
  const [mode, setMode] = useState<'pay_now' | 'at_property'>('pay_now');
  const [method, setMethod] = useState<PayMethod>('wallet');
  const idem = useRef(newKey());
  const wallet = useWallet();
  const review = useQuery({ queryKey: ['hotels', 'review', rateId, stay, applied], queryFn: () => api.hotels.review({ rateId, coupon: applied, ...stay }), enabled: !!rateId, retry: false });
  const r = review.data;
  const payMode = r?.payment === 'at_property' ? 'at_property' : r?.payment === 'pay_now' ? 'pay_now' : mode;
  const book = useMutation({
    mutationFn: () => api.hotels.book({ rateId, coupon: applied, ...stay, guestName: g.name.trim(), guestEmail: g.email.trim(), guestPhone: g.phone.trim(),
      otherGuests: g.others.split(',').map((x) => x.trim()).filter(Boolean), specialRequests: g.requests.trim(), paymentMode: payMode,
      paymentMethod: payMode === 'pay_now' ? method : undefined,
      expectedTotal: r?.total ?? null, idempotencyKey: idem.current }),
    onSuccess: (b) => {
      qc.invalidateQueries({ queryKey: ['hotels'] }); qc.invalidateQueries({ queryKey: walletKey });
      navigate(`/hotels/bookings/${b.id}`, { replace: true, state: { justBooked: true, paymentError: b.paymentError, onlinePayment: b.onlinePayment } });
    },
    onError: (e) => {
      if (e instanceof ApiError && ['price_changed', 'room_unavailable', 'not_bookable'].includes(e.code)) { qc.invalidateQueries({ queryKey: ['hotels', 'review'] }); idem.current = newKey(); }
      toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_book'), 'error');
    },
  });
  const balance = wallet.data ? Number(wallet.data.balance) : null;
  const short = payMode === 'pay_now' && balance != null && r != null && balance < Number(r.total);

  const toReview = (e: FormEvent) => {
    e.preventDefault();
    const err: Record<string, string> = {};
    if (g.name.trim().length < 2) err.name = tr('s.k_enter_the_guest_s_full_name');
    if (!/^\+?[0-9 ]{8,16}$/.test(g.phone.trim())) err.phone = tr('s.p_enter_a_valid_phone_number');
    if (g.email && !/^\S+@\S+\.\S+$/.test(g.email.trim())) err.email = tr('s.p_enter_a_valid_email_or_leave');
    setErrors(err);
    if (!Object.keys(err).length) setStep('review');
  };

  if (!rateId) return <div className="ht-page"><ErrorState error={new Error(tr('s.p_choose_a_room_first'))} /></div>;
  const back = propertyId ? `/hotels/${propertyId}?${stayQs(stay)}#rooms` : '/hotels';

  return (
    <div className="ht-page ht-bookflow" data-theme="hotels">
      <Link to={back} className="ht-back"><Icon name="back" size={18} /> {tr('s.rooms')}</Link>
      <ol className="ht-steps" aria-label={tr('s.booking_steps')}>
        {['Room', tr('s.p_guest_details'), tr('s.review'), tr('order.payment')].map((s, i) => <li key={s} className={i < (step === 'guest' ? 1 : 2) ? 'is-done' : i === (step === 'guest' ? 1 : 2) ? 'is-now' : ''}>{s}</li>)}
      </ol>

      {review.isError ? <ErrorState error={review.error} onRetry={() => review.refetch()} /> : !r ? <Skeleton height={300} radius={22} /> : (
        <>
          <section className="ht-booksrc">
            <span className="ht-kicker">{r.property.typeLabel}</span>
            <strong>{r.property.name}</strong>
            <span className="small">{r.room.name} · {r.rateName}{r.mealLabel !== r.rateName ? ` · ${r.mealLabel}` : ''}</span>
            <span className="small ht-muted">{fmtDay(r.stay.checkIn)} – {fmtDay(r.stay.checkOut)} · {r.stay.nights} night{r.stay.nights > 1 ? 's' : ''} · {partyLabel(stay)}</span>
          </section>
          {!r.bookable && <p className="ht-note ht-note--bad" role="alert"><Icon name="alert" size={14} /> {r.problem} <Link to={back} className="ht-link">{tr('s.choose_another_room')}</Link></p>}

          {step === 'guest' ? (
            <form className="ht-form" onSubmit={toReview} noValidate>
              <h2 className="ht-h2">{tr('s.primary_guest')}</h2>
              <label className="ht-field"><span className="ht-field__label">{tr('s.full_name_as_on_id')}</span>
                <input value={g.name} autoComplete="name" aria-invalid={!!errors.name} onChange={(e) => setG({ ...g, name: e.target.value })} />{errors.name && <span className="ht-error small">{errors.name}</span>}</label>
              <label className="ht-field"><span className="ht-field__label">{tr('login.mobile')}</span>
                <input value={g.phone} inputMode="tel" autoComplete="tel" aria-invalid={!!errors.phone} onChange={(e) => setG({ ...g, phone: e.target.value })} />{errors.phone && <span className="ht-error small">{errors.phone}</span>}</label>
              <label className="ht-field"><span className="ht-field__label">{tr('s.email_for_the_confirmation_optional')}</span>
                <input value={g.email} type="email" autoComplete="email" aria-invalid={!!errors.email} onChange={(e) => setG({ ...g, email: e.target.value })} />{errors.email && <span className="ht-error small">{errors.email}</span>}</label>
              {stay.adults + stay.children > 1 && (
                <label className="ht-field"><span className="ht-field__label">{tr('s.other_guests_names_optional_comma_se')}</span>
                  <input value={g.others} onChange={(e) => setG({ ...g, others: e.target.value })} /></label>
              )}
              <label className="ht-field"><span className="ht-field__label">{tr('s.special_requests_optional_not_guaran')}</span>
                <textarea className="ht-textarea" rows={2} maxLength={500} value={g.requests} onChange={(e) => setG({ ...g, requests: e.target.value })} placeholder="e.g. late check-in around 10 PM, high floor" /></label>
              <p className="small ht-muted"><Icon name="shield" size={12} /> {tr('s.bring_a_government_photo_id_at_check')}</p>
              <Button type="submit" block disabled={!r.bookable}>{tr('s.continue_to_review')}</Button>
            </form>
          ) : (
            <>
              <section className="ht-review">
                <h2 className="ht-h2">{tr('s.review_your_booking')}</h2>
                <dl className="ht-dl">
                  <dt>{tr('s.property')}</dt><dd>{r.property.name}<span className="small ht-muted">{r.property.address}</span></dd>
                  <dt>{tr('s.room')}</dt><dd>{r.room.name} · {r.room.beds}</dd>
                  <dt>{tr('s.check_in')}</dt><dd>{fmtDay(r.stay.checkIn, { weekday: 'long', day: 'numeric', month: 'long' })}, from {r.property.checkInTime}</dd>
                  <dt>{tr('s.check_out')}</dt><dd>{fmtDay(r.stay.checkOut, { weekday: 'long', day: 'numeric', month: 'long' })}, by {r.property.checkOutTime}</dd>
                  <dt>{tr('s.nights')}</dt><dd>{r.stay.nights}</dd><dt>{tr('s.guests')}</dt><dd>{partyLabel(stay)}</dd>
                  <dt>{tr('s.primary_guest')}</dt><dd>{g.name} · {g.phone}</dd>
                  <dt>{tr('s.meal_plan')}</dt><dd>{r.mealLabel}</dd>
                  <dt>{tr('s.cancellation')}</dt><dd className={r.refundable ? 'ht-ok' : ''}>{r.policy}</dd>
                  <dt>{tr('order.payment')}</dt><dd>{r.paymentLabel}</dd>
                </dl>
                <ul className="ht-lines">
                  {r.nightly.map((n) => <li key={n.date}><span>{fmtDay(n.date)}{stay.rooms > 1 ? ` × ${stay.rooms} rooms` : ''}</span><span>{formatMoney(String(Number(n.price) * stay.rooms))}</span></li>)}
                  <li><span>{tr('s.room_price')}</span><span>{formatMoney(r.roomTotal)}</span></li>
                  {Number(r.discount) > 0 && <li className="ht-ok"><span>{r.offer}</span><span>−{formatMoney(r.discount)}</span></li>}
                  <li><span>{tr('s.taxes_gst')}</span><span>{formatMoney(r.tax)}</span></li>
                  <li><span>{tr('s.fees')}</span><span>{formatMoney('0')}</span></li>
                  <li className="ht-lines__total"><span>{tr('order.total')}</span><span>{formatMoney(r.total)}</span></li>
                </ul>
                <p className="small ht-muted">{r.taxNote}</p>
                <form className="ht-coupon" onSubmit={(e) => { e.preventDefault(); setApplied(coupon.trim()); }}>
                  <input className="ht-input" value={coupon} onChange={(e) => setCoupon(e.target.value.toUpperCase())} placeholder={tr('s.coupon_code')} aria-label={tr('s.coupon_code')} maxLength={20} />
                  <Button type="submit" variant="secondary" disabled={!coupon.trim()}>{tr('s.apply')}</Button>
                </form>
                <ClaimedCodes service="hotels" current={applied} onPick={(c) => { setCoupon(c); setApplied(c); }} />
                {applied && <p className={`small ${r.offer && Number(r.discount) > 0 ? 'ht-ok' : 'ht-warn'}`}>{r.offer && Number(r.discount) > 0 ? `${r.offer} applied.` : `“${applied}” doesn’t apply to this stay.`}</p>}
                {r.property.policies.length > 0 && <ul className="ht-rules">{r.property.policies.map((p) => <li key={p} className="small">{p}</li>)}</ul>}
              </section>

              <section className="ht-review">
                <h2 className="ht-h2">{tr('order.payment')}</h2>
                <div className="ht-paygrid" role="radiogroup" aria-label={tr('s.payment_method')}>
                  <button type="button" role="radio" aria-checked={payMode === 'pay_now'} disabled={r.payment === 'at_property'} className={`ht-payopt${payMode === 'pay_now' ? ' is-on' : ''}`} onClick={() => setMode('pay_now')}>
                    <Icon name="card" size={18} /><span><strong>{tr('s.pay_now')}</strong><span className="small ht-muted">{r.payment === 'at_property' ? tr('s.p_not_offered_on_this_rate') : tr('s.p_wallet_upi_card_or_net_banking')}</span></span>
                  </button>
                  <button type="button" role="radio" aria-checked={payMode === 'at_property'} disabled={r.payment === 'pay_now'} className={`ht-payopt${payMode === 'at_property' ? ' is-on' : ''}`} onClick={() => setMode('at_property')}>
                    <Icon name="hotel" size={18} /><span><strong>{tr('s.pay_at_the_property')}</strong><span className="small ht-muted">{r.payment === 'pay_now' ? tr('s.p_not_offered_on_this_rate') : tr('s.p_nothing_charged_online')}</span></span>
                  </button>
                </div>
                {payMode === 'pay_now' && <PayMethodPicker total={r.total} value={method} onChange={setMethod} />}
                {payMode === 'pay_now' && method === 'wallet' && short && <p className="small ht-warn">Your wallet balance is lower than the total. If you continue, the room is held for {r.holdMinutes} minutes so you can pay another way.</p>}
              </section>
              <Button block loading={book.isPending} disabled={!r.bookable || review.isFetching} onClick={() => book.mutate()}>
                {payMode === 'pay_now' ? `Confirm & pay ${formatMoney(r.total)}` : `Confirm booking · pay ${formatMoney(r.total)} at the property`}
              </Button>
              <button type="button" className="ht-link small" style={{ alignSelf: 'center' }} onClick={() => setStep('guest')}>{tr('s.edit_guest_details')}</button>
            </>
          )}
        </>
      )}
    </div>
  );
}
