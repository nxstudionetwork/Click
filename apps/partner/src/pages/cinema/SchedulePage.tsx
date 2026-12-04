import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { CinemaShow, CinemaShowDetail } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useCinemaMutation, useCinemaSchedule, useCinemaScreens, useCinemaShow, useCinemaTitles } from '../../features/cinema/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

export const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const addDays = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return ymd(d); };
export const clock = (iso: string) => new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
export const dayLabel = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
const priceKey = (code: string) => `price${code.charAt(0).toUpperCase()}${code.slice(1)}`;
export const SHOW_TONE: Record<CinemaShow['state'], string> = {
  scheduled: 'info', selling: 'success', almost_full: 'urgent', full: 'urgent', running: 'success', completed: 'muted', cancelled: 'muted',
};

function NewShow({ onDone, onCreated }: { onDone: () => void; onCreated: (id: string) => void }) {
  const titles = useCinemaTitles();
  const screens = useCinemaScreens();
  const toast = useToast();
  const save = useCinemaMutation((body: Parameters<typeof api.cinema.createShow>[0]) => api.cinema.createShow(body));
  const [f, setF] = useState({ eventId: '', screenId: '', date: addDays(1), time: '18:00', format: '', language: '' });
  const [prices, setPrices] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const title = titles.data?.titles.find((t) => t.id === f.eventId);
  const screen = screens.data?.screens.find((s) => s.id === f.screenId);
  useEffect(() => { const first = screens.data?.screens[0]; if (!f.screenId && first) setF((x) => ({ ...x, screenId: first.id })); }, [screens.data, f.screenId]);
  const ends = title?.runtime ? new Date(new Date(`${f.date}T${f.time}`).getTime() + title.runtime * 60_000) : null;
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <form className="mod editor" noValidate onSubmit={(e) => {
      e.preventDefault(); setErrors({});
      save.mutate({ eventId: f.eventId, screenId: f.screenId, startsAt: `${f.date}T${f.time}`, format: f.format || undefined, language: f.language || undefined,
        prices: (screen?.tiers ?? []).filter((t) => t.seats > 0).map((t) => ({ tier: t.code, price: prices[t.code] ?? '' })) }, {
        onSuccess: (s) => { toast('Show scheduled. Customers can book it now.'); onCreated((s as CinemaShowDetail).id); },
        onError: (er) => { setErrors(fieldErrors(er)); toast(apiMessage(er), 'error'); } });
    }}>
      <h2 className="mod__title">Schedule a show</h2>
      <div className="editor__grid">
        <label className="field"><span className="field__label">Title</span>
          <select className="field__input" value={f.eventId} onChange={(e) => setF((x) => ({ ...x, eventId: e.target.value, language: '' }))}>
            <option value="">Choose a title…</option>
            {(titles.data?.titles ?? []).map((t) => <option key={t.id} value={t.id}>{t.title}{t.certification ? ` (${t.certification})` : ''} · {t.statusLabel}</option>)}
          </select>{errors.eventId && <span className="field__error">{errors.eventId}</span>}</label>
        <label className="field"><span className="field__label">Screen</span>
          <select className="field__input" value={f.screenId} onChange={(e) => setF((x) => ({ ...x, screenId: e.target.value, format: '' }))}>
            {(screens.data?.screens ?? []).map((s) => <option key={s.id} value={s.id}>{s.name} · {s.capacity} seats</option>)}
          </select>{errors.screenId && <span className="field__error">{errors.screenId}</span>}</label>
        <label className="field"><span className="field__label">Date</span><input type="date" className="field__input" min={ymd(new Date())} value={f.date} onChange={set('date')} /></label>
        <label className="field"><span className="field__label">Start time</span><input type="time" className="field__input" value={f.time} onChange={set('time')} />
          {errors.startsAt && <span className="field__error">{errors.startsAt}</span>}</label>
        <label className="field"><span className="field__label">Format</span>
          <select className="field__input" value={f.format} onChange={set('format')}>
            {(screen?.formats ?? []).map((x) => <option key={x} value={x}>{x}</option>)}</select>{errors.format && <span className="field__error">{errors.format}</span>}</label>
        <label className="field"><span className="field__label">Language</span>
          <select className="field__input" value={f.language} onChange={set('language')}>
            {(title?.languages ?? []).map((x) => <option key={x} value={x}>{x}</option>)}</select>{errors.language && <span className="field__error">{errors.language}</span>}</label>
        {(screen?.tiers ?? []).filter((t) => t.seats > 0).map((t) => (
          <label key={t.code} className="field"><span className="field__label">{t.name} ticket (₹) · {t.seats} seats</span>
            <input className="field__input" inputMode="decimal" value={prices[t.code] ?? ''} onChange={(e) => setPrices((p) => ({ ...p, [t.code]: e.target.value }))} />
            {errors[priceKey(t.code)] && <span className="field__error">{errors[priceKey(t.code)]}</span>}</label>
        ))}
      </div>
      {errors.prices && <span className="field__error">{errors.prices}</span>}
      {title && <p className="small muted">{title.runtime ? `${title.runtime} min` : 'Runtime not set'}{ends ? ` · ends about ${ends.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}` : ''} · Click keeps 15 minutes free after each show for cleaning and checks this screen for clashes.</p>}
      <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
        <Button type="submit" loading={save.isPending} disabled={!f.eventId}>Schedule show</Button></div>
    </form>
  );
}

