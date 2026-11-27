import { useRef, useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useTravelMutation, useTripInsights, useTripOffers, useTripPhotos, useTripReviews } from '../../features/travel/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';
import { cap, fmtDate, useTravelWords, ymd } from './TripsPage';

/** Real photos customers see on your listing; the first one is the cover. */
export function TripPhotosPage() {
  const q = useTripPhotos();
  const toast = useToast();
  const add = useTravelMutation(({ file, caption }: { file: File; caption: string }) => api.travel.addPhoto(file, caption));
  const cover = useTravelMutation((id: string) => api.travel.updatePhoto(id, { makeCover: true }));
  const remove = useTravelMutation((id: string) => api.travel.removePhoto(id));
  const [caption, setCaption] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Photos</h1><p className="muted small">Real photos of your trips, places and stays help customers choose you. Up to {q.data?.max ?? 20}; the first is your cover.</p></div>
        <section className="mod editor">
          <div className="search-row">
            <input className="field__input" placeholder="Caption, e.g. Sunrise at Nandi Hills" maxLength={140} value={caption} onChange={(e) => setCaption(e.target.value)} />
            <label className="btn btn--primary btn--sm"><Icon name="camera" size={16} /> {add.isPending ? 'Uploading…' : 'Add photo'}
              <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" className="visually-hidden" disabled={add.isPending}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) add.mutate({ file: f, caption }, { onSuccess: () => { toast('Photo added'); setCaption(''); }, onError: (er) => toast(apiMessage(er), 'error') }); if (fileRef.current) fileRef.current.value = ''; }} /></label>
          </div>
          <p className="small muted">JPG, PNG or WebP up to 8 MB. Photos are resized and stripped of location data before customers see them.</p>
        </section>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : q.data!.photos.length === 0
          ? <Empty icon="camera" title="No photos yet." message="Add photos of your trips, places, vehicles and stays." /> : (
          <ul className="pf-grid">{q.data!.photos.map((p, i) => (
            <li key={p.id} className="pf"><img src={p.thumb} alt={p.caption || 'Listing photo'} loading="lazy" />
              <span className="small">{i === 0 ? <strong>Cover · </strong> : null}{p.caption}</span>
              <span className="work__actions">
                {i > 0 && <button type="button" className="btn btn--ghost btn--sm" onClick={() => cover.mutate(p.id)}>Make cover</button>}
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => remove.mutate(p.id, { onError: (e) => toast(apiMessage(e), 'error') })}>Remove</button>
              </span></li>))}</ul>
        )}
      </div>
    </AppShell>
  );
}

/** Your own discounts: automatic or with a code, a percent off with an optional cap. */
export function TripOffersPage() {
  const q = useTripOffers();
  const toast = useToast();
  const add = useTravelMutation((body: Record<string, unknown>) => api.travel.createOffer(body));
  const pause = useTravelMutation(({ id, on }: { id: string; on: boolean }) => api.travel.updateOffer(id, on));
  const end = (() => { const d = new Date(); d.setDate(d.getDate() + 14); return ymd(d); })();
  const [f, setF] = useState({ title: '', code: '', percent: '10', maxDiscount: '', minAmount: '', endsAt: end });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Offers</h1><p className="muted small">{q.data?.note ?? 'Discounts on your listing.'}</p></div>
        <form className="mod editor" noValidate onSubmit={(e) => { e.preventDefault(); setErrors({}); add.mutate({ ...f, maxDiscount: f.maxDiscount || undefined, minAmount: f.minAmount || undefined }, {
          onSuccess: () => { toast('Offer live'); setF((x) => ({ ...x, title: '', code: '' })); }, onError: (er) => { setErrors(fieldErrors(er)); toast(apiMessage(er), 'error'); } }); }}>
          <h2 className="mod__title">New offer</h2>
          <div className="editor__grid">
            <label className="field"><span className="field__label">Name customers see</span><input className="field__input" value={f.title} onChange={set('title')} placeholder="Early bird 10% off" />
              {errors.title && <span className="field__error">{errors.title}</span>}</label>
            <label className="field"><span className="field__label">Code (optional; blank = automatic)</span><input className="field__input" value={f.code} onChange={set('code')} placeholder="MONSOON10" />
              {errors.code && <span className="field__error">{errors.code}</span>}</label>
            <label className="field"><span className="field__label">Percent off (5–50)</span><input className="field__input" inputMode="numeric" value={f.percent} onChange={set('percent')} />
              {errors.percent && <span className="field__error">{errors.percent}</span>}</label>
            <label className="field"><span className="field__label">Max discount (₹, optional)</span><input className="field__input" inputMode="decimal" value={f.maxDiscount} onChange={set('maxDiscount')} /></label>
            <label className="field"><span className="field__label">Minimum booking (₹, optional)</span><input className="field__input" inputMode="decimal" value={f.minAmount} onChange={set('minAmount')} /></label>
            <label className="field"><span className="field__label">Ends on</span><input type="date" className="field__input" min={ymd(new Date())} value={f.endsAt} onChange={set('endsAt')} />
              {errors.endsAt && <span className="field__error">{errors.endsAt}</span>}</label>
          </div>
          <div className="dialog__actions"><Button type="submit" size="sm" loading={add.isPending} disabled={!f.title}>Start offer</Button></div>
        </form>
        {q.isPending ? <Skeleton height={160} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : q.data!.offers.length === 0
          ? <Empty icon="tag" title="No offers yet." message="An offer can help fill quieter dates." /> : (
          <section className="mod"><ul className="mlist">{q.data!.offers.map((o) => (
            <li key={o.id} className={`mitem ${o.state === 'live' ? '' : 'mitem--off'}`}>
              <div className="mitem__main"><div className="mitem__text">
                <p className="mitem__name">{o.title}<span className={`tag tag--${o.state === 'live' ? 'success' : 'muted'}`}>{o.state.charAt(0).toUpperCase() + o.state.slice(1)}</span></p>
                <p className="small muted">{o.percent}% off{o.maxDiscount ? ` up to ${formatMoney(o.maxDiscount)}` : ''}{Number(o.minAmount) > 0 ? ` · min ${formatMoney(o.minAmount)}` : ''}
                  {o.code ? ` · code ${o.code}` : ' · automatic'} · until {fmtDate(o.endsAt, { day: 'numeric', month: 'short' })} · used {o.uses}×</p>
              </div></div>
              {o.state !== 'ended' && <label className="switch"><input type="checkbox" role="switch" aria-label={`${o.title} active`} checked={o.isActive}
                onChange={() => pause.mutate({ id: o.id, on: !o.isActive }, { onError: (e) => toast(apiMessage(e), 'error') })} /><span className="switch__track" aria-hidden="true" /></label>}
            </li>))}</ul></section>
        )}
      </div>
    </AppShell>
  );
}

