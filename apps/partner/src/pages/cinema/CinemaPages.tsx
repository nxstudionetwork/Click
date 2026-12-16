import { useEffect, useRef, useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { CinemaLayout, CinemaScreen } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useCinemaFood, useCinemaInsights, useCinemaMutation, useCinemaOffers, useCinemaScreens, useCinemaTitles } from '../../features/cinema/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';
import { SeatMap, ymd } from './SchedulePage';

const nums = (s: string) => s.split(/[\s,]+/).map((x) => Number(x)).filter((n) => Number.isInteger(n) && n > 0);
const list = (a?: number[]) => (a ?? []).join(', ');
const preview = (layout: CinemaLayout) => layout.rows.map((r) => ({
  row: r.row, tier: r.tier, gaps: r.gaps ?? [],
  seats: Array.from({ length: r.seats }, (_, i) => ({ n: i + 1, label: `${r.row}${i + 1}`, state: (r.unavailable ?? []).includes(i + 1) ? 'blocked' as const : 'available' as const,
    accessible: (r.accessible ?? []).includes(i + 1) })),
}));
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 10);
const codeOf = (t: { code: string; name: string }) => t.code || slug(t.name);
const BLANK: CinemaLayout = { tiers: [{ code: 'classic', name: 'Classic' }], rows: [{ row: 'A', tier: 'classic', seats: 12 }] };

type RowDraft = { row: string; tier: string; seats: string; gaps: string; unavailable: string; accessible: string };

