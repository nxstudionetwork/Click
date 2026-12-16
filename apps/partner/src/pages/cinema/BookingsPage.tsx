import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { CinemaBooking, CinemaCheckIn } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useCinemaBooking, useCinemaBookings, useCinemaMutation, useCinemaSchedule } from '../../features/cinema/queries';
import { api } from '../../lib/api';
import { apiMessage } from '../../lib/format';
import { formatMoney } from '../../lib/money';
import { clock, dayLabel, ymd } from './SchedulePage';

const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

function bookingTag(b: CinemaBooking): [string, string] {
  if (b.status === 'cancelled') return ['muted', b.refund?.label ?? 'Cancelled'];
  if (b.checkedInAt) return ['success', 'Entered'];
  return new Date(b.startsAt) < new Date() ? ['muted', 'Not checked in'] : ['info', 'Confirmed'];
}

function BookingPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useCinemaBooking(id);
  const toast = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const cancel = useCinemaMutation((reason: string) => api.cinema.cancelBooking(id, reason));
  const [reason, setReason] = useState('');
  const [confirm, setConfirm] = useState(false);
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const b = q.data;
  return (
    <dialog ref={ref} className="dialog" aria-labelledby="bp-t" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className="dialog__body">
        {q.isPending || !b ? <Skeleton height={260} radius={16} /> : (
          <>
            <div className="spread"><h2 id="bp-t">{b.reference}</h2><span className={`tag tag--${bookingTag(b)[0]}`}>{bookingTag(b)[1]}</span></div>
            <p className="small muted">{b.title} · {dayLabel(b.startsAt)}, {clock(b.startsAt)} · {b.screen}</p>
            <dl className="ledger">
              <div><dt>Customer</dt><dd>{b.customer}</dd></div>
              <div><dt>Seats</dt><dd>{b.seats.join(', ') || '—'}</dd></div>
              <div><dt>Tickets</dt><dd>{formatMoney(b.amount, true)}</dd></div>
              {Number(b.food) > 0 && <div><dt>Food & drinks</dt><dd>{formatMoney(b.food, true)}</dd></div>}
              {Number(b.discount) > 0 && <div><dt>Offer{b.offer ? ` · ${b.offer}` : ''}</dt><dd>−{formatMoney(b.discount, true)}</dd></div>}
              <div><dt>Customer paid</dt><dd>{formatMoney(b.total, true)} · {b.payment.label}{b.payment.method ? ` (${b.payment.method})` : ''}</dd></div>
              {b.refund && <div><dt>Refund</dt><dd>{b.refund.label}{b.refund.status !== 'none' ? ` · ${formatMoney(b.refund.amount, true)}` : ''}</dd></div>}
              {b.cancelReason && <div><dt>Reason</dt><dd>{b.cancelReason}</dd></div>}
            </dl>
            {b.foodItems.length > 0 && <p className="small">{b.foodItems.map((f) => `${f.quantity} × ${f.name}`).join(' · ')}</p>}
            <ol className="timeline">{b.timeline.map((t, i) => <li key={i}><strong>{t.label}</strong><span className="small muted"> · {when(t.at)}</span></li>)}</ol>
            {b.canCancel && !b.checkedInAt && (
              !confirm ? <button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirm(true)}>Cancel booking</button> : (
                <section className="editor">
                  <p className="small muted">The customer is refunded {formatMoney(b.total, true)} in full and told your reason. This can’t be undone.</p>
                  <label className="field"><span className="field__label">Reason the customer will see</span>
                    <input className="field__input" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
                  <div className="work__actions"><button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirm(false)}>Keep booking</button>
                    <Button size="sm" variant="danger" disabled={reason.trim().length < 4} loading={cancel.isPending}
                      onClick={() => cancel.mutate(reason.trim(), { onSuccess: () => { toast('Booking cancelled and refunded'); setConfirm(false); }, onError: (e) => toast(apiMessage(e), 'error') })}>Cancel & refund</Button></div>
                </section>)
            )}
          </>
        )}
        <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Close</button></div>
      </div>
    </dialog>
  );
}

