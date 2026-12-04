import { useEffect, useRef, useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { TripBooking, TripCheckIn } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useTravelMutation, useTripBooking, useTripBookings, useTripDay } from '../../features/travel/queries';
import { usePartnerSession } from '../../session/PartnerSession';
import { api } from '../../lib/api';
import { apiMessage } from '../../lib/format';
import { formatMoney } from '../../lib/money';

export const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const addDays = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return ymd(d); };
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const fmtDate = (iso: string, o: Intl.DateTimeFormatOptions = { weekday: 'short', day: 'numeric', month: 'short' }) =>
  new Date(`${iso.slice(0, 10)}T00:00`).toLocaleDateString('en-IN', o);
export const fmtTime = (hhmm: string | null) => {
  if (!hhmm) return 'All day';
  const [h, m] = hhmm.split(':').map(Number);
  return new Date(2000, 0, 1, h, m).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
};
const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

/** Words that fit the partner: trips for tour and travel businesses, visits for temples and attractions. */
export function useTravelWords() {
  const { partner } = usePartnerSession();
  const travel = partner.state?.partner?.partnerType.slug === 'travel';
  return travel ? { trips: 'Trips', trip: 'trip', listings: 'Packages', listing: 'package', people: 'travellers', Person: 'Traveller' }
    : { trips: 'Visits', trip: 'visit', listings: 'Tickets & slots', listing: 'ticket', people: 'visitors', Person: 'Visitor' };
}

function tag(b: TripBooking): [string, string] {
  if (b.status === 'cancelled') return ['muted', b.refund?.label ?? 'Cancelled'];
  if (b.checkedInAt) return ['success', 'Checked in'];
  if (b.status === 'completed') return ['muted', 'Completed'];
  return new Date(b.startsAt) < new Date() ? ['urgent', 'Not checked in'] : ['info', 'Confirmed'];
}

function BookingRow({ b, onOpen }: { b: TripBooking; onOpen: () => void }) {
  const toast = useToast();
  const check = useTravelMutation(() => api.travel.checkIn(b.number));
  return (
    <li className={`mitem ${b.status === 'cancelled' ? 'mitem--off' : ''}`}>
      <button type="button" className="mitem__main shop-row" onClick={onOpen} aria-label={`Open booking ${b.number}`}>
        <span className="mitem__text">
          <span className="mitem__name">{b.lead}<span className={`tag tag--${tag(b)[0]}`}>{tag(b)[1]}</span></span>
          <span className="small muted">{b.number} · {b.lines.map((l) => `${l.qty} ${l.label}`).join(', ')}{b.pickup ? ` · ${b.pickup}` : ''}</span>
        </span>
      </button>
      {b.phone && <a className="icon-btn" href={`tel:${b.phone.replace(/\s/g, '')}`} aria-label={`Call ${b.lead}`}><Icon name="phone" size={18} /></a>}
      {b.canCheckIn && <Button size="sm" variant="outline" loading={check.isPending}
        onClick={() => check.mutate(undefined, { onSuccess: (r) => toast(r.valid ? `${b.lead} checked in` : r.message, r.valid ? undefined : 'error'), onError: (e) => toast(apiMessage(e), 'error') })}>Check in</Button>}
    </li>
  );
}