function ScreenEditor({ screen, formats, onClose }: { screen: CinemaScreen | null; formats: string[]; onClose: () => void }) {
  const toast = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const save = useCinemaMutation((body: { name: string; formats: string[]; sound: string; layout: CinemaLayout }) =>
    (screen ? api.cinema.updateScreen(screen.id, body) : api.cinema.createScreen(body)));
  const base = screen?.layout ?? BLANK;
  const [name, setName] = useState(screen?.name ?? '');
  const [fmts, setFmts] = useState<string[]>(screen?.formats ?? ['2D']);
  const [sound, setSound] = useState(screen?.sound ?? '');
  const [tiers, setTiers] = useState(base.tiers);
  const [rows, setRows] = useState<RowDraft[]>(base.rows.map((r) => ({ row: r.row, tier: r.tier, seats: String(r.seats), gaps: list(r.gaps), unavailable: list(r.unavailable), accessible: list(r.accessible) })));
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const layout: CinemaLayout = { tiers: tiers.map((t) => ({ code: codeOf(t), name: t.name })), rows: rows.map((r) => ({ row: r.row.trim().toUpperCase(), tier: r.tier, seats: Number(r.seats) || 0, gaps: nums(r.gaps), unavailable: nums(r.unavailable), accessible: nums(r.accessible) })) };
  const setRow = (i: number, k: keyof RowDraft, v: string) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const nextRow = () => { const last = rows[rows.length - 1]; const ch = last ? String.fromCharCode(Math.min(90, last.row.charCodeAt(0) + 1)) : 'A';
    setRows((rs) => [...rs, { row: ch, tier: last?.tier ?? (tiers[0] ? codeOf(tiers[0]) : ''), seats: last?.seats ?? '12', gaps: last?.gaps ?? '', unavailable: '', accessible: '' }]); };
  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="se-t" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className="dialog__body">
        <h2 id="se-t">{screen ? `Edit ${screen.name}` : 'Add a screen'}</h2>
        <div className="editor__grid">
          <label className="field"><span className="field__label">Screen name</span><input className="field__input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Audi 4" />
            {errors.name && <span className="field__error">{errors.name}</span>}</label>
          <label className="field"><span className="field__label">Sound</span><input className="field__input" value={sound} onChange={(e) => setSound(e.target.value)} placeholder="Dolby Atmos" /></label>
        </div>
        <div className="chips" role="group" aria-label="Formats">{formats.map((f) => (
          <label key={f} className="chip-check"><input type="checkbox" checked={fmts.includes(f)} onChange={(e) => setFmts((x) => (e.target.checked ? [...x, f] : x.filter((y) => y !== f)))} /> {f}</label>))}</div>
        {errors.formats && <span className="field__error">{errors.formats}</span>}
        <section className="editor rate-form">
          <strong>Seat categories</strong>
          {tiers.map((t, i) => (
            <div key={i} className="search-row">
              <input className="field__input" aria-label="Category name" value={t.name} onChange={(e) => setTiers((ts) => ts.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
              {tiers.length > 1 && <button type="button" className="icon-btn icon-btn--sm" aria-label={`Remove ${t.name}`} onClick={() => setTiers((ts) => ts.filter((_, j) => j !== i))}><Icon name="close" size={14} /></button>}
            </div>))}
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setTiers((ts) => [...ts, { code: '', name: '' }])}><Icon name="plus" size={14} /> Category</button>
          {errors.tiers && <span className="field__error">{errors.tiers}</span>}
        </section>
        <section className="editor">
          <strong>Rows (front to back)</strong>
          <p className="small muted">Seat numbers are 1 to N from the left. Blocked = broken or under maintenance (not sold). Gap after seat = an aisle.</p>
          <div className="layout-table" role="table">
            <div className="layout-table__head small muted" role="row"><span>Row</span><span>Category</span><span>Seats</span><span>Blocked</span><span>Accessible</span><span>Gap after</span><span /></div>
            {rows.map((r, i) => (
              <div key={i} className="layout-table__row" role="row">
                <input className="field__input" aria-label="Row" maxLength={2} value={r.row} onChange={(e) => setRow(i, 'row', e.target.value)} />
                <select className="field__input" aria-label={`Row ${r.row} category`} value={r.tier} onChange={(e) => setRow(i, 'tier', e.target.value)}>
                  {tiers.filter((t) => codeOf(t)).map((t) => <option key={codeOf(t)} value={codeOf(t)}>{t.name}</option>)}</select>
                <input className="field__input" aria-label={`Row ${r.row} seats`} inputMode="numeric" value={r.seats} onChange={(e) => setRow(i, 'seats', e.target.value)} />
                <input className="field__input" aria-label={`Row ${r.row} blocked seats`} placeholder="e.g. 7" value={r.unavailable} onChange={(e) => setRow(i, 'unavailable', e.target.value)} />
                <input className="field__input" aria-label={`Row ${r.row} accessible seats`} value={r.accessible} onChange={(e) => setRow(i, 'accessible', e.target.value)} />
                <input className="field__input" aria-label={`Row ${r.row} aisles`} value={r.gaps} onChange={(e) => setRow(i, 'gaps', e.target.value)} />
                <button type="button" className="icon-btn icon-btn--sm" aria-label={`Remove row ${r.row}`} disabled={rows.length === 1} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}><Icon name="close" size={14} /></button>
              </div>))}
          </div>
          <button type="button" className="btn btn--ghost btn--sm" onClick={nextRow}><Icon name="plus" size={14} /> Row</button>
          {(errors.rows || errors.layout || errors.seats) && <span className="field__error">{errors.rows || errors.layout || errors.seats}</span>}
        </section>
        <SeatMap rows={preview(layout)} />
        <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
          <Button loading={save.isPending} onClick={() => { setErrors({}); save.mutate({ name, formats: fmts, sound, layout }, {
            onSuccess: () => { toast(screen ? 'Screen saved. New shows use this layout.' : 'Screen added'); onClose(); },
            onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); } }); }}>Save screen</Button></div>
      </div>
    </dialog>
  );
}

/** Screens with their real seat layouts: categories, blocked and accessible seats, aisles. */
export function ScreensPage() {
  const q = useCinemaScreens();
  const [edit, setEdit] = useState<CinemaScreen | 'new' | null>(null);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Screens & seats</h1><p className="muted small">Customers pick seats from these layouts. Blocking a seat stops it being sold in every show.</p></div>
          <Button size="sm" onClick={() => setEdit('new')}><Icon name="plus" size={16} /> Screen</Button></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : q.data!.screens.length === 0
          ? <Empty icon="film" title="No screens yet." message="Add each screen with its seat layout." /> : q.data!.screens.map((s) => (
          <section key={s.id} className="mod">
            <div className="spread"><h2 className="mod__title"><Icon name="film" size={18} />{s.name}</h2>
              <Button size="sm" variant="outline" onClick={() => setEdit(s)}>Edit</Button></div>
            <p className="small muted">{s.formats.join(', ')}{s.sound ? ` · ${s.sound}` : ''} · {s.capacity} seats{s.blocked ? ` · ${s.blocked} blocked` : ''}{s.accessible ? ` · ${s.accessible} accessible` : ''} · {s.upcomingShows} upcoming shows</p>
            <p className="small">{s.tiers.map((t) => `${t.name} ${t.seats}`).join(' · ')}</p>
            <SeatMap rows={preview(s.layout)} />
          </section>
        ))}
        {edit && <ScreenEditor screen={edit === 'new' ? null : edit} formats={q.data?.formats ?? ['2D']} onClose={() => setEdit(null)} />}
      </div>
    </AppShell>
  );
}

