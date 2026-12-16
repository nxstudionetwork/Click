import { useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useHotelInsights, useHotelMutation, useHotelOffers, useHousekeeping } from '../../features/hotel/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

const HK_TONE: Record<string, string> = { clean: 'success', inspected: 'success', dirty: 'urgent', out_of_order: 'muted' };

/** Rooms by status: who cleans what, what's occupied, what's out of order. Check-out marks a room for cleaning. */
export function HousekeepingPage() {
  const q = useHousekeeping();
  const toast = useToast();
  const update = useHotelMutation(({ id, ...body }: { id: string; status?: string; note?: string; remove?: boolean }) => api.hotel.updateHkRoom(id, body));
  const add = useHotelMutation((body: { roomTypeId: string; numbers: string; floor?: string }) => api.hotel.addRooms(body));
  const [form, setForm] = useState({ roomTypeId: '', numbers: '', floor: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState('');
  const d = q.data;
  const rooms = (d?.rooms ?? []).filter((r) => !filter || (filter === 'occupied' ? r.occupied : r.status === filter));
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Housekeeping</h1><p className="muted small">Room numbers, cleaning and maintenance. Check-out marks a room “Needs cleaning”.</p></div>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d && (
          <>
            <div className="seg seg--wrap" role="group" aria-label="Filter rooms">
              <button type="button" className={`seg__btn ${!filter ? 'is-active' : ''}`} onClick={() => setFilter('')}>All · {d.rooms.length}</button>
              <button type="button" className={`seg__btn ${filter === 'occupied' ? 'is-active' : ''}`} onClick={() => setFilter('occupied')}>Occupied · {d.summary.occupied ?? 0}</button>
              {d.statuses.map((s) => <button key={s.value} type="button" className={`seg__btn ${filter === s.value ? 'is-active' : ''}`} onClick={() => setFilter(s.value)}>{s.label} · {d.summary[s.value] ?? 0}</button>)}
            </div>
            {rooms.length === 0 ? <Empty icon="hotel" title={d.rooms.length ? 'No rooms match.' : 'No room numbers yet.'} message="Add your room numbers below to assign rooms at check-in and track cleaning." /> : (
              <ul className="hk-grid">
                {rooms.map((r) => (
                  <li key={r.id} className={`hk hk--${HK_TONE[r.status] ?? 'info'}`}>
                    <div className="spread"><strong className="hk__num">{r.number}</strong>
                      {r.occupied ? <span className="tag tag--active">Occupied</span> : r.arrivingToday ? <span className="tag tag--urgent">Arriving</span> : null}</div>
                    <span className="small muted">{r.roomType}{r.floor ? ` · Floor ${r.floor}` : ''}</span>
                    <select className="field__input" aria-label={`Room ${r.number} status`} value={r.status}
                      onChange={(e) => update.mutate({ id: r.id, status: e.target.value }, { onError: (err) => toast(apiMessage(err), 'error') })}>
                      {d.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                    </select>
                    {r.note && <span className="small">{r.note}</span>}
                  </li>
                ))}
              </ul>
            )}
            <form className="mod editor" noValidate onSubmit={(e) => {
              e.preventDefault(); setErrors({});
              add.mutate(form, { onSuccess: () => { toast('Rooms added'); setForm((f) => ({ ...f, numbers: '' })); },
                onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
            }}>
              <h2 className="mod__title"><Icon name="plus" size={18} />Add room numbers</h2>
              <div className="editor__grid">
                <label className="field"><span className="field__label">Room type</span>
                  <select className="field__input" value={form.roomTypeId} onChange={(e) => setForm((f) => ({ ...f, roomTypeId: e.target.value }))}>
                    <option value="">Choose…</option>
                    {d.roomTypes.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.listed}/{t.totalUnits} numbered)</option>)}
                  </select>{errors.roomTypeId && <span className="field__error">{errors.roomTypeId}</span>}</label>
                <label className="field"><span className="field__label">Room numbers, comma separated</span>
                  <input className="field__input" placeholder="101, 102, 103" value={form.numbers} onChange={(e) => setForm((f) => ({ ...f, numbers: e.target.value }))} />
                  {errors.numbers && <span className="field__error">{errors.numbers}</span>}</label>
                <label className="field"><span className="field__label">Floor (optional)</span>
                  <input className="field__input" value={form.floor} onChange={(e) => setForm((f) => ({ ...f, floor: e.target.value }))} /></label>
              </div>
              <div className="dialog__actions"><Button type="submit" size="sm" loading={add.isPending}>Add rooms</Button></div>
            </form>
          </>
        )}
      </div>
    </AppShell>
  );
}