export function BookingPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useTripBooking(id);
  const toast = useToast();
  const w = useTravelWords();
  const ref = useRef<HTMLDialogElement>(null);
  const cancel = useTravelMutation((reason: string) => api.travel.cancelBooking(id, reason));
  const [reason, setReason] = useState('');
  const [confirm, setConfirm] = useState(false);
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const b = q.data;
  return (
    <dialog ref={ref} className="dialog" aria-labelledby="tb-t" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className="dialog__body">
        {q.isPending || !b ? <Skeleton height={260} radius={16} /> : (
          <>
            <div className="spread"><h2 id="tb-t">{b.number}</h2><span className={`tag tag--${tag(b)[0]}`}>{tag(b)[1]}</span></div>
            <p className="small muted">{b.title} · {fmtDate(b.date)} · {fmtTime(b.slot)}</p>
            <dl className="ledger">
              <div><dt>Lead {w.Person.toLowerCase()}</dt><dd>{b.lead}</dd></div>
              {b.phone && <div><dt>Phone</dt><dd><a href={`tel:${b.phone.replace(/\s/g, '')}`}>{b.phone}</a></dd></div>}
              <div><dt>{w.Person}s</dt><dd>{b.lines.map((l) => `${l.qty} ${l.label}`).join(', ')}</dd></div>
              {b.names.length > 0 && <div><dt>Names</dt><dd>{b.names.join(', ')}</dd></div>}
              {b.pickup && <div><dt>Pickup</dt><dd>{b.pickup}</dd></div>}
              <div><dt>Price</dt><dd>{formatMoney(b.subtotal, true)}</dd></div>
              {Number(b.discount) > 0 && <div><dt>Offer{b.offer ? ` · ${b.offer}` : ''}</dt><dd>−{formatMoney(b.discount, true)}</dd></div>}
              {Number(b.tax) > 0 && <div><dt>Tax</dt><dd>{formatMoney(b.tax, true)}</dd></div>}
              <div><dt>Customer paid</dt><dd>{formatMoney(b.total, true)} · {b.paymentLabel}</dd></div>
              {b.refund && <div><dt>Refund</dt><dd>{b.refund.label}{b.refund.status === 'refunded' ? ` · ${formatMoney(b.refund.amount, true)}` : ''}</dd></div>}
              {b.cancelReason && <div><dt>Cancelled by {b.cancelledBy.toLowerCase() || 'customer'}</dt><dd>{b.cancelReason}</dd></div>}
            </dl>
            <p className="small muted">Policy when booked: {b.policy}</p>
            <ol className="timeline">{b.timeline.map((t, i) => <li key={i}><strong>{t.label}</strong><span className="small muted"> · {when(t.at)}</span></li>)}</ol>
            {b.canCancel && (!confirm ? <button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirm(true)}>Cancel booking</button> : (
              <section className="editor">
                <p className="small muted">You’re cancelling, so the customer gets {formatMoney(b.total, true)} back in full, whatever the policy says, and sees your reason.</p>
                <label className="field"><span className="field__label">Reason the customer will see</span>
                  <input className="field__input" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Heavy rain alert" /></label>
                <div className="work__actions"><button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirm(false)}>Keep booking</button>
                  <Button size="sm" variant="danger" disabled={reason.trim().length < 4} loading={cancel.isPending}
                    onClick={() => cancel.mutate(reason.trim(), { onSuccess: () => { toast('Cancelled and refunded'); setConfirm(false); }, onError: (e) => toast(apiMessage(e), 'error') })}>Cancel & refund</Button></div>
              </section>))}
          </>
        )}
        <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Close</button></div>
      </div>
    </dialog>
  );
}

/** A day's departures or time slots: who's coming, from which pickup point, and who has checked in. */
export function TripsPage() {
  const w = useTravelWords();
  const [range, setRange] = useState<'today' | 'tomorrow' | 'date'>('today');
  const [date, setDate] = useState(ymd(new Date()));
  const day = range === 'today' ? ymd(new Date()) : range === 'tomorrow' ? addDays(1) : date;
  const q = useTripDay(day);
  const [open, setOpen] = useState<string | null>(null);
  const [shown, setShown] = useState<Record<string, boolean>>({});
  const d = q.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>{w.trips}</h1><p className="muted small">Who’s coming on each {w.trip}, pickup points and check-ins.</p></div>
        <div className="search-row">
          <div className="seg" role="tablist" aria-label="Day">{([['today', 'Today'], ['tomorrow', 'Tomorrow'], ['date', 'Pick date']] as const).map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={range === k} className={`seg__btn ${range === k ? 'is-active' : ''}`} onClick={() => setRange(k)}>{l}</button>))}</div>
          {range === 'date' && <input type="date" className="field__input search-row__date" aria-label="Date" value={date} onChange={(e) => setDate(e.target.value)} />}
        </div>
        {d && <dl className="money-hero">
          <div><dt>{w.trips} with bookings</dt><dd>{d.summary.trips}</dd></div>
          <div><dt>{cap(w.people)}</dt><dd>{d.summary.travellers}</dd></div>
          <div><dt>Checked in</dt><dd>{d.summary.checkedIn}</dd></div>
        </dl>}
        {d?.closed && <p className="dash__error small" role="status">You’re closed on {fmtDate(d.date)}: {d.closed}</p>}
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d!.trips.length === 0 ? <Empty icon="compass" title={`Nothing runs on ${fmtDate(d!.date)}.`} message={`Your ${w.listings.toLowerCase()} set which days and times run.`} /> : d!.trips.map((t) => {
          const key = `${t.offeringId}-${t.time}`;
          const pct = t.capacity ? Math.round((t.booked * 100) / t.capacity) : 0;
          return (
            <section key={key} className="mod">
              <div className="spread">
                <h2 className="mod__title"><span className="show-time"><strong>{fmtTime(t.time)}</strong></span>{t.title}</h2>
                <span className={`tag tag--${t.booked >= t.capacity ? 'urgent' : t.booked ? 'success' : 'info'}`}>{t.booked}/{t.capacity} booked</span>
              </div>
              <span className="occ" aria-hidden="true"><span style={{ width: `${pct}%` }} /></span>
              <p className="small muted">{t.kindLabel} · {t.travellers} {w.people} · {t.checkedIn} checked in{t.pickups.length ? ` · ${t.pickups.map((p) => `${p.point} ${p.travellers}`).join(' · ')}` : ''}</p>
              {t.bookings.length > 0 && (
                <>
                  <button type="button" className="btn btn--ghost btn--sm" aria-expanded={!!shown[key]} onClick={() => setShown((s) => ({ ...s, [key]: !s[key] }))}>
                    {shown[key] ? 'Hide' : 'Show'} {t.bookings.length} booking{t.bookings.length === 1 ? '' : 's'}</button>
                  {shown[key] && <ul className="mlist">{t.bookings.map((b) => <BookingRow key={b.id} b={b} onOpen={() => setOpen(b.id)} />)}</ul>}
                </>
              )}
            </section>
          );
        })}
        {open && <BookingPanel id={open} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}