const SEAT_LABEL: Record<string, string> = { available: 'Available', sold: 'Sold', checked_in: 'Entered', held: 'Being booked', blocked: 'Blocked' };

export function SeatMap({ rows }: { rows: CinemaShowDetail['seatMap'] }) {
  return (
    <div className="seatmap" role="img" aria-label="Seat map">
      <div className="seatmap__screen">Screen this way</div>
      {rows.map((r) => (
        <div key={r.row} className="seatmap__row">
          <span className="seatmap__label">{r.row}</span>
          {r.seats.map((s) => (
            <span key={s.label} className={`seat seat--${s.state} ${s.accessible ? 'seat--acc' : ''} ${r.gaps.includes(s.n) ? 'seat--gap' : ''}`} title={`${s.label} · ${SEAT_LABEL[s.state]}`} />
          ))}
        </div>
      ))}
      <div className="seatmap__legend small muted">{Object.entries(SEAT_LABEL).map(([k, l]) => <span key={k}><span className={`seat seat--${k}`} /> {l}</span>)}</div>
    </div>
  );
}

function ShowPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useCinemaShow(id);
  const toast = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const update = useCinemaMutation((prices: { tier: string; price: string }[]) => api.cinema.updateShow(id, { prices }));
  const cancel = useCinemaMutation((reason: string) => api.cinema.cancelShow(id, reason));
  const [prices, setPrices] = useState<Record<string, string>>({});
  const [reason, setReason] = useState('');
  const [confirm, setConfirm] = useState(false);
  const d = q.data;
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  useEffect(() => { if (d) setPrices(Object.fromEntries(d.prices.map((p) => [p.tier, String(Number(p.price))]))); }, [d]);
  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="sp-t" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className="dialog__body">
        {q.isPending || !d ? <Skeleton height={320} radius={16} /> : (
          <>
            <div className="spread"><h2 id="sp-t">{d.title}</h2><span className={`tag tag--${SHOW_TONE[d.state]}`}>{d.stateLabel}</span></div>
            <p className="small muted">{dayLabel(d.startsAt)} · {clock(d.startsAt)}–{clock(d.endsAt)} · {d.screen} · {[d.format, d.language, d.certification].filter(Boolean).join(' · ')}</p>
            {d.state === 'cancelled' && <p className="small"><strong>Cancelled:</strong> {d.cancelReason}</p>}
            <dl className="ledger">
              <div><dt>Tickets sold</dt><dd>{d.sold} of {d.capacity} · {d.occupancy}%</dd></div>
              <div><dt>Entered</dt><dd>{d.checkedIn}</dd></div>
              <div><dt>Ticket revenue</dt><dd>{formatMoney(d.revenue)}</dd></div>
              <div><dt>Food & drinks</dt><dd>{formatMoney(d.food)}</dd></div>
            </dl>
            <SeatMap rows={d.seatMap} />
            {d.editable && (
              <section className="editor rate-form">
                <strong>Ticket prices</strong>
                <p className="small muted">{d.sold ? 'Customers have booked: new prices apply to unsold seats only.' : 'Prices customers pay per seat.'}</p>
                <div className="editor__grid">{d.prices.map((p) => (
                  <label key={p.tier} className="field"><span className="field__label">{p.name} (₹)</span>
                    <input className="field__input" inputMode="decimal" value={prices[p.tier] ?? ''} onChange={(e) => setPrices((x) => ({ ...x, [p.tier]: e.target.value }))} /></label>))}</div>
                <Button size="sm" variant="outline" loading={update.isPending} onClick={() => update.mutate(d.prices.map((p) => ({ tier: p.tier, price: prices[p.tier] ?? '' })),
                  { onSuccess: () => toast('Prices saved'), onError: (e) => toast(apiMessage(e), 'error') })}>Save prices</Button>
              </section>
            )}
            {d.bookingList.length > 0 && (
              <section className="editor"><strong>Bookings ({d.bookingList.length})</strong>
                <ul className="txn">{d.bookingList.slice(0, 30).map((b) => (
                  <li key={b.id}><span><strong>{b.reference}</strong><span className="small muted"> · {b.customer} · {b.seats.join(', ')}{b.checkedInAt ? ' · entered' : ''}</span></span>
                    <span className={`tag tag--${b.status === 'cancelled' ? 'muted' : 'success'}`}>{b.status === 'cancelled' ? 'Cancelled' : formatMoney(b.amount)}</span></li>))}</ul>
              </section>
            )}
            {d.state !== 'cancelled' && d.state !== 'completed' && (
              <section className="editor">
                {!confirm ? (
                  <div className="work__actions">
                    <Link className="btn btn--outline btn--sm" to={`/cinema/entry?show=${d.id}`}><Icon name="scan" size={16} /> Check tickets</Link>
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirm(true)}>Cancel show</button>
                  </div>
                ) : (
                  <>
                    <strong>Cancel this show?</strong>
                    <p className="small muted">{d.bookings ? `${d.bookings} booking${d.bookings === 1 ? '' : 's'} will be cancelled and refunded in full, and customers are told your reason.` : 'No one has booked yet.'} This can’t be undone.</p>
                    <label className="field"><span className="field__label">Reason customers will see</span>
                      <input className="field__input" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Projector fault" /></label>
                    <div className="work__actions">
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirm(false)}>Keep show</button>
                      <Button size="sm" variant="danger" disabled={reason.trim().length < 4} loading={cancel.isPending}
                        onClick={() => cancel.mutate(reason.trim(), { onSuccess: (r) => { toast(`Show cancelled${(r as CinemaShowDetail).refunded ? ` · ${(r as CinemaShowDetail).refunded} refunded` : ''}`); setConfirm(false); },
                          onError: (e) => toast(apiMessage(e), 'error') })}>Cancel show</Button>
                    </div>
                  </>
                )}
              </section>
            )}
          </>
        )}
        <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Close</button></div>
      </div>
    </dialog>
  );
}