/** Food & drinks customers can add to their tickets. */
export function CinemaFoodPage() {
  const q = useCinemaFood();
  const toast = useToast();
  const toggle = useCinemaMutation(({ id, on }: { id: string; on: boolean }) => api.cinema.updateFood(id, { isAvailable: on }));
  const add = useCinemaMutation((body: Record<string, unknown>) => api.cinema.createFood(body));
  const [f, setF] = useState({ name: '', category: 'combo', price: '', description: '', isVeg: true });
  const [errors, setErrors] = useState<Record<string, string>>({});
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Food & drinks</h1><p className="muted small">Customers add these while booking tickets. Switch items off when they run out.</p></div>
        <form className="mod editor" noValidate onSubmit={(e) => { e.preventDefault(); setErrors({}); add.mutate(f, {
          onSuccess: () => { toast('Item added'); setF({ name: '', category: f.category, price: '', description: '', isVeg: true }); },
          onError: (er) => { setErrors(fieldErrors(er)); toast(apiMessage(er), 'error'); } }); }}>
          <div className="editor__grid">
            <label className="field"><span className="field__label">Item</span><input className="field__input" value={f.name} onChange={(e) => setF((x) => ({ ...x, name: e.target.value }))} placeholder="Large salted popcorn" />
              {errors.name && <span className="field__error">{errors.name}</span>}</label>
            <label className="field"><span className="field__label">Category</span><select className="field__input" value={f.category} onChange={(e) => setF((x) => ({ ...x, category: e.target.value }))}>
              {(q.data?.categories ?? []).map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</select></label>
            <label className="field"><span className="field__label">Price (₹)</span><input className="field__input" inputMode="decimal" value={f.price} onChange={(e) => setF((x) => ({ ...x, price: e.target.value }))} />
              {errors.price && <span className="field__error">{errors.price}</span>}</label>
            <label className="field"><span className="field__label">Description (optional)</span><input className="field__input" value={f.description} onChange={(e) => setF((x) => ({ ...x, description: e.target.value }))} /></label>
          </div>
          <div className="work__actions"><label className="chip-check"><input type="checkbox" checked={f.isVeg} onChange={(e) => setF((x) => ({ ...x, isVeg: e.target.checked }))} /> Vegetarian</label>
            <Button type="submit" size="sm" loading={add.isPending} disabled={!f.name || !f.price}>Add item</Button></div>
        </form>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : q.data!.items.length === 0
          ? <Empty icon="food" title="No food & drinks yet." message="Add combos, popcorn, snacks and drinks." /> : (
          <section className="mod"><ul className="mlist">{q.data!.items.map((i) => (
            <li key={i.id} className={`mitem ${i.isAvailable ? '' : 'mitem--off'}`}>
              <div className="mitem__main"><div className="mitem__text">
                <p className="mitem__name"><span className={`veg-dot ${i.isVeg ? 'veg-dot--veg' : 'veg-dot--non'}`} aria-label={i.isVeg ? 'Veg' : 'Non-veg'} />{i.name}</p>
                <p className="small muted">{i.categoryLabel} · {formatMoney(i.price, true)} · {i.sold30d} sold in 30 days{i.description ? ` · ${i.description}` : ''}</p>
              </div></div>
              <label className="switch"><input type="checkbox" role="switch" aria-label={`${i.name} available`} checked={i.isAvailable}
                onChange={() => toggle.mutate({ id: i.id, on: !i.isAvailable }, { onError: (e) => toast(apiMessage(e), 'error') })} /><span className="switch__track" aria-hidden="true" /></label>
            </li>))}</ul></section>
        )}
      </div>
    </AppShell>
  );
}