/** Every booking: today, upcoming, completed and cancelled, searchable by number, name, phone or entry code. */
export function TripBookingsPage() {
  const w = useTravelWords();
  const [view, setView] = useState('today');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const res = useTripBookings({ view, q, page });
  const d = res.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Bookings</h1><p className="muted small">What customers booked with you on Click. New bookings appear here as they happen.</p></div>
        <div className="seg seg--wrap" role="tablist" aria-label="Filter bookings">
          {(d?.views ?? []).map((v) => <button key={v.key} type="button" role="tab" aria-selected={view === v.key} className={`seg__btn ${view === v.key ? 'is-active' : ''}`} onClick={() => { setView(v.key); setPage(1); }}>{v.label} · {v.count}</button>)}
        </div>
        <div className="search-row"><input className="field__input" type="search" placeholder="Booking number, name, phone or entry code" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        {res.isPending ? <Skeleton height={220} radius={20} /> : res.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(res.error)}</p><Button onClick={() => void res.refetch()}>Try again</Button></div>
        ) : d!.results.length === 0 ? <Empty icon="ticket" title="No bookings here." message={q ? 'Nothing matches your search.' : `Bookings for your ${w.listings.toLowerCase()} will appear here.`} /> : (
          <section className="mod"><ul className="mlist">{d!.results.map((b) => (
            <li key={b.id} className={`mitem ${b.status === 'cancelled' ? 'mitem--off' : ''}`}>
              <button type="button" className="mitem__main shop-row" onClick={() => setOpen(b.id)} aria-label={`Open booking ${b.number}`}>
                <span className="show-time"><strong>{fmtTime(b.slot)}</strong><span className="small muted">{fmtDate(b.date)}</span></span>
                <span className="mitem__text">
                  <span className="mitem__name">{b.lead}<span className={`tag tag--${tag(b)[0]}`}>{tag(b)[1]}</span></span>
                  <span className="small muted">{b.number} · {b.title} · {b.travellers} {w.people}{b.pickup ? ` · ${b.pickup}` : ''} · {formatMoney(b.total)}</span>
                </span>
              </button>
            </li>))}</ul></section>
        )}
        {d && (page > 1 || d.hasMore) && <div className="pager"><Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage((x) => x - 1)}>Previous</Button>
          <span className="small muted">Page {page} · {d.total} bookings</span><Button size="sm" variant="outline" disabled={!d.hasMore} onClick={() => setPage((x) => x + 1)}>Next</Button></div>}
        {open && <BookingPanel id={open} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}

/** Check-in: the 8-character entry code on the customer's booking, or the booking number. */
export function TripCheckInPage() {
  const w = useTravelWords();
  const check = useTravelMutation((code: string) => api.travel.checkIn(code));
  const [code, setCode] = useState('');
  const [result, setResult] = useState<TripCheckIn | null>(null);
  const submit = () => {
    const v = code.trim();
    if (!v) return;
    check.mutate(v, { onSuccess: (r) => { setResult(r); setCode(''); }, onError: (e) => setResult({ valid: false, code: 'error', message: apiMessage(e), booking: null }) });
  };
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Check-in</h1><p className="muted small">Enter the entry code from the customer’s booking (or the booking number). Each booking checks in once, on the day of the {w.trip}.</p></div>
        <section className="mod editor">
          <form className="search-row" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <input className="field__input" autoCapitalize="characters" placeholder="Entry code or BKG-…" aria-label="Entry code or booking number" value={code} onChange={(e) => setCode(e.target.value)} />
            <Button type="submit" loading={check.isPending} disabled={!code.trim()}>Check</Button>
          </form>
        </section>
        {result && (
          <section className={`entry-result entry-result--${result.valid ? 'ok' : 'bad'}`} role="status" aria-live="assertive">
            <p className="entry-result__verdict"><Icon name={result.valid ? 'check' : 'close'} size={28} /> {result.valid ? 'VALID' : 'INVALID'}</p>
            <p>{result.message}</p>
            {result.booking && <p className="small"><strong>{result.booking.number}</strong> · {result.booking.title} · {fmtDate(result.booking.date)} {fmtTime(result.booking.slot)} · {result.booking.lead} · {result.booking.lines.map((l) => `${l.qty} ${l.label}`).join(', ')}{result.booking.pickup ? ` · ${result.booking.pickup}` : ''}</p>}
          </section>
        )}
      </div>
    </AppShell>
  );
}
