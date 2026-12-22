import { tr } from '../i18n';
import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Link, useLocation, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type Booking } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { EmptyState, ErrorState, Icon, Skeleton, SmartImage, useConfirm, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { PAYMENT_LABEL } from '../features/orders/status';
import { Poster, dayOf, runtime, timeOf } from '../features/showtime/parts';
import { walletKey } from '../features/wallet/useWallet';
import { api } from '../lib/api';
import { formatDateTime, formatMoney } from '../lib/format';

/** A Showtime ticket: details, a QR the venue verifies, actions, cancellation (with its real terms) and the evening plan. */
export function BookingPage() {
  useThemeOverride('movies');
  const { id = '' } = useParams();
  const location = useLocation();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const { user } = useAuth();
  const key = ['customer', 'bookings', 'detail', id];
  const booking = useQuery({ queryKey: key, queryFn: () => api.customer.bookings.get(id) });
  const cancel = useMutation({
    mutationFn: () => api.customer.bookings.cancel(id),
    onSuccess: (b) => { qc.setQueryData(key, b); qc.invalidateQueries({ queryKey: walletKey }); qc.invalidateQueries({ queryKey: ['customer', 'bookings'] }); toast(tr('s.p_booking_cancelled')); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('order.cancelFail'), 'error'),
  });

  if (booking.isError) {
    return booking.error instanceof ApiError && booking.error.status === 404
      ? <div className="st-page"><EmptyState icon="ticket" title={tr('s.ticket_not_found')} action={<Link className="btn btn--primary" to="/tickets">{tr('s.my_tickets')}</Link>} /></div>
      : <div className="st-page"><ErrorState error={booking.error} onRetry={() => booking.refetch()} /></div>;
  }
  if (booking.isPending) return <div className="st-page"><Skeleton height={420} radius={24} /></div>;
  const b = booking.data;
  const s = b.show;
  const just = (location.state as { justBooked?: boolean } | null)?.justBooked;
  const pay = b.payments[0];
  const venue = s.venue;

  return (
    <div className="st-page" data-theme="movies" style={{ maxWidth: 720, margin: '0 auto', width: '100%' }}>
      <Link to="/tickets" className="btn btn--ghost btn--sm" style={{ alignSelf: 'flex-start', paddingLeft: 4, color: 'var(--c-ink-2)' }}><Icon name="back" size={18} /> {tr('s.my_tickets')}</Link>
      {just && <h1 style={{ fontSize: 'clamp(1.5rem, 5vw, 2rem)' }}><Icon name="check" size={26} /> {tr('s.booking_confirmed')}</h1>}
      {b.state === 'cancelled' && <div className="st-box" role="status"><strong>This booking was cancelled{b.cancelledAt ? ` on ${formatDateTime(b.cancelledAt)}` : ''}.</strong>
        {pay && <span className="small muted">Payment: {PAYMENT_LABEL[pay.status]}</span>}</div>}

      <article className="ticket" aria-label={tr('s.ticket')}>
        <div className="ticket__top">
          <div className="ticket__poster"><Poster t={{ title: b.event.title, posterUrl: b.event.posterUrl, genres: b.event.genres, kind: b.event.kind }} /></div>
          <div className="stack" style={{ gap: 4 }}>
            <strong style={{ fontSize: 'var(--fs-lg)' }}>{b.event.title}</strong>
            <span className="small" style={{ color: 'var(--c-ink-2)' }}>{[b.event.certification, runtime(b.event.durationMinutes), s.language, s.format].filter(Boolean).join(' • ')}</span>
            <span className="small muted">{venue.name}, {venue.locality}</span>
          </div>
        </div>
        <div className="ticket__perf" aria-hidden="true" />
        <dl className="ticket__facts">
          <div><dt>{tr('s.date')}</dt><dd>{dayOf(s.startsAt)}</dd></div>
          <div><dt>{tr('s.time')}</dt><dd>{timeOf(s.startsAt)}</dd></div>
          <div><dt>{tr('s.screen')}</dt><dd>{s.screen || '—'}</dd></div>
          <div><dt>{tr('s.seats')}</dt><dd>{b.seats.map((x) => x.label).join(', ')}</dd></div>
          <div><dt>{tr('s.booking_id')}</dt><dd>{b.reference}</dd></div>
          <div><dt>{tr('s.name')}</dt><dd>{user?.fullName || '—'}</dd></div>
          <div><dt>{tr('order.payment')}</dt><dd>{pay ? `${pay.method === 'wallet' ? tr('s.p_click_wallet') : tr('s.p_at_the_cinema')} · ${PAYMENT_LABEL[pay.status]}` : '—'}</dd></div>
          <div><dt>{tr('order.total')}</dt><dd>{formatMoney(b.total, b.currency)}</dd></div>
        </dl>
        {b.concessions.length > 0 && (
          <div style={{ padding: '0 var(--s-4) var(--s-3)' }}><span className="st-venue__label">{tr('s.food_drinks_collect_at_the_counter')}</span>
            <div className="small">{b.concessions.map((c) => `${c.quantity} × ${c.name}`).join(' · ')}</div></div>
        )}
        {b.ticketCode && <TicketQr code={b.ticketCode} checkedIn={b.checkedInAt} />}
      </article>

      {b.state !== 'cancelled' && <TicketActions b={b} />}

      {b.state === 'upcoming' && <EveningPlan b={b} />}

      {b.state === 'completed' && (
        <div className="st-box"><strong>How was {b.event.title}?</strong><Link to={`/showtime/${b.event.slug}#reviews`} className="btn btn--primary btn--sm">{tr('s.rate_and_review')}</Link></div>
      )}

      <section className="st-box" aria-label={tr('order.bill')}>
        <h3>{tr('order.bill')}</h3>
        <div className="st-bill">
          <div><span>{tr('s.tickets')}</span><span>{formatMoney(b.subtotal, b.currency)}</span></div>
          {Number(b.concessionsTotal) > 0 && <div><span>{tr('s.food_drinks')}</span><span>{formatMoney(b.concessionsTotal, b.currency)}</span></div>}
          <div><span>{tr('s.convenience_fee')}</span><span>{formatMoney(b.convenienceFee, b.currency)}</span></div>
          <div><span>{tr('cart.taxes')}</span><span>{formatMoney(b.tax, b.currency)}</span></div>
          {Number(b.discount) > 0 && <div className="st-bill__save"><span>{b.offerTitle}</span><span>−{formatMoney(b.discount, b.currency)}</span></div>}
          <div className="st-bill__total"><span>{tr('order.total')}</span><span>{formatMoney(b.total, b.currency)}</span></div>
        </div>
      </section>

      {b.cancellation && b.state === 'upcoming' && (
        <section className="st-box" aria-label={tr('s.cancellation')}>
          <h3>{tr('s.cancellation')}</h3>
          <span className="small muted">You can cancel up to {b.cancellation.cutoffHours} hours before the show (until {formatDateTime(b.cancellation.deadline)}). No cancellation charges.
            Refund: {Number(b.cancellation.refundAmount) > 0 ? `${formatMoney(b.cancellation.refundAmount, b.currency)} to your ${b.cancellation.refundMethod}` : b.cancellation.refundMethod}.</span>
          {b.cancellation.allowed ? (
            <button type="button" className="st-btn st-btn--ghost" disabled={cancel.isPending} style={{ justifySelf: 'start' }}
              onClick={async () => { if (await confirm({ get title() { return tr('s.cancel_this_booking'); }, danger: true, confirmLabel: tr('s.cancel_booking'), cancelLabel: tr('s.keep_it'),
                message: Number(b.cancellation!.refundAmount) > 0 ? `${formatMoney(b.cancellation!.refundAmount, b.currency)} goes back to your Click. Wallet. Seats are released.` : tr('s.p_your_seats_are_released_nothing_was') })) cancel.mutate(); }}>
              {tr('s.cancel_booking')}</button>
          ) : <span className="small">{tr('s.cancellation_has_closed_for_this_sho')}</span>}
        </section>
      )}
      <Link to={`/help/new?category=booking&bookingId=${b.id}`} className="small" style={{ color: 'var(--c-ink-3)' }}>{tr('s.need_help_with_this_booking')}</Link>
    </div>
  );
}

function TicketQr({ code, checkedIn }: { code: string; checkedIn: string | null }) {
  const [src, setSrc] = useState('');
  useEffect(() => { QRCode.toDataURL(code, { margin: 1, width: 360, errorCorrectionLevel: 'M' }).then(setSrc).catch(() => setSrc('')); }, [code]);
  return (
    <div className="ticket__qr">
      {src ? <img src={src} alt={tr('s.ticket_qr_code_show_it_at_the_entran')} /> : <Skeleton width={180} height={180} />}
      <small>{checkedIn ? `Checked in at ${timeOf(checkedIn)}` : tr('s.p_show_this_at_the_entrance_the')}</small>
    </div>
  );
}

function ics(b: Booking) {
  const start = new Date(b.show.startsAt);
  const end = new Date(start.getTime() + (b.event.durationMinutes ?? 150) * 60000);
  const f = (d: Date) => d.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '');
  return ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Click//Showtime//EN', 'BEGIN:VEVENT', `UID:${b.reference}@click`, `DTSTAMP:${f(new Date())}`,
    `DTSTART:${f(start)}`, `DTEND:${f(end)}`, `SUMMARY:${b.event.title} (${b.show.format || 'Show'})`,
    `LOCATION:${b.show.venue.name}, ${b.show.venue.address || ''} ${b.show.venue.locality}`.trim(),
    `DESCRIPTION:Booking ${b.reference} · Seats ${b.seats.map((s) => s.label).join(', ')}`, 'END:VEVENT', 'END:VCALENDAR'].join('\r\n');
}