/** Ticket offers for your shows: percent or flat off, optional title, cap and minimum seats. */
export function CinemaOffersPage() {
  const q = useCinemaOffers();
  const titles = useCinemaTitles();
  const toast = useToast();
  const add = useCinemaMutation((body: Record<string, unknown>) => api.cinema.createOffer(body));
  const pause = useCinemaMutation(({ id, on }: { id: string; on: boolean }) => api.cinema.updateOffer(id, { isActive: on }));
  const end7 = (() => { const d = new Date(); d.setDate(d.getDate() + 7); return ymd(d); })();
  const [f, setF] = useState({ title: '', discountType: 'percent', value: '15', maxDiscount: '', minSeats: '1', eventId: '', ends: end7, description: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Offers</h1><p className="muted small">{q.data?.note ?? 'Discounts customers see when they pick seats for your shows.'}</p></div>
        <form className="mod editor" noValidate onSubmit={(e) => { e.preventDefault(); setErrors({}); add.mutate({ ...f, endsAt: `${f.ends}T23:59`, eventId: f.eventId || undefined, maxDiscount: f.maxDiscount || undefined }, {
          onSuccess: () => { toast('Offer live'); setF((x) => ({ ...x, title: '', description: '' })); }, onError: (er) => { setErrors(fieldErrors(er)); toast(apiMessage(er), 'error'); } }); }}>
          <h2 className="mod__title">New offer</h2>
          <div className="editor__grid">
            <label className="field"><span className="field__label">Name customers see</span><input className="field__input" value={f.title} onChange={set('title')} placeholder="Weekday matinee 20% off" />
              {errors.title && <span className="field__error">{errors.title}</span>}</label>
            <label className="field"><span className="field__label">Type</span><select className="field__input" value={f.discountType} onChange={set('discountType')}>
              <option value="percent">Percent off (5–50%)</option><option value="flat">Flat off (₹10–500)</option></select></label>
            <label className="field"><span className="field__label">{f.discountType === 'percent' ? 'Percent off' : 'Amount off (₹)'}</span><input className="field__input" inputMode="decimal" value={f.value} onChange={set('value')} />
              {errors.value && <span className="field__error">{errors.value}</span>}</label>
            {f.discountType === 'percent' && <label className="field"><span className="field__label">Max discount (₹, optional)</span><input className="field__input" inputMode="decimal" value={f.maxDiscount} onChange={set('maxDiscount')} /></label>}
            <label className="field"><span className="field__label">Minimum seats</span><input className="field__input" inputMode="numeric" value={f.minSeats} onChange={set('minSeats')} />
              {errors.minSeats && <span className="field__error">{errors.minSeats}</span>}</label>
            <label className="field"><span className="field__label">Only for title (optional)</span><select className="field__input" value={f.eventId} onChange={set('eventId')}>
              <option value="">All my shows</option>{(titles.data?.titles ?? []).map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select></label>
            <label className="field"><span className="field__label">Ends on</span><input type="date" className="field__input" min={ymd(new Date())} value={f.ends} onChange={set('ends')} />
              {errors.endsAt && <span className="field__error">{errors.endsAt}</span>}</label>
          </div>
          <div className="dialog__actions"><Button type="submit" size="sm" loading={add.isPending} disabled={!f.title}>Start offer</Button></div>
        </form>
        {q.isPending ? <Skeleton height={160} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : q.data!.offers.length === 0
          ? <Empty icon="tag" title="No offers yet." message="Offers help fill quieter shows." /> : (
          <section className="mod"><ul className="mlist">{q.data!.offers.map((o) => (
            <li key={o.id} className={`mitem ${o.state === 'live' ? '' : 'mitem--off'}`}>
              <div className="mitem__main"><div className="mitem__text">
                <p className="mitem__name">{o.title}<span className={`tag tag--${o.state === 'live' ? 'success' : 'muted'}`}>{o.state.charAt(0).toUpperCase() + o.state.slice(1)}</span></p>
                <p className="small muted">{o.discountType === 'percent' ? `${Number(o.value)}% off${o.maxDiscount ? ` up to ${formatMoney(o.maxDiscount)}` : ''}` : `${formatMoney(o.value)} off`}
                  {o.minSeats > 1 ? ` · min ${o.minSeats} seats` : ''}{o.event ? ` · ${o.event}` : ''}{o.endsAt ? ` · until ${new Date(o.endsAt).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}` : ''} · used {o.uses}× · {formatMoney(o.discountGiven)} given</p>
              </div></div>
              {o.state !== 'ended' && <label className="switch"><input type="checkbox" role="switch" aria-label={`${o.title} active`} checked={o.isActive}
                onChange={() => pause.mutate({ id: o.id, on: !o.isActive }, { onError: (e) => toast(apiMessage(e), 'error') })} /><span className="switch__track" aria-hidden="true" /></label>}
            </li>))}</ul></section>
        )}
      </div>
    </AppShell>
  );
}

/** Titles from Click's catalogue you can schedule, with how many upcoming shows you have of each. */
export function CinemaTitlesPage() {
  const q = useCinemaTitles();
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Movies & titles</h1><p className="muted small">{q.data?.note ?? 'Titles you can schedule.'}</p></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : (
          <ul className="title-grid">{q.data!.titles.map((t) => (
            <li key={t.id} className="title-card">
              {t.poster ? <img src={t.poster} alt="" loading="lazy" /> : <span className="title-card__ph" aria-hidden="true"><Icon name="film" size={28} /></span>}
              <div><strong>{t.title}</strong>
                <p className="small muted">{[t.certification, t.runtime ? `${t.runtime} min` : '', t.genres.slice(0, 2).join(', ')].filter(Boolean).join(' · ')}</p>
                <p className="small muted">{t.languages.join(', ')}</p>
                <p className="small"><span className={`tag tag--${t.status === 'now_showing' ? 'success' : 'info'}`}>{t.statusLabel}</span> {t.upcomingHere ? `${t.upcomingHere} upcoming shows here` : 'Not scheduled here'}</p></div>
            </li>))}</ul>
        )}
      </div>
    </AppShell>
  );
}

