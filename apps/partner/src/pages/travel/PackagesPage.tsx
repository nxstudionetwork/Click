import { useEffect, useRef, useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { TripListingDetail, TripListingInput, TripListings } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useTravelMutation, useTripListing, useTripListings } from '../../features/travel/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';
import { cap, fmtDate, fmtTime, useTravelWords, ymd } from './TripsPage';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const lines = (s: string) => s.split('\n').map((x) => x.trim()).filter(Boolean);

type Draft = {
  kind: string; name: string; description: string; bookingModel: 'ticket' | 'slot'; days: number[]; slotTimes: string[]; capacity: string; maxPerBooking: string;
  durationValue: string; durationUnit: 'minutes' | 'hours' | 'days'; minAge: string; includes: string; excludes: string; pickupPoints: string; requirements: string;
  bookAheadDays: string; taxPercent: string; itinerary: { title: string; detail: string }[]; prices: { visitor: string; amount: string; note: string }[];
};

function toDraft(d: TripListingDetail | null, kinds: TripListings['kinds']): Draft {
  const mins = d?.durationMinutes ?? null;
  const unit = mins && mins % 1440 === 0 ? 'days' : mins && mins % 60 === 0 ? 'hours' : 'minutes';
  return {
    kind: d?.kind ?? kinds[0]?.value ?? 'tour', name: d?.name ?? '', description: d?.description ?? '', bookingModel: d?.bookingModel ?? 'slot',
    days: d?.days ?? [5, 6], slotTimes: d?.slotTimes ?? ['07:00'], capacity: String(d?.capacity ?? 20), maxPerBooking: String(d?.maxPerBooking ?? 8),
    durationValue: mins ? String(unit === 'days' ? mins / 1440 : unit === 'hours' ? mins / 60 : mins) : '', durationUnit: unit,
    minAge: d?.minAge != null ? String(d.minAge) : '', includes: (d?.includes ?? []).join('\n'), excludes: (d?.excludes ?? []).join('\n'),
    pickupPoints: (d?.pickupPointList ?? []).join('\n'), requirements: d?.requirements ?? '', bookAheadDays: String(d?.bookAheadDays ?? 60),
    taxPercent: d ? String(Number(d.taxPercent)) : '0', itinerary: d?.itinerary ?? [],
    prices: d?.prices.map((p) => ({ visitor: p.visitor, amount: String(Number(p.amount)), note: p.note })) ?? [{ visitor: 'adult', amount: '', note: '' }],
  };
}