function TicketActions({ b }: { b: Booking }) {
  const v = b.show.venue;
  const share = async () => {
    const text = `${b.event.title} · ${dayOf(b.show.startsAt)} ${timeOf(b.show.startsAt)} · ${v.name} · Seats ${b.seats.map((s) => s.label).join(', ')}`;
    try { if (navigator.share) await navigator.share({ title: b.event.title, text }); else await navigator.clipboard.writeText(text); } catch { /* cancelled */ }
  };
  const calendar = () => {
    const url = URL.createObjectURL(new Blob([ics(b)], { type: 'text/calendar' }));
    const a = document.createElement('a');
    a.href = url; a.download = `${b.reference}.ics`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  const directions = v.latitude != null && v.longitude != null ? `https://www.openstreetmap.org/directions?to=${v.latitude}%2C${v.longitude}` : null;
  return (
    <div className="st-actions">
      <button type="button" className="st-action" onClick={share}><Icon name="share" size={18} /> {tr('s.share')}</button>
      {b.state === 'upcoming' && <button type="button" className="st-action" onClick={calendar}><Icon name="clock" size={18} /> {tr('s.add_to_calendar')}</button>}
      {directions && <a className="st-action" href={directions} target="_blank" rel="noreferrer"><Icon name="pin" size={18} /> {tr('s.directions')}</a>}
      <Link to={`/showtime/${b.event.slug}`} className="st-action"><Icon name="film" size={18} /> {tr('s.view_show')}</Link>
    </div>
  );
}

/** Continue your evening: links into Ride and Food. Nothing is booked or paid without the customer. */
function EveningPlan({ b }: { b: Booking }) {
  const v = b.show.venue;
  const near = useQuery({
    queryKey: ['stores', 'near-venue', v.id],
    queryFn: () => api.stores.list({ type: 'restaurant', lat: v.latitude!, lng: v.longitude!, radius: 3, open: true }),
    enabled: v.latitude != null && v.longitude != null, staleTime: 5 * 60_000,
  });
  const restaurants = (near.data?.results ?? []).slice(0, 3);
  return (
    <section className="st-plan" aria-label={tr('s.continue_your_evening')}>
      <h2 style={{ color: '#fff', fontSize: 'var(--fs-lg)' }}>{tr('s.continue_your_evening')}</h2>
      <p>{tr('s.get_there_and_grab_a_bite_you_confir')}</p>
      <div className="st-plan__steps" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <Link to={`/rides?to=${encodeURIComponent(v.name)}`} className="st-plan__step"><span><Icon name="ride" size={18} /></span>Get a ride to {v.name}</Link>
        <Link to="/food" className="st-plan__step"><span><Icon name="food" size={18} /></span>{tr('s.grab_something_to_eat')}</Link>
      </div>
      {restaurants.length > 0 && (
        <div className="stack" style={{ gap: 8 }}>
          <span className="st-venue__label" style={{ color: '#fff' }}>{tr('s.open_near_the_cinema')}</span>
          {restaurants.map((r) => (
            <Link key={r.id} to={`/stores/${r.slug}`} className="row" style={{ color: '#fff' }}>
              <SmartImage src={r.imageUrl} alt={r.name} className="thumb" />
              <span><strong className="small">{r.name}</strong><br /><span className="small" style={{ opacity: .75 }}>{r.distanceKm != null ? `${r.distanceKm.toFixed(1)} km from the cinema` : r.locality}</span></span>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