/** Every booking for your shows: today, upcoming, completed, cancelled and refunded, searchable. */
export function CinemaBookingsPage() {
  const [view, setView] = useState('today');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const res = useCinemaBookings({ view, q, page });
  const d = res.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Bookings</h1><p className="muted small">Tickets customers booked for your shows on Click. New bookings appear here as they happen.</p></div>
        <div className="seg seg--wrap" role="tablist" aria-label="Filter bookings">
          {(d?.views ?? []).map((v) => <button key={v.key} type="button" role="tab" aria-selected={view === v.key} className={`seg__btn ${view === v.key ? 'is-active' : ''}`} onClick={() => { setView(v.key); setPage(1); }}>{v.label} · {v.count}</button>)}
        </div>
        <div className="search-row"><input className="field__input" type="search" placeholder="Booking ID, customer, title, screen or seat" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        {res.isPending ? <Skeleton height={220} radius={20} /> : res.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(res.error)}</p><Button onClick={() => void res.refetch()}>Try again</Button></div>
        ) : d!.results.length === 0 ? <Empty icon="ticket" title="No bookings here." message={q ? 'Nothing matches your search.' : 'Bookings for your shows will appear here.'} /> : (
          <section className="mod"><ul className="mlist">{d!.results.map((b) => (
            <li key={b.id} className={`mitem ${b.status === 'cancelled' ? 'mitem--off' : ''}`}>
              <button type="button" className="mitem__main shop-row" onClick={() => setOpen(b.id)} aria-label={`Open booking ${b.reference}`}>
                <span className="show-time"><strong>{clock(b.startsAt)}</strong><span className="small muted">{dayLabel(b.startsAt)}</span></span>
                <span className="mitem__text">
                  <span className="mitem__name">{b.reference}<span className={`tag tag--${bookingTag(b)[0]}`}>{bookingTag(b)[1]}</span></span>
                  <span className="small muted">{b.title} · {b.screen} · {b.seats.join(', ') || `${b.tickets} seats`} · {b.customer} · {formatMoney(b.total)}</span>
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

interface Detector { detect: (src: CanvasImageSource) => Promise<{ rawValue: string }[]> }

/** Door check: scan the customer's Click. ticket QR (where the browser supports it) or type the booking ID. */
export function EntryPage() {
  const [params, setParams] = useSearchParams();
  const showId = params.get('show') ?? '';
  const today = useCinemaSchedule({ date: ymd(new Date()), days: 1 });
  const check = useCinemaMutation(({ code }: { code: string }) => api.cinema.checkIn(code, showId || undefined));
  const [code, setCode] = useState('');
  const [result, setResult] = useState<CinemaCheckIn | null>(null);
  const [scanning, setScanning] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const canScan = typeof window !== 'undefined' && 'BarcodeDetector' in window && !!navigator.mediaDevices?.getUserMedia;
  const shows = useMemo(() => (today.data?.shows ?? []).filter((s) => s.state !== 'cancelled' && s.state !== 'completed'), [today.data]);
  const submit = (c: string) => {
    const v = c.trim();
    if (!v) return;
    check.mutate({ code: v }, { onSuccess: (r) => { setResult(r); setCode(''); }, onError: (e) => setResult({ valid: false, code: 'error', message: apiMessage(e), booking: null }) });
  };

  useEffect(() => {
    if (!scanning) return undefined;
    let stream: MediaStream | null = null;
    let stop = false;
    const Ctor = (window as unknown as { BarcodeDetector: new (o: { formats: string[] }) => Detector }).BarcodeDetector;
    const detector = new Ctor({ formats: ['qr_code'] });
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
        if (!video.current) return;
        video.current.srcObject = stream;
        await video.current.play();
        while (!stop) {
          const found = await detector.detect(video.current).catch(() => []);
          if (found[0]?.rawValue) { setScanning(false); submit(found[0].rawValue); return; }
          await new Promise((r) => setTimeout(r, 300));
        }
      } catch {
        setScanning(false);
        setResult({ valid: false, code: 'camera', message: 'Couldn’t open the camera. Type the booking ID instead.', booking: null });
      }
    })();
    return () => { stop = true; stream?.getTracks().forEach((t) => t.stop()); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scanning]);

  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Ticket entry</h1><p className="muted small">Scan the QR on the customer’s ticket or type the booking ID. Each ticket enters once.</p></div>
        <section className="mod editor">
          <label className="field"><span className="field__label">Checking for</span>
            <select className="field__input" value={showId} onChange={(e) => { const p = new URLSearchParams(params); if (e.target.value) p.set('show', e.target.value); else p.delete('show'); setParams(p, { replace: true }); }}>
              <option value="">Any show today</option>
              {shows.map((s) => <option key={s.id} value={s.id}>{clock(s.startsAt)} · {s.title} · {s.screen} ({s.checkedIn}/{s.sold} in)</option>)}
            </select></label>
          <form className="search-row" onSubmit={(e) => { e.preventDefault(); submit(code); }}>
            <input className="field__input" autoCapitalize="characters" placeholder="BKG-XXXXXXXX or ticket code" aria-label="Booking ID or ticket code" value={code} onChange={(e) => setCode(e.target.value)} />
            <Button type="submit" loading={check.isPending} disabled={!code.trim()}>Check</Button>
          </form>
          {canScan && (scanning
            ? <><video ref={video} className="scan-video" muted playsInline /><button type="button" className="btn btn--ghost btn--sm" onClick={() => setScanning(false)}>Stop camera</button></>
            : <Button variant="outline" onClick={() => { setResult(null); setScanning(true); }}><Icon name="scan" size={18} /> Scan QR</Button>)}
        </section>
        {result && (
          <section className={`entry-result entry-result--${result.valid ? 'ok' : 'bad'}`} role="status" aria-live="assertive">
            <p className="entry-result__verdict"><Icon name={result.valid ? 'check' : 'close'} size={28} /> {result.valid ? 'VALID' : 'INVALID'}</p>
            <p>{result.message}</p>
            {result.booking && <p className="small"><strong>{result.booking.reference}</strong> · {result.booking.title} · {clock(result.booking.startsAt)} · {result.booking.screen} · Seats {result.booking.seats.join(', ')} · {result.booking.customer}</p>}
          </section>
        )}
      </div>
    </AppShell>
  );
}
