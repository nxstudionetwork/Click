import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { HotelAction, HotelReservation } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { Empty } from '../../features/home/sections';
import { useReservation, useReservationAction, useReservations } from '../../features/hotel/queries';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

const TONE: Record<string, string> = { arriving: 'urgent', in_house: 'active', confirmed: 'info', pending_payment: 'info', completed: 'success',
  cancelled: 'muted', no_show: 'muted' };
const d = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useReservation(id);
  const act = useReservationAction();
  const toast = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const [roomId, setRoomId] = useState('');
  const [confirm, setConfirm] = useState<HotelAction | null>(null);
  const [roomError, setRoomError] = useState('');
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const r = q.data;

  const run = (a: HotelAction, reason?: string) => {
    setRoomError('');
    act.mutate({ id, action: a.key, roomId: roomId || undefined, reason }, {
      onSuccess: () => { toast(`${a.label}: done`); setConfirm(null); void q.refetch(); },
      onError: (e) => { const f = fieldErrors(e); setRoomError(f.roomId ?? ''); toast(apiMessage(e), 'error'); },
    });
  };
  const needsRoom = (a: HotelAction) => a.key === 'assign_room';

  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="res-t" onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => { if (e.target === ref.current) onClose(); }}>
      <div className="dialog__body">
        {q.isPending || !r ? <Skeleton height={240} radius={16} /> : (
          <>
            <div className="spread">
              <h2 id="res-t">{r.guest}</h2>
              <span className={`tag tag--${TONE[r.status] ?? 'info'}`}>{r.statusLabel}</span>
            </div>
            <p className="small muted mono">{r.number} · booked {when(r.bookedAt)}</p>
            <dl className="ledger">
              <div><dt>Stay</dt><dd>{d(r.checkIn)} – {d(r.checkOut)} · {r.nights} night{r.nights > 1 ? 's' : ''}</dd></div>
              <div><dt>Room</dt><dd>{r.rooms} × {r.roomType}{r.roomNumber ? ` · Room ${r.roomNumber}` : ''}</dd></div>
              <div><dt>Guests</dt><dd>{r.adults} adult{r.adults > 1 ? 's' : ''}{r.children ? `, ${r.children} children` : ''}{r.otherGuests.length ? ` · ${r.otherGuests.join(', ')}` : ''}</dd></div>
              <div><dt>Rate</dt><dd>{r.rate} · {r.mealPlan}</dd></div>
              <div><dt>Phone</dt><dd><a href={`tel:${r.phone.replace(/\s/g, '')}`}>{r.phone}</a></dd></div>
              <div><dt>Total</dt><dd>{formatMoney(r.total, true)}{Number(r.discount) > 0 ? ` (incl. ${formatMoney(r.discount)} off${r.offer ? ` · ${r.offer}` : ''})` : ''}</dd></div>
              <div><dt>Payment</dt><dd>{r.paymentLabel}{Number(r.refunded) > 0 ? ` · refunded ${formatMoney(r.refunded, true)}` : ''}</dd></div>
              <div><dt>Policy</dt><dd>{r.refundable ? (r.freeCancelUntil ? `Free cancellation until ${when(r.freeCancelUntil)}, then ${r.cancelFeePercent}% fee` : `${r.cancelFeePercent}% fee`) : 'Non-refundable'}</dd></div>
            </dl>
            {r.specialRequests && <p className="ticket__instr"><Icon name="alert" size={16} /> “{r.specialRequests}”</p>}
            {r.cancelReason && <p className="small muted">{r.cancelReason}</p>}
            {r.actions.some((a) => a.key === 'check_in' || a.key === 'assign_room') && (
              <label className="field">
                <span className="field__label">Room number</span>
                <select className="field__input" value={roomId} onChange={(e) => setRoomId(e.target.value)}>
                  <option value="">{r.assignableRooms.length ? 'Choose a room' : 'No free room numbers (add them in Housekeeping)'}</option>
                  {r.assignableRooms.map((x) => <option key={x.id} value={x.id}>{x.number} · {x.statusLabel}</option>)}
                </select>
                {roomError && <span className="field__error">{roomError}</span>}
              </label>
            )}
            <div className="work__actions">
              {r.actions.map((a) => (
                <Button key={a.key} size="sm" variant={a.style === 'danger' ? 'danger' : a.style === 'primary' ? 'primary' : 'outline'}
                  disabled={needsRoom(a) && !roomId} loading={act.isPending && act.variables?.action === a.key}
                  onClick={() => (a.confirm || a.needsReason ? setConfirm(a) : run(a))}>{a.label}</Button>
              ))}
            </div>
            {r.history.length > 0 && (
              <details className="faq"><summary className="small"><strong>History</strong></summary>
                <ul className="help">{r.history.map((h, i) => <li key={i} className="small">{when(h.at)} · {h.note || h.to}</li>)}</ul></details>
            )}
            <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Close</button></div>
            <ConfirmDialog open={!!confirm} title={confirm?.label ?? ''} message={confirm?.confirm ?? ''} confirmLabel={confirm?.label ?? ''}
              tone={confirm?.style === 'danger' ? 'danger' : 'primary'} needsReason={!!confirm?.needsReason} reasonLabel="Reason the guest will see"
              pending={act.isPending} error={act.error ? apiMessage(act.error) : null} onClose={() => setConfirm(null)}
              onConfirm={(reason) => confirm && run(confirm, reason)} />
          </>
        )}
      </div>
    </dialog>
  );
}