function Editor({ id, meta, onClose }: { id: string | null; meta: TripListings; onClose: () => void }) {
  const w = useTravelWords();
  const q = useTripListing(id);
  const toast = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const save = useTravelMutation((body: TripListingInput) => (id ? api.travel.updateListing(id, body) : api.travel.createListing(body)));
  const [f, setF] = useState<Draft | null>(id ? null : toDraft(null, meta.kinds));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [newSlot, setNewSlot] = useState('09:00');
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  useEffect(() => { if (id && q.data && !f) setF(toDraft(q.data, meta.kinds)); }, [id, q.data, f, meta.kinds]);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setF((x) => (x ? { ...x, [k]: v } : x));
  const err = (k: string) => errors[k] && <span className="field__error">{errors[k]}</span>;
  const submit = () => {
    if (!f) return;
    setErrors({});
    const mult = f.durationUnit === 'days' ? 1440 : f.durationUnit === 'hours' ? 60 : 1;
    save.mutate({
      kind: f.kind, name: f.name, description: f.description, bookingModel: f.bookingModel, days: f.days, slotTimes: f.slotTimes,
      capacity: f.capacity, maxPerBooking: f.maxPerBooking, durationMinutes: f.durationValue ? Math.round(Number(f.durationValue) * mult) : null,
      minAge: f.minAge || null, includes: lines(f.includes), excludes: lines(f.excludes), pickupPoints: lines(f.pickupPoints), requirements: f.requirements,
      bookAheadDays: f.bookAheadDays, taxPercent: f.taxPercent || '0', itinerary: f.itinerary.filter((s) => s.title.trim() || s.detail.trim()),
      prices: f.prices.filter((p) => p.amount !== '').map((p) => ({ visitor: p.visitor, amount: p.amount, note: p.note })),
    }, { onSuccess: () => { toast(id ? 'Saved. Customers see the changes now.' : `${cap(w.listing)} live on Click`); onClose(); },
      onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); } });
  };
  const detail = q.data;
  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="pk-t" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className="dialog__body">
        <h2 id="pk-t">{id ? `Edit ${detail?.name ?? w.listing}` : `New ${w.listing}`}</h2>
        {!f ? <Skeleton height={300} radius={16} /> : (
          <>
            <div className="editor__grid">
              <label className="field"><span className="field__label">Name customers see</span><input className="field__input" value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="Hampi heritage weekend" />{err('name')}</label>
              <label className="field"><span className="field__label">Type</span><select className="field__input" value={f.kind} onChange={(e) => set('kind', e.target.value)}>
                {meta.kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</select>{err('kind')}</label>
            </div>
            <label className="field"><span className="field__label">Short description</span><textarea className="field__input" rows={2} maxLength={400} value={f.description} onChange={(e) => set('description', e.target.value)} /></label>

            <section className="editor rate-form">
              <strong>When it runs</strong>
              <div className="chips" role="group" aria-label="Days it runs">{DAYS.map((d, i) => (
                <label key={d} className="chip-check"><input type="checkbox" checked={f.days.includes(i)} onChange={(e) => set('days', e.target.checked ? [...f.days, i].sort() : f.days.filter((x) => x !== i))} /> {d}</label>))}</div>
              {err('days')}
              <div className="seg" role="radiogroup" aria-label="Start times">{([['slot', 'Fixed start times'], ['ticket', 'Any time that day']] as const).map(([k, l]) => (
                <button key={k} type="button" role="radio" aria-checked={f.bookingModel === k} className={`seg__btn ${f.bookingModel === k ? 'is-active' : ''}`} onClick={() => set('bookingModel', k)}>{l}</button>))}</div>
              {f.bookingModel === 'slot' && (
                <div className="chips">
                  {f.slotTimes.map((s) => <span key={s} className="chip-check">{fmtTime(s)} <button type="button" className="icon-btn icon-btn--sm" aria-label={`Remove ${s}`} onClick={() => set('slotTimes', f.slotTimes.filter((x) => x !== s))}><Icon name="close" size={12} /></button></span>)}
                  <input type="time" className="field__input search-row__date" aria-label="New start time" value={newSlot} onChange={(e) => setNewSlot(e.target.value)} />
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => newSlot && !f.slotTimes.includes(newSlot) && set('slotTimes', [...f.slotTimes, newSlot].sort())}><Icon name="plus" size={14} /> Time</button>
                </div>
              )}
              {err('slotTimes')}
              <div className="editor__grid">
                <label className="field"><span className="field__label">{f.bookingModel === 'slot' ? `Places per start time` : 'Places per day'}</span><input className="field__input" inputMode="numeric" value={f.capacity} onChange={(e) => set('capacity', e.target.value)} />{err('capacity')}</label>
                <label className="field"><span className="field__label">Max per booking</span><input className="field__input" inputMode="numeric" value={f.maxPerBooking} onChange={(e) => set('maxPerBooking', e.target.value)} />{err('maxPerBooking')}</label>
                <label className="field"><span className="field__label">Duration</span>
                  <span className="search-row"><input className="field__input" inputMode="decimal" value={f.durationValue} onChange={(e) => set('durationValue', e.target.value)} />
                    <select className="field__input" aria-label="Duration unit" value={f.durationUnit} onChange={(e) => set('durationUnit', e.target.value as Draft['durationUnit'])}>
                      <option value="minutes">minutes</option><option value="hours">hours</option><option value="days">days</option></select></span>{err('durationMinutes')}</label>
                <label className="field"><span className="field__label">Bookable how many days ahead</span><input className="field__input" inputMode="numeric" value={f.bookAheadDays} onChange={(e) => set('bookAheadDays', e.target.value)} />{err('bookAheadDays')}</label>
              </div>
            </section>

            <section className="editor">
              <strong>Prices</strong>
              {f.prices.map((p, i) => (
                <div key={i} className="search-row">
                  <select className="field__input search-row__date" aria-label="Traveller type" value={p.visitor} onChange={(e) => set('prices', f.prices.map((x, j) => (j === i ? { ...x, visitor: e.target.value } : x)))}>
                    {meta.visitors.map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}</select>
                  <input className="field__input" inputMode="decimal" aria-label="Price in rupees" placeholder="₹" value={p.amount} onChange={(e) => set('prices', f.prices.map((x, j) => (j === i ? { ...x, amount: e.target.value } : x)))} />
                  <input className="field__input" aria-label="Note" placeholder="e.g. 5–12 years" value={p.note} onChange={(e) => set('prices', f.prices.map((x, j) => (j === i ? { ...x, note: e.target.value } : x)))} />
                  {f.prices.length > 1 && <button type="button" className="icon-btn icon-btn--sm" aria-label="Remove price" onClick={() => set('prices', f.prices.filter((_, j) => j !== i))}><Icon name="close" size={14} /></button>}
                </div>))}
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => set('prices', [...f.prices, { visitor: meta.visitors.find((v) => !f.prices.some((p) => p.visitor === v.value))?.value ?? 'child', amount: '', note: '' }])}><Icon name="plus" size={14} /> Price</button>
              {(errors.prices || Object.keys(errors).find((k) => k.startsWith('price'))) && <span className="field__error">{errors.prices || errors[Object.keys(errors).find((k) => k.startsWith('price'))!]}</span>}
              <label className="field"><span className="field__label">GST % (if you charge it)</span><input className="field__input" inputMode="decimal" value={f.taxPercent} onChange={(e) => set('taxPercent', e.target.value)} />{err('taxPercent')}</label>
            </section>

            <section className="editor">
              <strong>Itinerary</strong>
              {f.itinerary.map((s, i) => (
                <div key={i} className="itin-step">
                  <span className="itin-step__n">{i + 1}</span>
                  <div className="itin-step__body">
                    <input className="field__input" aria-label={`Step ${i + 1} title`} placeholder={`Day ${i + 1} · Arrival and check-in`} value={s.title} onChange={(e) => set('itinerary', f.itinerary.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
                    <textarea className="field__input" rows={2} aria-label={`Step ${i + 1} details`} placeholder="What happens, meals, stay…" value={s.detail} onChange={(e) => set('itinerary', f.itinerary.map((x, j) => (j === i ? { ...x, detail: e.target.value } : x)))} />
                  </div>
                  <div className="itin-step__tools">
                    <button type="button" className="icon-btn icon-btn--sm" aria-label="Move up" disabled={i === 0} onClick={() => set('itinerary', f.itinerary.map((x, j) => (j === i - 1 ? f.itinerary[i]! : j === i ? f.itinerary[i - 1]! : x)))}><Icon name="chevron" size={14} className="rot-180" /></button>
                    <button type="button" className="icon-btn icon-btn--sm" aria-label={`Remove step ${i + 1}`} onClick={() => set('itinerary', f.itinerary.filter((_, j) => j !== i))}><Icon name="close" size={14} /></button>
                  </div>
                </div>))}
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => set('itinerary', [...f.itinerary, { title: '', detail: '' }])}><Icon name="plus" size={14} /> Step</button>
              {err('itinerary')}
            </section>

            <div className="editor__grid">
              <label className="field"><span className="field__label">Included (one per line)</span><textarea className="field__input" rows={4} value={f.includes} onChange={(e) => set('includes', e.target.value)} placeholder={'Guide\nBreakfast\nAC transport'} />{err('includes')}</label>
              <label className="field"><span className="field__label">Not included (one per line)</span><textarea className="field__input" rows={4} value={f.excludes} onChange={(e) => set('excludes', e.target.value)} placeholder={'Lunch\nEntry tickets'} />{err('excludes')}</label>
              <label className="field"><span className="field__label">Pickup points (one per line)</span><textarea className="field__input" rows={3} value={f.pickupPoints} onChange={(e) => set('pickupPoints', e.target.value)} placeholder={'Majestic bus stand\nHebbal flyover'} />{err('pickupPoints')}</label>
              <div>
                <label className="field"><span className="field__label">Minimum age (optional)</span><input className="field__input" inputMode="numeric" value={f.minAge} onChange={(e) => set('minAge', e.target.value)} />{err('minAge')}</label>
                <label className="field"><span className="field__label">What to bring / requirements</span><input className="field__input" maxLength={200} value={f.requirements} onChange={(e) => set('requirements', e.target.value)} placeholder="Photo ID, comfortable shoes" /></label>
              </div>
            </div>

            {detail && (
              <section className="editor">
                <strong>Next 14 days</strong>
                <div className="sched">{detail.schedule.map((d) => (
                  <div key={d.date} className={`sched__day sched__day--${d.state}`}>
                    <span className="small"><strong>{fmtDate(d.date, { weekday: 'short', day: 'numeric' })}</strong></span>
                    {d.state !== 'open' ? <span className="small muted">{d.state === 'closed' ? 'Closed' : d.state === 'not_running' ? '—' : ''}</span>
                      : d.slots.map((s) => <span key={s.time ?? 'day'} className="small">{s.time ? `${s.time} ` : ''}{s.booked}/{f.capacity}</span>)}
                  </div>))}</div>
              </section>
            )}
            {errors.dates && <span className="field__error">{errors.dates}</span>}
          </>
        )}
        <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
          <Button loading={save.isPending} disabled={!f} onClick={submit}>{id ? 'Save' : 'Publish'}</Button></div>
      </div>
    </dialog>
  );
}