/** Hotel offers: created here, approved by Click, then applied to bookings automatically. */
export function HotelOffersPage() {
  const q = useHotelOffers();
  const toast = useToast();
  const pause = useHotelMutation(({ id, paused }: { id: string; paused: boolean }) => api.hotel.pauseOffer(id, paused));
  const create = useHotelMutation((body: Record<string, unknown>) => api.hotel.createOffer(body));
  const [adding, setAdding] = useState(false);
  const inAMonth = () => { const x = new Date(Date.now() + 30 * 86_400_000); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; };
  const [f, setF] = useState({ title: '', kind: 'early', percent: '15', minNights: '1', minDaysAhead: '', code: '', endDate: inAMonth() });
  const [errors, setErrors] = useState<Record<string, string>>({});
  return (
    <AppShell>
      <div className="page">
        <div className="page__head spread">
          <div><h1>Offers</h1><p className="muted small">Discounts on your rooms. Click checks each offer before guests see it.</p></div>
          {!adding && <Button size="sm" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> New offer</Button>}
        </div>
        {adding && q.data && (
          <form className="mod editor" noValidate onSubmit={(e) => {
            e.preventDefault(); setErrors({});
            const { endDate, ...rest } = f;
            create.mutate({ ...rest, endsAt: `${endDate}T23:59:00` }, {
              onSuccess: () => { toast('Sent to Click for review'); setAdding(false); },
              onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
          }}>
            <h2 className="mod__title">New offer</h2>
            <label className="field"><span className="field__label">Title guests see</span>
              <input className="field__input" maxLength={100} placeholder="e.g. Book 30 days ahead, save 15%" value={f.title} onChange={(e) => setF((x) => ({ ...x, title: e.target.value }))} />
              {errors.title && <span className="field__error">{errors.title}</span>}</label>
            <div className="seg seg--wrap">{q.data.kinds.map((k) => (
              <button key={k.value} type="button" className={`seg__btn ${f.kind === k.value ? 'is-active' : ''}`} aria-pressed={f.kind === k.value} onClick={() => setF((x) => ({ ...x, kind: k.value }))}>{k.label}</button>
            ))}</div>
            <div className="editor__grid">
              <label className="field"><span className="field__label">Discount (5–60%)</span>
                <input className="field__input" inputMode="numeric" value={f.percent} onChange={(e) => setF((x) => ({ ...x, percent: e.target.value }))} />
                {errors.percent && <span className="field__error">{errors.percent}</span>}</label>
              <label className="field"><span className="field__label">Minimum nights</span>
                <input className="field__input" inputMode="numeric" value={f.minNights} onChange={(e) => setF((x) => ({ ...x, minNights: e.target.value }))} /></label>
              {f.kind === 'early' && <label className="field"><span className="field__label">Book at least (days ahead)</span>
                <input className="field__input" inputMode="numeric" value={f.minDaysAhead} onChange={(e) => setF((x) => ({ ...x, minDaysAhead: e.target.value }))} /></label>}
              {f.kind === 'coupon' && <label className="field"><span className="field__label">Coupon code</span>
                <input className="field__input" value={f.code} onChange={(e) => setF((x) => ({ ...x, code: e.target.value.toUpperCase() }))} />
                {errors.code && <span className="field__error">{errors.code}</span>}</label>}
              <label className="field"><span className="field__label">Ends on</span>
                <input className="field__input" type="date" value={f.endDate} onChange={(e) => setF((x) => ({ ...x, endDate: e.target.value }))} />
                {errors.endsAt && <span className="field__error">{errors.endsAt}</span>}</label>
            </div>
            <div className="dialog__actions">
              <button type="button" className="btn btn--ghost" onClick={() => setAdding(false)}>Cancel</button>
              <Button type="submit" loading={create.isPending}>Send for review</Button>
            </div>
          </form>
        )}
        {q.isPending ? <Skeleton height={140} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p>
          : q.data.offers.length === 0 ? <Empty icon="tag" title="No offers yet." message="Early-booking, long-stay or weekend discounts help fill rooms." /> : (
          <ul className="work-list">
            {q.data.offers.map((o) => (
              <li key={o.id} className={`work work--${o.state === 'live' ? 'success' : o.state === 'rejected' ? 'urgent' : 'info'}`}>
                <div className="work__head">
                  <span className="work__icon" aria-hidden="true"><Icon name="tag" size={20} /></span>
                  <div className="work__title"><h3>{o.title}</h3>
                    <p className="muted small">{o.percent}% off · {o.kindLabel}{o.minNights > 1 ? ` · ${o.minNights}+ nights` : ''}{o.code ? ` · code ${o.code}` : ''} · until {new Date(o.endsAt).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} · used {o.used}×</p></div>
                  <div className="work__meta"><span className="tag">{o.stateLabel}</span></div>
                </div>
                {o.reviewNote && <p className="small muted">Click: {o.reviewNote}</p>}
                {(o.state === 'live' || o.state === 'paused' || o.state === 'scheduled') && (
                  <div className="work__actions"><Button size="sm" variant="outline" loading={pause.isPending && pause.variables?.id === o.id}
                    onClick={() => pause.mutate({ id: o.id, paused: o.state !== 'paused' }, { onError: (e) => toast(apiMessage(e), 'error') })}>{o.state === 'paused' ? 'Resume' : 'Pause'}</Button></div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </AppShell>
  );
}

/** Occupancy, ADR, RevPAR and booking behaviour from real stays (taxes excluded). */
export function HotelInsightsPage() {
  const [days, setDays] = useState(30);
  const q = useHotelInsights(days);
  const d = q.data;
  const max = Math.max(1, ...(d?.byDay ?? []).map((x) => Number(x.revenue)));
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Insights</h1><p className="muted small">From your stays on Click.</p></div>
          <div className="seg">{[7, 30, 90].map((n) => <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n)}>{n} days</button>)}</div></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <dl className="money-hero">
              <div><dt>Occupancy</dt><dd>{d.occupancy === null ? '—' : `${d.occupancy}%`}</dd></div>
              <div><dt>Room revenue</dt><dd>{formatMoney(d.roomRevenue)}</dd></div>
              <div><dt>ADR (avg. daily rate)</dt><dd>{d.adr ? formatMoney(d.adr) : '—'}</dd></div>
              <div><dt>RevPAR</dt><dd>{d.revpar ? formatMoney(d.revpar) : '—'}</dd></div>
            </dl>
            <section className="mod">
              <h2 className="mod__title"><Icon name="chart" size={18} />Revenue by night</h2>
              <div className="vbars" role="img" aria-label="Room revenue by night">
                {d.byDay.map((x) => <span key={x.date} className="vbars__bar" style={{ height: `${Math.max(2, (Number(x.revenue) / max) * 100)}%` }}
                  title={`${x.date}: ${formatMoney(x.revenue)} · ${x.rooms} rooms`} />)}
              </div>
            </section>
            <section className="mod">
              <dl className="ledger">
                <div><dt>Room nights sold</dt><dd>{d.roomNights} of {d.capacity}</dd></div>
                <div><dt>Bookings made</dt><dd>{d.bookings}</dd></div>
                <div><dt>Cancelled</dt><dd>{d.cancelled}{d.cancellationRate !== null ? ` (${d.cancellationRate}%)` : ''}</dd></div>
                <div><dt>No-shows</dt><dd>{d.noShows}</dd></div>
                <div><dt>Booked ahead (avg.)</dt><dd>{d.avgLeadDays === null ? '—' : `${d.avgLeadDays} days`}</dd></div>
                <div><dt>Length of stay (avg.)</dt><dd>{d.avgStayNights === null ? '—' : `${d.avgStayNights} nights`}</dd></div>
                <div><dt>Guest rating</dt><dd>{d.rating.count ? `${d.rating.average}★ · ${d.rating.count} reviews` : 'No reviews yet'}</dd></div>
              </dl>
            </section>
            {d.byRoomType.length > 0 && (
              <section className="mod"><h2 className="mod__title"><Icon name="hotel" size={18} />By room type</h2>
                <ol className="rank">{d.byRoomType.map((r) => <li key={r.name}><span>{r.name}</span><span className="muted small">{r.roomNights} nights · {formatMoney(r.revenue)}</span></li>)}</ol></section>
            )}
            <p className="small muted">{d.note}</p>
          </>
        )}
      </div>
    </AppShell>
  );
}
