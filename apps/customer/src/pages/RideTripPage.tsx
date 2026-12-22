import { tr } from '../i18n';
import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type PaymentIntent, type Ride, type RideStatus } from '@click/api';
import { useThemeOverride } from '../components/layout/AppShell';
import { Button, EmptyState, ErrorState, Icon, Sheet, Skeleton, TextArea, useConfirm, useToast } from '../components/ui';
import { RideMap } from '../features/ride/RideMap';
import { walletKey } from '../features/wallet/useWallet';
import { PayOnline } from '../features/payments/OnlinePay';
import { api } from '../lib/api';
import { formatDateTime, formatMoney, formatTime } from '../lib/format';

const ACTIVE: RideStatus[] = ['searching', 'driver_assigned', 'driver_arrived', 'in_progress'];
const STEPS: { status: RideStatus; label: string }[] = [
  { status: 'searching', get label() { return tr('s.finding_your_ride'); } },
  { status: 'driver_assigned', get label() { return tr('s.k_driver_on_the_way'); } },
  { status: 'driver_arrived', get label() { return tr('s.k_driver_has_arrived'); } },
  { status: 'in_progress', get label() { return tr('s.k_trip_in_progress'); } },
  { status: 'completed', get label() { return tr('s.k_completed'); } },
];
const COMPLIMENTS = [{ id: 'safe_driving', get label() { return tr('s.k_safe_driving'); } }, { id: 'clean_vehicle', get label() { return tr('s.k_clean_vehicle'); } }, { id: 'on_time', get label() { return tr('s.k_on_time'); } }, { id: 'friendly', get label() { return tr('s.k_friendly'); } }];