/** Shows by day or week: seats sold, revenue and state; schedule new shows and manage each one. */
export function SchedulePage() {
  const [range, setRange] = useState<'today' | 'tomorrow' | 'week' | 'date'>('today');
  const [date, setDate] = useState(ymd(new Date()));
  const [screen, setScreen] = useState('');
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const query = useMemo(() => ({ date: range === 'today' ? ymd(new Date()) : range === 'tomorrow' ? addDays(1) : range === 'week' ? ymd(new Date()) : date,
    days: range === 'week' ? 7 : 1, screen: screen || undefined }), [range, date, screen]);
  const q = useCinemaSchedule(query);
  const d = q.data;
  const groups = useMemo(() => {
    const out: [string, CinemaShow[]][] = [];
    for (const s of d?.shows ?? []) {
      const k = dayLabel(s.startsAt);
      const g = out.find((x) => x[0] === k);
      if (g) g[1].push(s); else out.push([k, [s]]);
    }
    return out;
  }, [d]);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Shows</h1><p className="muted small">{d ? `${d.venue.name} · ${d.venue.isOpen ? 'Bookings open' : 'Bookings closed'}` : 'Your schedule'}</p></div>
          {!adding && <Button size="sm" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> Show</Button>}</div>
        {adding && <NewShow onDone={() => setAdding(false)} onCreated={(id) => { setAdding(false); setOpen(id); }} />}
        <div className="search-row">
          <div className="seg" role="tablist" aria-label="Days">{([['today', 'Today'], ['tomorrow', 'Tomorrow'], ['week', '7 days'], ['date', 'Pick date']] as const).map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={range === k} className={`seg__btn ${range === k ? 'is-active' : ''}`} onClick={() => setRange(k)}>{l}</button>))}</div>
          {range === 'date' && <input type="date" className="field__input search-row__date" aria-label="Date" value={date} onChange={(e) => setDate(e.target.value)} />}
          <select className="field__input search-row__date" aria-label="Screen" value={screen} onChange={(e) => setScreen(e.target.value)}>
            <option value="">All screens</option>{(d?.screens ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        </div>
        {d && <dl className="money-hero">
          <div><dt>Shows</dt><dd>{d.summary.shows}</dd></div>
          <div><dt>Tickets sold</dt><dd>{d.summary.sold}</dd></div>
          <div><dt>Occupancy</dt><dd>{d.summary.capacity ? `${Math.round((d.summary.sold * 100) / d.summary.capacity)}%` : '—'}</dd></div>
          <div><dt>Ticket revenue</dt><dd>{formatMoney(d.summary.revenue)}</dd></div>
        </dl>}
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d!.shows.length === 0 ? <Empty icon="film" title="No shows on these days." message="Schedule a show: pick a title, a screen, a time and ticket prices." /> : groups.map(([day, shows]) => (
          <section key={day} className="mod"><h2 className="mod__title"><Icon name="calendar" size={18} />{day}</h2>
            <ul className="mlist">{shows.map((s) => (
              <li key={s.id} className={`mitem ${s.state === 'cancelled' || s.state === 'completed' ? 'mitem--off' : ''}`}>
                <button type="button" className="mitem__main shop-row" onClick={() => setOpen(s.id)} aria-label={`Open ${s.title} at ${clock(s.startsAt)}`}>
                  <span className="show-time"><strong>{clock(s.startsAt)}</strong><span className="small muted">{s.screen}</span></span>
                  <span className="mitem__text">
                    <span className="mitem__name">{s.title}<span className={`tag tag--${SHOW_TONE[s.state]}`}>{s.stateLabel}</span></span>
                    <span className="small muted">{[s.format, s.language].filter(Boolean).join(' · ')} · {s.sold}/{s.capacity} sold · {s.available} left · {formatMoney(s.revenue)}</span>
                    <span className="occ" aria-hidden="true"><span style={{ width: `${s.occupancy}%` }} /></span>
                  </span>
                </button>
              </li>))}</ul>
          </section>
        ))}
        {open && <ShowPanel id={open} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}