/** Ratings and reviews from customers who completed a booking. */
export function TripReviewsPage() {
  const q = useTripReviews();
  const d = q.data;
  const max = Math.max(1, ...(d?.distribution ?? []).map((x) => x.count));
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Reviews</h1><p className="muted small">Only customers who completed a booking with you can review.</p></div>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <section className="mod rev-sum">
              <div><p className="rev-sum__avg">{d.average ?? '—'}</p><p className="small muted">{d.count} review{d.count === 1 ? '' : 's'}</p></div>
              <ul className="rev-bars">{d.distribution.map((x) => <li key={x.stars}><span className="small">{x.stars}★</span><span className="occ"><span style={{ width: `${(x.count * 100) / max}%` }} /></span><span className="small muted">{x.count}</span></li>)}</ul>
            </section>
            {d.reviews.length === 0 ? <Empty icon="star" title="No reviews yet." message="Reviews appear after customers complete their bookings." /> : (
              <section className="mod">{d.reviews.map((r) => (
                <div key={r.id} className="quote"><p><strong>{'★'.repeat(r.rating)}</strong> <span className="small muted">{r.name} · {r.title} · {fmtDate(r.at, { day: 'numeric', month: 'short', year: 'numeric' })}</span></p>
                  {r.comment && <p>{r.comment}</p>}</div>))}</section>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}

/** Bookings, travellers, revenue, occupancy, best packages, busy days, cancellations and lead time. */
export function TripInsightsPage() {
  const w = useTravelWords();
  const [days, setDays] = useState(30);
  const q = useTripInsights(days);
  const d = q.data;
  const pct = (v: number | null) => (v === null ? '—' : `${v}%`);
  const max = Math.max(1, ...(d?.weekdays ?? []).map((x) => x.travellers));
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Insights</h1><p className="muted small">From your bookings on Click.</p></div>
          <div className="seg">{[[7, '7 days'], [30, '30 days'], [90, '90 days']].map(([n, l]) => <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n as number)}>{l}</button>)}</div></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <dl className="money-hero">
              <div><dt>Revenue</dt><dd>{formatMoney(d.revenue)}</dd></div>
              <div><dt>Bookings</dt><dd>{d.bookings}</dd></div>
              <div><dt>{cap(w.people)}</dt><dd>{d.travellers}</dd></div>
              <div><dt>Places filled</dt><dd>{pct(d.occupancy)}</dd></div>
            </dl>
            <section className="mod"><dl className="ledger">
              <div><dt>Average booking</dt><dd>{d.avgBooking ? formatMoney(d.avgBooking, true) : '—'}</dd></div>
              <div><dt>Checked in</dt><dd>{pct(d.checkInRate)}</dd></div>
              <div><dt>Booked ahead (average)</dt><dd>{d.avgLeadDays === null ? '—' : `${d.avgLeadDays} days`}</dd></div>
              <div><dt>Cancelled</dt><dd>{d.cancelled}{d.cancelledByYou ? ` · ${d.cancelledByYou} by you` : ''} · {formatMoney(d.refunded)} refunded</dd></div>
              <div><dt>Rating</dt><dd>{d.rating ? `${d.rating}★ · ${d.ratingCount}` : 'No reviews yet'}</dd></div>
            </dl></section>
            {d.packages.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="compass" size={18} />{w.listings}</h2>
              <ol className="rank">{d.packages.map((p) => <li key={p.title}><span>{p.title}</span><span className="muted small">{p.bookings} booking{p.bookings === 1 ? '' : 's'} · {p.travellers} {w.people} · {pct(p.occupancy)} full · {formatMoney(p.revenue)}</span></li>)}</ol></section>}
            <section className="mod"><h2 className="mod__title"><Icon name="calendar" size={18} />Busiest days</h2>
              <div className="vbars" role="img" aria-label={`${w.people} by weekday`}>{d.weekdays.map((x) => <span key={x.day} className="vbars__bar" style={{ height: `${Math.max(2, (x.travellers / max) * 100)}%` }} title={`${x.day}: ${x.travellers}`} />)}</div>
              <div className="vbars__labels small muted">{d.weekdays.map((x) => <span key={x.day}>{x.day}</span>)}</div></section>
            <p className="small muted">{d.note}</p>
          </>
        )}
      </div>
    </AppShell>
  );
}