/** A ride's live status (server-controlled; polled while active), driver identity, safety tools, receipt and rating. */
export function RideTripPage() {
  useThemeOverride('ride');
  const { id = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const [safety, setSafety] = useState(false);
  const key = ['customer', 'rides', id];
  const ride = useQuery({
    queryKey: key, queryFn: () => api.customer.rides.get(id),
    refetchInterval: (q) => (q.state.data && (ACTIVE.includes(q.state.data.status) || q.state.data.status === 'scheduled') ? 5_000 : false),
  });
  // Road line for the trip (drawn under the markers); the map falls back to a dashed preview without it.
  const tripPts = ride.data ? [ride.data.pickup, ...ride.data.stops, ride.data.drop].map((p) => [p.lat, p.lng] as [number, number]) : [];
  const road = useQuery({ queryKey: ['geo', 'route', tripPts], queryFn: () => api.money.geo.route(tripPts), enabled: tripPts.length > 1, staleTime: Infinity, retry: false });
  const cancel = useMutation({
    mutationFn: () => api.customer.rides.cancel(id),
    onSuccess: (r) => { qc.setQueryData(key, r); qc.invalidateQueries({ queryKey: walletKey }); toast('Ride cancelled'); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_cancel_try_again'), 'error'),
  });

  if (ride.isError) {
    return ride.error instanceof ApiError && ride.error.status === 404
      ? <EmptyState icon="ride" title={tr('s.ride_not_found')} action={<Link className="btn btn--outline" to="/rides">{tr('s.book_a_ride')}</Link>} />
      : <ErrorState error={ride.error} onRetry={() => ride.refetch()} />;
  }
  if (ride.isPending) return <div className="stack"><Skeleton height={260} radius={22} /><Skeleton height={160} radius={18} /></div>;
  const r = ride.data;
  const stepIdx = STEPS.findIndex((s) => s.status === r.status);
  const askCancel = async () => {
    if (await confirm({ get title() { return tr('s.k_cancel_this_ride'); }, message: r.paymentMethod === 'wallet' ? tr('s.p_your_wallet_payment_will_be_refunded') : tr('s.p_no_charge_applies_before_the_trip'), confirmLabel: tr('s.cancel_ride'), cancelLabel: tr('s.p_keep_ride'), danger: true })) cancel.mutate();
  };

  return (
    <div className="ride ride-trip">
      <div className="ride__grid">
        <div className="ride__map-wrap">
          <RideMap pickup={r.pickup} drop={r.drop} stops={r.stops} driver={r.driver?.location ?? null} route={road.data?.route?.geometry} className="ride__map" />
          {r.driver?.location && (
            <span className="ride__estimate">{r.driver.location.live ? tr('s.p_driver_location_live') : `Driver location from ${formatTime(r.driver.location.reportedAt)}`}</span>
          )}
        </div>

        <div className="ride__console">
          <StatusHeader ride={r} />

          {r.status !== 'cancelled' && r.status !== 'no_driver' && r.status !== 'scheduled' && (
            <ol className="ride-steps" aria-label={tr('s.ride_progress')}>
              {STEPS.map((s, i) => <li key={s.status} className={`${i < stepIdx ? 'done' : ''} ${i === stepIdx ? 'current' : ''}`}>{s.label}</li>)}
            </ol>
          )}

          {r.driver && r.status !== 'cancelled' && <DriverCard ride={r} />}

          <section className="ride-trip__route" aria-label={tr('s.trip')}>
            <div className="route-row route-row--pickup"><span className="route-row__marker" /><div><span className="route-row__title">{tr('s.pick_up')}</span><span className="route-row__value">{r.pickup.label}</span>{r.pickup.address && <span className="route-row__addr">{r.pickup.address}</span>}</div></div>
            {r.stops.map((s, i) => <div key={i} className="route-row route-row--stop"><span className="route-row__marker">{i + 1}</span><div><span className="route-row__title">Stop {i + 1}</span><span className="route-row__value">{s.label}</span></div></div>)}
            <div className="route-row route-row--drop"><span className="route-row__marker" /><div><span className="route-row__title">{tr('s.drop')}</span><span className="route-row__value">{r.drop.label}</span>{r.drop.address && <span className="route-row__addr">{r.drop.address}</span>}</div></div>
          </section>

          <section className="ride-receipt" aria-label={tr('s.fare')}>
            <div className="spread"><span>{r.rideType.name} · {r.distanceKm} km · ~{r.durationMinutes} min</span><strong>{formatMoney(r.fare.total, r.currency)}</strong></div>
            {Number(r.fare.discount) > 0 && <div className="spread small"><span>{r.offerTitle || 'Offer'}</span><span className="totals__saving">−{formatMoney(r.fare.discount, r.currency)}</span></div>}
            <div className="spread small muted"><span>{r.paymentMethod === 'cash' ? tr('s.cash') : tr('s.p_click_wallet')}</span><span>{paymentLabel(r)}</span></div>
            <div className="spread small muted"><span>{tr('s.ride_id')}</span><span>{r.number}</span></div>
            {r.passengerName && <div className="spread small muted"><span>{tr('s.passenger')}</span><span>{r.passengerName}</span></div>}
          </section>

          <div className="row" style={{ flexWrap: 'wrap' }}>
            {ACTIVE.includes(r.status) && r.status !== 'searching' && <Button variant="secondary" size="sm" onClick={() => setSafety(true)}><Icon name="shield" size={16} /> {tr('s.safety')}</Button>}
            {r.canCancel && <Button variant="danger" size="sm" loading={cancel.isPending} onClick={askCancel}>{tr('s.cancel_ride')}</Button>}
            {(r.status === 'no_driver' || r.status === 'cancelled' || r.status === 'completed') && (
              <Button size="sm" onClick={() => navigate(`/rides?again=${r.id}`)}>{r.status === 'completed' ? tr('s.p_ride_again') : tr('common.retry')}</Button>
            )}
            <Link to={`/help/new?category=ride`} className="btn btn--outline btn--sm">{tr('order.help')}</Link>
          </div>

          {r.status === 'completed' && r.paymentMethod === 'online' && r.payment?.status !== 'captured' && <PayRide ride={r} onDone={() => ride.refetch()} />}
          {r.status === 'completed' && <RateRide ride={r} />}
        </div>
      </div>
      <SafetySheet open={safety} ride={r} onClose={() => setSafety(false)} />
    </div>
  );
}

function paymentLabel(r: Ride) {
  const s = r.payment?.status;
  if (r.paymentMethod === 'cash') return s === 'captured' ? tr('s.p_paid_to_driver') : s === 'cancelled' ? tr('s.p_not_charged') : tr('s.pay_the_driver_at_the_end');
  return s === 'captured' ? tr('paystat.captured') : s === 'refunded' ? tr('s.p_refunded_to_wallet') : s ?? '';
}

function StatusHeader({ ride: r }: { ride: Ride }) {
  if (r.status === 'searching') {
    return (
      <section className="ride-status ride-status--search" role="status">
        <span className="ride-radar" aria-hidden="true"><span /><span /><Icon name="ride" size={22} /></span>
        <div><h1>{tr('s.finding_your_ride')}</h1><p>{tr('s.offering_your_trip_to_drivers_near_y')}</p></div>
      </section>
    );
  }
  const copy: Partial<Record<RideStatus, [string, string]>> = {
    scheduled: ['Ride scheduled', r.scheduledFor ? `Pickup ${formatDateTime(r.scheduledFor)}. We’ll start finding a driver shortly before.` : ''],
    driver_assigned: ['Your driver is on the way', tr('s.p_meet_at_your_pickup_point_check')],
    driver_arrived: ['Your driver has arrived', tr('s.p_match_the_vehicle_and_plate_below')],
    in_progress: ['Trip in progress', `Heading to ${r.drop.label}.`],
    completed: ['Ride completed', r.completedAt ? `Arrived ${formatTime(r.completedAt)}${r.startedAt && r.completedAt ? ` · ${Math.max(1, Math.round((+new Date(r.completedAt) - +new Date(r.startedAt)) / 60000))} min trip` : ''}` : ''],
    cancelled: ['Ride cancelled', r.paymentMethod === 'wallet' ? tr('s.p_your_wallet_payment_has_been_refunded') : tr('s.p_you_havent_been_charged')],
    no_driver: ['No rides available right now', tr('s.p_no_driver_was_free_near_your')],
  };
  const [title, text] = copy[r.status] ?? [r.statusLabel, ''];
  return (
    <section className={`ride-status ride-status--${r.status}`} role="status">
      <span className="ride-status__icon" aria-hidden="true"><Icon name={r.status === 'completed' ? 'check' : r.status === 'cancelled' || r.status === 'no_driver' ? 'alert' : 'ride'} size={22} /></span>
      <div><h1>{title}</h1>{text && <p>{text}</p>}</div>
    </section>
  );
}

function DriverCard({ ride: r }: { ride: Ride }) {
  const d = r.driver!;
  return (
    <section className="driver-card" aria-label={tr('s.your_driver_and_vehicle')}>
      <span className="driver-card__avatar" aria-hidden="true">{d.name[0]}</span>
      <div className="driver-card__who">
        <strong>{d.name}</strong>
        <span>{d.rating ? <><Icon name="star" size={13} /> {d.rating.toFixed(1)} · {d.ratingCount} {d.ratingCount === 1 ? 'rating' : 'ratings'}</> : tr('s.p_new_driver')}</span>
      </div>
      <div className="driver-card__vehicle">
        <span className="driver-card__plate">{d.plate}</span>
        <span>{[d.vehicleColor, d.vehicleModel].filter(Boolean).join(' ')}</span>
      </div>
    </section>
  );
}

function SafetySheet({ open, ride: r, onClose }: { open: boolean; ride: Ride; onClose: () => void }) {
  const toast = useToast();
  const [report, setReport] = useState('');
  const log = (kind: 'sos' | 'share' | 'report', note = '') => api.customer.rides.safety(r.id, kind, note).catch(() => undefined);
  async function share() {
    const text = `I'm on a Click. ride (${r.number}) from ${r.pickup.label} to ${r.drop.label}.${r.driver ? ` Driver ${r.driver.name}, ${[r.driver.vehicleColor, r.driver.vehicleModel].filter(Boolean).join(' ')}, plate ${r.driver.plate}.` : ''}`;
    try {
      if (navigator.share) await navigator.share({ get title() { return tr('s.k_my_click_ride'); }, text });
      else { await navigator.clipboard.writeText(text); toast(tr('s.p_trip_details_copied_paste_them_to')); }
      log('share');
    } catch (e) { if ((e as Error).name !== 'AbortError') toast(tr('s.p_sharing_isnt_available_here'), 'error'); }
  }
  return (
    <Sheet open={open} onClose={onClose} label={tr('s.ride_safety')}>
      <div className="psheet" data-theme="ride">
        <h2>{tr('s.safety')}</h2>
        <a href="tel:112" className="safety-sos" onClick={() => log('sos', 'Customer opened emergency call')}>
          <Icon name="phone" size={20} /><span><strong>{tr('s.call_emergency_services_112')}</strong><small>{tr('s.click_records_this_so_our_safety_tea')}</small></span>
        </a>
        <button type="button" className="psheet__opt" onClick={share}><Icon name="share" />{tr('s.share_trip_details')}</button>
        {r.driver && <p className="small muted">Driver {r.driver.name} · {[r.driver.vehicleColor, r.driver.vehicleModel].filter(Boolean).join(' ')} · {r.driver.plate}</p>}
        <TextArea label={tr('s.report_a_safety_issue')} maxLength={500} value={report} onChange={(e) => setReport(e.target.value)} />
        <div className="row">
          <Button variant="outline" disabled={!report.trim()} onClick={async () => { await log('report', report); setReport(''); toast(tr('s.p_reported_our_safety_team_will_review')); }}>{tr('s.send_report')}</Button>
          <Link to="/help/new?category=ride" className="btn btn--ghost" onClick={onClose}>{tr('wal.contact')}</Link>
        </div>
      </div>
    </Sheet>
  );
}

function RateRide({ ride: r }: { ride: Ride }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [stars, setStars] = useState(0);
  const [comment, setComment] = useState('');
  const [compliment, setCompliment] = useState('');
  const send = useMutation({
    mutationFn: () => api.customer.rides.rate(r.id, { stars, comment, compliment }),
    onSuccess: (x) => { qc.setQueryData(['customer', 'rides', r.id], x); toast(tr('s.p_thanks_for_rating_your_ride')); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_send_your_rating'), 'error'),
  });
  if (r.rating) {
    return <section className="card card--pad stack"><h3>{tr('s.your_rating')}</h3><div className="stars">{[1, 2, 3, 4, 5].map((n) => <Icon key={n} name="star" size={20} className={n <= r.rating!.stars ? 'on' : ''} />)}</div>{r.rating.comment && <p className="muted">“{r.rating.comment}”</p>}</section>;
  }
  return (
    <section className="card card--pad stack" aria-labelledby="rate-ride-h">
      <h3 id="rate-ride-h">{tr('s.rate_your_ride')}</h3>
      <div className="stars stars--input" role="radiogroup" aria-label={tr('s.rating')}>
        {[1, 2, 3, 4, 5].map((n) => <button key={n} type="button" role="radio" aria-checked={stars === n} aria-label={`${n} star${n > 1 ? 's' : ''}`} onClick={() => setStars(n)}><Icon name="star" size={28} className={n <= stars ? 'on' : ''} /></button>)}
      </div>
      {stars >= 4 && <div className="chips" role="group" aria-label={tr('s.compliment')}>{COMPLIMENTS.map((c) => <button key={c.id} type="button" className="chip" aria-pressed={compliment === c.id} onClick={() => setCompliment(compliment === c.id ? '' : c.id)}>{c.label}</button>)}</div>}
      <TextArea label={tr('s.feedback_optional')} maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} />
      <Button disabled={!stars} loading={send.isPending} onClick={() => send.mutate()} style={{ alignSelf: 'flex-start' }}>{tr('s.submit_rating')}</Button>
    </section>
  );
}

/** A finished "pay online after the ride" trip: choose UPI, card or net banking and pay; it updates once confirmed. */
function PayRide({ ride, onDone }: { ride: Ride; onDone: () => void }) {
  const toast = useToast();
  const [method, setMethod] = useState<'upi' | 'card' | 'netbanking'>('upi');
  const [intent, setIntent] = useState<PaymentIntent | null>(null);
  const pay = useMutation({
    mutationFn: () => api.customer.rides.pay(ride.id, method),
    onSuccess: (r) => { if (r.onlinePayment) setIntent(r.onlinePayment); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_start_the_payment'), 'error'),
  });
  return (
    <section className="heldpay" aria-labelledby="ride-pay-now-h">
      <div className="heldpay__head">
        <span className="heldpay__icon"><Icon name="card" size={20} /></span>
        <div><h2 id="ride-pay-now-h">{tr('s.pay_for_your_ride')}</h2><p className="small">{formatMoney(ride.fare.total, ride.currency)} · pay now to keep booking rides online.</p></div>
      </div>
      {intent && <PayOnline intent={intent} what="ride" onSettled={onDone} />}
      {(!intent || intent.status !== 'pending') && <>
        <div className="paypick" role="radiogroup" aria-label={tr('pay.how')}>
          {(['upi', 'card', 'netbanking'] as const).map((m) => (
            <label key={m} className={`paypick__opt${method === m ? ' is-on' : ''}`}>
              <input type="radio" name="ride-pay-method" checked={method === m} onChange={() => setMethod(m)} />
              <span className="paypick__icon"><Icon name={m === 'upi' ? 'phone' : m === 'card' ? 'card' : 'building'} size={18} /></span>
              <span className="paypick__text"><strong>{{ upi: 'UPI', card: tr('s.p_card'), netbanking: tr('s.p_net_banking') }[m]}</strong></span>
            </label>
          ))}
        </div>
        <Button block loading={pay.isPending} onClick={() => pay.mutate()}>Pay {formatMoney(ride.fare.total, ride.currency)}</Button>
      </>}
    </section>
  );
}