/** Packages (or tickets and slots): what customers can book, plus closures and the cancellation policy. */
export function PackagesPage() {
  const w = useTravelWords();
  const q = useTripListings();
  const toast = useToast();
  const toggle = useTravelMutation(({ id, on }: { id: string; on: boolean }) => api.travel.updateListing(id, { isActive: on }));
  const close = useTravelMutation((body: { date: string; reason: string; cancelBookings?: boolean }) => api.travel.addClosure(body));
  const reopen = useTravelMutation((id: string) => api.travel.removeClosure(id));
  const policy = useTravelMutation((body: { refundable: boolean; freeCancelHours: number; cancelFeePercent: number }) => api.travel.setPolicy(body));
  const [edit, setEdit] = useState<string | 'new' | null>(null);
  const [closure, setClosure] = useState({ date: ymd(new Date()), reason: '' });
  const [pending, setPending] = useState<number | null>(null);
  const [pol, setPol] = useState<{ refundable: boolean; freeCancelHours: string; cancelFeePercent: string } | null>(null);
  const d = q.data;
  useEffect(() => { if (d && !pol) setPol({ refundable: d.place.policy.refundable, freeCancelHours: String(d.place.policy.freeCancelHours), cancelFeePercent: String(d.place.policy.cancelFeePercent) }); }, [d, pol]);
  const addClosure = (cancelBookings = false) => close.mutate({ ...closure, cancelBookings }, {
    onSuccess: (r) => { toast(r.cancelled ? `Closed · ${r.cancelled} booking${r.cancelled === 1 ? '' : 's'} refunded` : 'Closed that day'); setPending(null); setClosure((c) => ({ ...c, reason: '' })); },
    onError: (e) => { const det = (e as { details?: { bookings?: number } }).details; if (det?.bookings) setPending(det.bookings); else toast(apiMessage(e), 'error'); },
  });
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>{w.listings}</h1><p className="muted small">{d ? `${d.place.name} · ${d.place.city}${d.place.bookable ? '' : ' · not bookable on Click yet'}` : 'What customers can book'}</p></div>
          <Button size="sm" onClick={() => setEdit('new')}><Icon name="plus" size={16} /> {cap(w.listing)}</Button></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d && (
          <>
            {d.offerings.length === 0 ? <Empty icon="compass" title={`No ${w.listings.toLowerCase()} yet.`} message="Add what customers can book, with days, times and prices." /> : (
              <section className="mod"><ul className="mlist">{d.offerings.map((o) => (
                <li key={o.id} className={`mitem ${o.isActive ? '' : 'mitem--off'}`}>
                  <button type="button" className="mitem__main shop-row" onClick={() => setEdit(o.id)} aria-label={`Edit ${o.name}`}>
                    <span className="mitem__text">
                      <span className="mitem__name">{o.name}<span className="tag tag--info">{o.kindLabel}</span></span>
                      <span className="small muted">{o.fromPrice ? `from ${formatMoney(o.fromPrice)}` : 'No price'} · {o.dayLabels.length === 7 ? 'Daily' : o.dayLabels.join(', ')}
                        {o.bookingModel === 'slot' ? ` · ${o.slotTimes.map(fmtTime).join(', ')}` : ' · any time'} · {o.capacity} places{o.itineraryDays ? ` · ${o.itineraryDays}-step itinerary` : ''}
                        {o.pickupPoints ? ` · ${o.pickupPoints} pickups` : ''} · {o.upcomingBooked} booked ahead</span>
                    </span>
                  </button>
                  <label className="switch"><input type="checkbox" role="switch" aria-label={`${o.name} on sale`} checked={o.isActive}
                    onChange={() => toggle.mutate({ id: o.id, on: !o.isActive }, { onError: (e) => toast(apiMessage(e), 'error') })} /><span className="switch__track" aria-hidden="true" /></label>
                </li>))}</ul></section>
            )}

            <section className="mod editor">
              <h2 className="mod__title"><Icon name="calendar" size={18} />Closed days</h2>
              {d.closures.length === 0 ? <p className="small muted">No closures planned.</p> : (
                <ul className="txn">{d.closures.map((c) => <li key={c.id}><span><strong>{fmtDate(c.date, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}</strong>{c.reason && <span className="small muted"> · {c.reason}</span>}</span>
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => reopen.mutate(c.id)}>Reopen</button></li>)}</ul>
              )}
              <div className="search-row">
                <input type="date" className="field__input search-row__date" aria-label="Date to close" min={ymd(new Date())} value={closure.date} onChange={(e) => { setClosure((c) => ({ ...c, date: e.target.value })); setPending(null); }} />
                <input className="field__input" aria-label="Reason" placeholder="Reason customers see, e.g. Festival" value={closure.reason} onChange={(e) => setClosure((c) => ({ ...c, reason: e.target.value }))} />
                {pending === null && <Button size="sm" variant="outline" loading={close.isPending} onClick={() => addClosure()}>Close day</Button>}
              </div>
              {pending !== null && (
                <div className="dash__error small" role="alert">
                  <p>{pending} booking{pending === 1 ? '' : 's'} on {fmtDate(closure.date)}. Closing cancels {pending === 1 ? 'it' : 'them'} and refunds customers in full, with your reason.</p>
                  <div className="work__actions"><button type="button" className="btn btn--ghost btn--sm" onClick={() => setPending(null)}>Keep open</button>
                    <Button size="sm" variant="danger" disabled={closure.reason.trim().length < 4} loading={close.isPending} onClick={() => addClosure(true)}>Close & refund</Button></div>
                </div>
              )}
            </section>

            {pol && <section className="mod editor">
              <h2 className="mod__title"><Icon name="shield" size={18} />Cancellation policy</h2>
              <p className="small muted">Customers see this before booking. Changes apply to new bookings only. When you cancel, customers always get a full refund.</p>
              <label className="chip-check"><input type="checkbox" checked={pol.refundable} onChange={(e) => setPol({ ...pol, refundable: e.target.checked })} /> Refundable</label>
              {pol.refundable && <div className="editor__grid">
                <label className="field"><span className="field__label">Free cancellation until (hours before)</span><input className="field__input" inputMode="numeric" value={pol.freeCancelHours} onChange={(e) => setPol({ ...pol, freeCancelHours: e.target.value })} /></label>
                <label className="field"><span className="field__label">Fee after that (% kept)</span><input className="field__input" inputMode="numeric" value={pol.cancelFeePercent} onChange={(e) => setPol({ ...pol, cancelFeePercent: e.target.value })} /></label>
              </div>}
              <div className="dialog__actions"><Button size="sm" loading={policy.isPending} onClick={() => policy.mutate({ refundable: pol.refundable, freeCancelHours: Number(pol.freeCancelHours) || 0, cancelFeePercent: Number(pol.cancelFeePercent) || 0 },
                { onSuccess: (r) => toast(r.note), onError: (e) => toast(apiMessage(e), 'error') })}>Save policy</Button></div>
            </section>}
          </>
        )}
        {edit && d && <Editor id={edit === 'new' ? null : edit} meta={d} onClose={() => setEdit(null)} />}
      </div>
    </AppShell>
  );
}