function Row({ r, onOpen }: { r: HotelReservation; onOpen: () => void }) {
  return (
    <li className={`work work--${TONE[r.status] ?? 'info'}`}>
      <button type="button" className="res-row" onClick={onOpen} aria-label={`${r.guest}, ${r.statusLabel}. Open`}>
        <span className="res-row__main">
          <strong>{r.guest}</strong>
          <span className="small muted">{r.rooms} × {r.roomType}{r.roomNumber ? ` · Room ${r.roomNumber}` : ''} · {r.adults + r.children} guest{r.adults + r.children > 1 ? 's' : ''}</span>
          <span className="small">{d(r.checkIn)} – {d(r.checkOut)} · {r.nights}N · <span className="mono">{r.number}</span></span>
        </span>
        <span className="res-row__side">
          <span className={`tag tag--${TONE[r.status] ?? 'info'}`}>{r.statusLabel}</span>
          <strong>{formatMoney(r.total)}</strong>
          <span className="small muted">{r.paymentLabel}</span>
        </span>
      </button>
    </li>
  );
}

/** Every reservation: arrivals, in-house, departures, upcoming, past and cancelled, with search and a date filter. */
export function ReservationsPage() {
  const [params, setParams] = useSearchParams();
  const view = params.get('view') ?? 'arrivals';
  const [q, setQ] = useState('');
  const [date, setDate] = useState('');
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const res = useReservations({ view: q || date ? '' : view, q, date, page });
  const data = res.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Reservations</h1><p className="muted small">Updates every few seconds. Tap a guest for details, room and actions.</p></div>
        <div className="seg seg--wrap" role="tablist" aria-label="Reservation views">
          {(data?.views ?? []).map((v) => (
            <button key={v.key} type="button" role="tab" aria-selected={view === v.key && !q && !date} className={`seg__btn ${view === v.key && !q && !date ? 'is-active' : ''}`}
              onClick={() => { setQ(''); setDate(''); setPage(1); setParams({ view: v.key }); }}>{v.label}{v.count !== null ? ` · ${v.count}` : ''}</button>
          ))}
        </div>
        <div className="search-row">
          <input className="field__input" type="search" placeholder="Search guest, phone or booking number" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          <input className="field__input search-row__date" type="date" aria-label="Staying on" value={date} onChange={(e) => { setDate(e.target.value); setPage(1); }} />
        </div>
        {res.isPending ? <Skeleton height={160} radius={20} /> : res.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(res.error)}</p><Button onClick={() => void res.refetch()}>Try again</Button></div>
        ) : data!.results.length === 0 ? (
          <Empty icon="hotel" title="No reservations here." message={q || date ? 'Nothing matches your search.' : 'New bookings from Click customers appear here.'} />
        ) : (
          <ul className="work-list">{data!.results.map((r) => <Row key={r.id} r={r} onOpen={() => setOpen(r.id)} />)}</ul>
        )}
        {data && (page > 1 || data.hasMore) && (
          <div className="pager">
            <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
            <span className="small muted">Page {page}</span>
            <Button size="sm" variant="outline" disabled={!data.hasMore} onClick={() => setPage((p) => p + 1)}>Next</Button>
          </div>
        )}
        {open && <Detail id={open} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}