/** Revenue, occupancy, best titles, busy times, screens, food and offers, from real bookings. */
export function CinemaInsightsPage() {
  const [days, setDays] = useState(30);
  const q = useCinemaInsights(days);
  const d = q.data;
  const pct = (v: number | null) => (v === null ? '—' : `${v}%`);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Insights</h1><p className="muted small">From your shows on Click.</p></div>
          <div className="seg">{[[7, '7 days'], [30, '30 days'], [90, '90 days']].map(([n, l]) => <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n as number)}>{l}</button>)}</div></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <dl className="money-hero">
              <div><dt>Ticket revenue</dt><dd>{formatMoney(d.ticketRevenue)}</dd></div>
              <div><dt>Tickets sold</dt><dd>{d.ticketsSold}</dd></div>
              <div><dt>Occupancy</dt><dd>{pct(d.occupancy)}</dd></div>
              <div><dt>Food & drinks</dt><dd>{formatMoney(d.foodRevenue)}</dd></div>
            </dl>
            <section className="mod"><dl className="ledger">
              <div><dt>Shows</dt><dd>{d.shows}</dd></div>
              <div><dt>Average ticket</dt><dd>{d.avgTicket ? formatMoney(d.avgTicket, true) : '—'}</dd></div>
              <div><dt>Food per ticket</dt><dd>{d.foodPerTicket ? formatMoney(d.foodPerTicket, true) : '—'}</dd></div>
              <div><dt>Customers who entered</dt><dd>{pct(d.checkInRate)}</dd></div>
              <div><dt>Bookings cancelled</dt><dd>{pct(d.cancellationRate)} of {d.bookings}</dd></div>
              <div><dt>Bookings with your offers</dt><dd>{d.offerBookings} · {formatMoney(d.offerDiscount)} off</dd></div>
            </dl></section>
            {d.titles.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="film" size={18} />Titles</h2>
              <ol className="rank">{d.titles.map((t) => <li key={t.title}><span>{t.title}</span><span className="muted small">{t.shows} show{t.shows === 1 ? '' : 's'} · {t.sold} ticket{t.sold === 1 ? '' : 's'} · {pct(t.occupancy)} full · {formatMoney(t.revenue)}</span></li>)}</ol></section>}
            <section className="mod"><h2 className="mod__title"><Icon name="clock" size={18} />Occupancy by time of day</h2>
              <ol className="rank">{d.bands.map((b) => <li key={b.key}><span>{b.label}</span><span className="muted small">{b.shows} shows · {pct(b.occupancy)}</span></li>)}</ol></section>
            {d.screens.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="grid" size={18} />Screens</h2>
              <ol className="rank">{d.screens.map((s) => <li key={s.name}><span>{s.name}</span><span className="muted small">{s.shows} shows · {pct(s.occupancy)}</span></li>)}</ol></section>}
            <p className="small muted">{d.note}</p>
          </>
        )}
      </div>
    </AppShell>
  );
}
