import { tr } from '../i18n';
import { lazy, Suspense, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type ParcelDetail, type PaymentIntent } from '@click/api';
import { PayOnline } from '../features/payments/OnlinePay';
import { Button, EmptyState, ErrorState, Icon, Sheet, Skeleton, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { clock, RouteLine, StatusChip, Timeline, vehicleIcon, when } from '../features/parcels/parts';
import { walletKey } from '../features/wallet/useWallet';
import { api } from '../lib/api';
import { formatMoney } from '../lib/format';

const RideMap = lazy(() => import('../features/ride/RideMap').then((m) => ({ default: m.RideMap })));
const ISSUES = ['Delayed parcel', 'Pickup issue', 'Recipient unavailable', 'Wrong address', 'Damaged parcel', 'Missing parcel', 'Payment issue', 'Cancellation', 'Other issue'];
const REASONS = ['Plans changed', 'Booked by mistake', 'Wrong address or details', 'Partner is taking too long', 'Other'];

/** Booking confirmation, tracking (status timeline; the partner's position only when their app reported it recently),
 *  PINs, proof, cancellation, sharing, repeat and parcel-specific help. Refreshes every 20 s while active. */
export function ParcelDetailPage() {
  useThemeOverride('parcel');
  const { id = '' } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const key = ['customer', 'parcels', 'detail', id];
  const q = useQuery({ queryKey: key, queryFn: () => api.parcels.get(id), refetchInterval: (query) => (query.state.data?.isActive ? 20_000 : false) });
  const [cancelOpen, setCancelOpen] = useState(false);
  const [reason, setReason] = useState(REASONS[0]!);
  const [helpOpen, setHelpOpen] = useState(false);
  const [showPins, setShowPins] = useState(false);
  const cancel = useMutation({
    mutationFn: () => api.parcels.cancel(id, reason),
    onSuccess: (p) => { qc.setQueryData(key, p); qc.invalidateQueries({ queryKey: ['customer', 'parcels'] }); qc.invalidateQueries({ queryKey: walletKey }); setCancelOpen(false); toast(tr('s.p_parcel_cancelled')); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('order.cancelFail'), 'error'),
  });
  const share = useMutation({
    mutationFn: () => api.parcels.share(id),
    onSuccess: async ({ token }) => {
      const url = `${window.location.origin}/track/${token}`;
      const text = `Track parcel ${q.data?.number} on Click.`;
      try {
        if (navigator.share) await navigator.share({ title: text, url });
        else { await navigator.clipboard.writeText(url); toast(tr('s.p_tracking_link_copied_valid_7_days')); }
      } catch { /* share sheet dismissed */ }
    },
    onError: () => toast(tr('s.p_couldnt_create_a_tracking_link'), 'error'),
  });

  if (q.isError) {
    return q.error instanceof ApiError && q.error.status === 404
      ? <EmptyState icon="parcel" title={tr('s.parcel_not_found')} message={tr('s.it_isn_t_in_your_account')} action={<Link to="/parcels" className="btn btn--outline">{tr('s.parcel')}</Link>} />
      : <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  if (q.isPending) return <div className="pc-page" data-theme="parcel"><Skeleton height={200} radius={24} /><Skeleton height={300} /></div>;
  const p = q.data;
  const just = (location.state as { justBooked?: boolean } | null)?.justBooked && p.status !== 'unpaid';
  const pos = p.partner?.position;
  const ONLINE: Record<string, string> = { upi: 'UPI', card: tr('s.p_card'), netbanking: tr('s.p_net_banking') };
  const payLabel = ONLINE[p.payment.method] ? `${ONLINE[p.payment.method]} · ${p.payment.refunded ? 'refunded to wallet' : p.status === 'unpaid' ? 'waiting for payment' : 'paid'}`
    : p.payment.method === 'wallet' ? `Click Wallet · ${p.payment.refunded ? 'refunded' : p.payment.status === 'captured' ? 'paid' : p.payment.status}`
    : `Cash to partner at pickup · ${p.payment.status === 'captured' ? 'collected' : p.payment.status === 'cancelled' ? 'not charged' : 'to pay at pickup'}`;

  return (
    <div className="pc-page" data-theme="parcel">
      <Link to="/parcels" className="pc-back"><Icon name="back" size={18} /> {tr('s.parcel')}</Link>
      {p.status === 'unpaid' && (
        <UnpaidParcel parcel={p} initial={(location.state as { onlinePayment?: PaymentIntent } | null)?.onlinePayment ?? null}
          onPaid={(d) => qc.setQueryData(key, d)} onSettled={() => { q.refetch(); qc.invalidateQueries({ queryKey: walletKey }); }} />
      )}

      {just && (
        <section className="pc-booked" role="status">
          <span className="pc-booked__check" aria-hidden="true"><Icon name="check" size={28} /></span>
          <h1>{tr('s.parcel_booked')}</h1>
          <p>{p.status === 'scheduled' ? `Pickup scheduled for ${when(p.scheduledFor)}.` : tr('s.p_were_offering_it_to_delivery_partners')}</p>
          <div className="row" style={{ justifyContent: 'center', flexWrap: 'wrap' }}>
            <a href="#pc-track" className="btn btn--primary btn--sm">{tr('s.track_parcel')}</a>
            <Button size="sm" variant="outline" loading={share.isPending} onClick={() => share.mutate()}>{tr('s.share_tracking')}</Button>
            <Link to="/parcels" className="btn btn--ghost btn--sm">{tr('s.back_to_parcel')}</Link>
          </div>
        </section>
      )}

      <header className="pc-dhead">
        <div>
          <span className="pc-kicker">{p.modeLabel} · {p.service.name}</span>
          <h1 className="pc-dhead__id">{p.number}</h1>
          <span className="small muted">Booked {when(p.createdAt)}</span>
        </div>
        <StatusChip status={p.status} label={p.statusLabel} />
      </header>

      <div className="pc-dgrid">
        <div className="pc-dmain">
          <section className="pc-card" id="pc-track" aria-label={tr('s.tracking')}>
            <RouteLine from={p.pickup.label} to={p.drop.label} stops={p.stops.length} />
            {p.deliverBy && p.isActive && <p className="small"><Icon name="clock" size={14} /> {p.service.code === 'express' ? tr('s.p_estimated_delivery') : tr('s.p_delivery_by')} {when(p.deliverBy)}</p>}
            <Timeline steps={p.timeline} />
            {p.partner ? (
              <div className="pc-partner">
                <span className="pc-row__icon"><Icon name={vehicleIcon(p.vehicle.code)} size={20} /></span>
                <div><strong>{p.partner.name}</strong><span className="small muted">{p.partner.vehicle}{p.partner.vehicleNumber ? ` · ${p.partner.vehicleNumber}` : ''}</span></div>
                {pos && <span className={`pc-live${pos.live ? ' is-live' : ''}`}>{pos.live ? 'Live' : `Last seen ${clock(pos.reportedAt)}`}</span>}
              </div>
            ) : p.isActive && <p className="small muted">{tr('s.waiting_for_a_partner_to_accept_part')}</p>}
            {pos && p.isActive && (
              <Suspense fallback={<div className="pc-map pc-map--loading">Loading map…</div>}>
                <RideMap className="pc-map" pickup={p.pickup} drop={p.drop} stops={p.stops} driver={pos} />
              </Suspense>
            )}
            {p.isActive && !pos && p.partner && <p className="small muted">{tr('s.the_partner_s_location_appears_here')}</p>}
            {p.failureReason && <p className="pc-note pc-note--warn">Partner reported: {p.failureReason}</p>}
            {p.cancelReason && p.status === 'cancelled' && <p className="small muted">Cancelled: {p.cancelReason}</p>}
          </section>

          {(p.pins.pickup || p.pins.delivery) && (
            <section className="pc-card pc-pins" aria-label={tr('s.pins')}>
              <div className="spread"><h2 className="pc-h3">{tr('s.verification_pins')}</h2>
                <button type="button" className="link-btn small" onClick={() => setShowPins((v) => !v)} aria-pressed={showPins}>{showPins ? tr('wal.hideL') : tr('wal.showL')}</button></div>
              <div className="pc-pins__row">
                {p.pins.pickup && <div><span className="pc-kicker">{tr('s.pickup_pin')}</span><strong className="pc-pin">{showPins ? p.pins.pickup : '••••'}</strong>
                  <span className="small muted">{p.mode === 'send' ? tr('s.p_give_it_to_the_partner_when') : tr('s.p_share_it_with_the_sender_for')}</span></div>}
                {p.pins.delivery && <div><span className="pc-kicker">{tr('s.delivery_pin')}</span><strong className="pc-pin">{showPins ? p.pins.delivery : '••••'}</strong>
                  <span className="small muted">{p.mode === 'send' ? tr('s.p_share_it_only_with_the_recipient') : tr('s.p_give_it_to_the_partner_when_2')}</span></div>}
              </div>
            </section>
          )}

          <section className="pc-card" aria-label={tr('s.details')}>
            <h2 className="pc-h3">{tr('s.details')}</h2>
            <dl className="pc-sum">
              <div><dt>{tr('s.pickup')}</dt><dd>{p.pickup.label}<span className="small muted">{[p.pickup.address, p.pickup.name, p.pickup.phoneMasked].filter(Boolean).join(' · ')}</span>
                {p.pickup.storeReference && <span className="small muted">Reference: {p.pickup.storeReference}</span>}</dd></div>
              {p.stops.map((s) => <div key={s.position}><dt>Stop {s.position}</dt><dd>{s.label}<span className="small muted">{s.completedAt ? `Completed ${clock(s.completedAt)}` : s.address}</span></dd></div>)}
              <div><dt>{tr('s.drop')}</dt><dd>{p.drop.label}<span className="small muted">{[p.drop.address, p.drop.name, p.drop.phoneMasked].filter(Boolean).join(' · ')}</span></dd></div>
              <div><dt>{tr('s.package')}</dt><dd>{p.package.category} · {p.package.sizeLabel} · {p.package.weightKg} kg{p.package.dims ? ` · ${p.package.dims.join('×')} cm` : ''}
                {p.package.notes && <span className="small muted">{p.package.notes}</span>}</dd></div>
              <div><dt>{tr('s.vehicle')}</dt><dd>{p.vehicle.name}</dd></div>
              <div><dt>{tr('s.route')}</dt><dd>{p.distanceKm} km · about {p.durationMinutes} min<span className="small muted">{tr('s.estimated_from_straight_line_distanc')}</span></dd></div>
            </dl>
            {p.proofs.length > 0 && (
              <div className="pc-proofs"><strong className="small">{tr('s.proof')}</strong>
                {p.proofs.map((x, i) => <span key={i} className="small"><Icon name="check" size={13} /> {x.kindLabel}: {x.method === 'pin' ? tr('s.p_pin_verified') : 'confirmed by partner'} at {when(x.at)}{x.located ? ' · partner location recorded' : ''}</span>)}
              </div>
            )}
          </section>
        </div>

        <aside className="pc-dside">
          <section className="pc-card" aria-label={tr('order.payment')}>
            <h2 className="pc-h3">{tr('order.payment')}</h2>
            <dl className="pc-bill">
              <div><dt>{tr('s.base_fare')}</dt><dd>{formatMoney(p.fare.base)}</dd></div>
              <div><dt>{tr('s.distance')}</dt><dd>{formatMoney(p.fare.distance)}</dd></div>
              {Number(p.fare.service) !== 0 && <div><dt>{p.service.name} service</dt><dd>{formatMoney(p.fare.service)}</dd></div>}
              {Number(p.fare.stops) > 0 && <div><dt>{tr('s.extra_stops')}</dt><dd>{formatMoney(p.fare.stops)}</dd></div>}
              <div><dt>{tr('cart.taxes')}</dt><dd>{formatMoney(p.fare.tax)}</dd></div>
              <div className="pc-bill__total"><dt>{tr('order.total')}</dt><dd>{formatMoney(p.fare.total)}</dd></div>
              {Number(p.fare.cancellationFee) > 0 && <div><dt>{tr('s.cancellation_fee_kept')}</dt><dd>{formatMoney(p.fare.cancellationFee)}</dd></div>}
            </dl>
            <p className="small muted">{payLabel}</p>
          </section>

          <section className="pc-card pc-actions" aria-label={tr('s.actions')}>
            {p.isActive && <Button variant="outline" size="sm" loading={share.isPending} onClick={() => share.mutate()}><Icon name="share" size={16} /> {tr('s.share_tracking')}</Button>}
            {p.cancellation.allowed && <Button variant="danger" size="sm" onClick={() => setCancelOpen(true)}>{tr('s.cancel_parcel')}</Button>}
            {!p.cancellation.allowed && p.cancellation.note && <p className="small muted">{p.cancellation.note}</p>}
            {!p.isActive && <Button size="sm" variant="secondary" onClick={() => navigate(`/parcels?repeat=${p.id}`)}>{tr('s.repeat_this_delivery')}</Button>}
            <Button size="sm" variant={p.supportRequired ? 'primary' : 'outline'} onClick={() => setHelpOpen(true)}>{p.supportRequired ? tr('s.p_support_needed_get_help') : tr('order.help')}</Button>
            {p.tickets.map((t) => <Link key={t.id} to={`/help/tickets/${t.id}`} className="small">Request {t.reference} · {t.status.replace('_', ' ')}</Link>)}
          </section>
        </aside>
      </div>

      <Sheet open={cancelOpen} onClose={() => setCancelOpen(false)} label={tr('s.cancel_parcel')}>
        <div className="pc-review">
          <h2>Cancel {p.number}?</h2>
          <p className="small">{p.cancellation.note}</p>
          <fieldset className="pc-reasons"><legend className="small">{tr('s.reason')}</legend>
            {REASONS.map((r) => <label key={r} className="option"><input type="radio" name="reason" checked={reason === r} onChange={() => setReason(r)} /> {r}</label>)}</fieldset>
          <Button variant="danger" block loading={cancel.isPending} onClick={() => cancel.mutate()}>
            Cancel parcel{p.cancellation.fee && Number(p.cancellation.fee) > 0 ? ` · ₹${Number(p.cancellation.fee).toFixed(0)} fee` : ''}</Button>
          <Button variant="ghost" block onClick={() => setCancelOpen(false)}>{tr('s.keep_it')}</Button>
        </div>
      </Sheet>
      <Sheet open={helpOpen} onClose={() => setHelpOpen(false)} label={tr('order.help')}>
        <div className="pc-review">
          <h2>What’s wrong with {p.number}?</h2>
          <div className="pc-issues">
            {ISSUES.map((i) => <Link key={i} className="pc-issue" to={`/help/new?parcelId=${p.id}&category=${i === 'Payment issue' ? 'payment' : 'delivery'}&subject=${encodeURIComponent(`${i} · ${p.number}`)}`}>{i}<Icon name="right" size={16} /></Link>)}
          </div>
        </div>
      </Sheet>
    </div>
  );
}

/** A parcel booked to pay online: nothing is dispatched until the provider confirms the payment. */
function UnpaidParcel({ parcel, initial, onPaid, onSettled }: { parcel: ParcelDetail; initial: PaymentIntent | null; onPaid: (d: ParcelDetail) => void; onSettled: () => void }) {
  const toast = useToast();
  const [intent, setIntent] = useState<PaymentIntent | null>(initial);
  const [method, setMethod] = useState<'upi' | 'card' | 'netbanking'>(parcel.payment.method === 'card' || parcel.payment.method === 'netbanking' ? parcel.payment.method : 'upi');
  const pay = useMutation({
    mutationFn: () => api.parcels.pay(parcel.id, method),
    onSuccess: (d) => { onPaid(d); if (d.onlinePayment) setIntent(d.onlinePayment); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_start_the_payment'), 'error'),
  });
  return (
    <section className="heldpay" aria-labelledby="pc-unpaid-h">
      <div className="heldpay__head">
        <span className="heldpay__icon"><Icon name="clock" size={20} /></span>
        <div><h2 id="pc-unpaid-h">{tr('payon.complete')}</h2>
          <p className="small">Pay {formatMoney(parcel.total)} and we’ll find a delivery partner right away. Nothing is dispatched before that.</p></div>
      </div>
      {intent && <PayOnline intent={intent} what="parcel" onSettled={onSettled} />}
      {(!intent || intent.status !== 'pending') && <>
        <div className="paypick" role="radiogroup" aria-label={tr('pay.how')}>
          {(['upi', 'card', 'netbanking'] as const).map((m) => (
            <label key={m} className={`paypick__opt${method === m ? ' is-on' : ''}`}>
              <input type="radio" name="pc-unpaid-method" checked={method === m} onChange={() => setMethod(m)} />
              <span className="paypick__icon"><Icon name={m === 'upi' ? 'phone' : m === 'card' ? 'card' : 'building'} size={18} /></span>
              <span className="paypick__text"><strong>{{ upi: 'UPI', card: tr('s.p_card'), netbanking: tr('s.p_net_banking') }[m]}</strong></span>
            </label>
          ))}
        </div>
        <Button block loading={pay.isPending} onClick={() => pay.mutate()}>Pay {formatMoney(parcel.total)}</Button>
      </>}
    </section>
  );
}
