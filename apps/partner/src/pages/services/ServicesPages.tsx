import { useEffect, useRef, useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { ServicesSchedule } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useServicesCatalog, useServicesMutation, useServicesPerformance, useServicesPortfolio, useServicesSchedule } from '../../features/services/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

function PriceEdit({ jobId, own, catalog, label }: { jobId: string; own: string | null; catalog: string | null; label: string }) {
  const toast = useToast();
  const save = useServicesMutation((price: string | null) => api.services.setPrice(jobId, price));
  const [v, setV] = useState(own ?? '');
  const [err, setErr] = useState('');
  return (
    <form className="price-edit" onSubmit={(e) => {
      e.preventDefault(); setErr('');
      save.mutate(v.trim() ? v.trim() : null, { onSuccess: () => toast(v.trim() ? 'Price saved' : 'Back to Click’s price'),
        onError: (er) => { setErr(fieldErrors(er).price ?? apiMessage(er)); } });
    }}>
      <label className="visually-hidden" htmlFor={`p-${jobId}`}>Your price for {label}</label>
      <input id={`p-${jobId}`} className="field__input" inputMode="decimal" placeholder={catalog ? `Click: ${Number(catalog).toFixed(0)}` : '—'} value={v} onChange={(e) => setV(e.target.value)} />
      <Button type="submit" size="sm" variant="outline" loading={save.isPending}>Save</Button>
      {err && <span className="field__error">{err}</span>}
    </form>
  );
}

/** Which services you offer and at what price; instant and quote jobs on or off. */
export function ServicesCatalogPage() {
  const q = useServicesCatalog();
  const toast = useToast();
  const setService = useServicesMutation(({ id, offered }: { id: string; offered: boolean }) => api.services.setService(id, offered));
  const flags = useServicesMutation((body: { instantEnabled?: boolean; quoteJobs?: boolean }) => api.services.setFlags(body));
  const d = q.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Services & prices</h1><p className="muted small">{d?.note ?? 'What customers can book you for, and your prices.'}</p></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d && (
          <>
            <section className="mod">
              {([['instantEnabled', 'Instant jobs', 'Take “as soon as possible” requests while you’re available.', d.instantEnabled],
                ['quoteJobs', 'Quote jobs', 'Take jobs you price after inspecting.', d.quoteJobs]] as const).map(([k, l, h, on]) => (
                <label key={k} className="setting"><span><strong>{l}</strong><span className="small muted">{h}</span></span>
                  <span className="switch"><input type="checkbox" role="switch" aria-label={l} checked={on} onChange={(e) => flags.mutate({ [k]: e.target.checked }, { onError: (er) => toast(apiMessage(er), 'error') })} />
                    <span className="switch__track" aria-hidden="true" /></span></label>
              ))}
            </section>
            {d.categories.map((c) => (
              <section key={c.id} className={`mod ${c.offered ? '' : 'mcat--hidden'}`}>
                <div className="spread">
                  <h2 className="mod__title"><Icon name="wrench" size={18} />{c.name}{c.primary && <span className="tag tag--info">Main</span>}</h2>
                  {!c.primary && (
                    <label className="switch"><input type="checkbox" role="switch" aria-label={`Offer ${c.name}`} checked={c.offered}
                      onChange={(e) => setService.mutate({ id: c.id, offered: e.target.checked }, { onError: (er) => toast(apiMessage(er), 'error') })} />
                      <span className="switch__track" aria-hidden="true" /><span className="switch__text small">{c.offered ? 'Offered' : 'Not offered'}</span></label>
                  )}
                </div>
                {c.offered && (
                  <ul className="mlist">{c.jobs.map((j) => (
                    <li key={j.id} className="mitem">
                      <div className="mitem__main"><div className="mitem__text">
                        <p className="mitem__name">{j.name}</p>
                        <p className="small muted">{j.pricingLabel} · {j.priceLabel} · ~{j.durationMinutes} min{j.instant ? ' · instant' : ''}{j.schedulable ? ' · schedulable' : ''}</p>
                      </div></div>
                      {j.pricing === 'quote' ? <span className="small muted">Priced after inspection</span>
                        : <PriceEdit jobId={j.id} own={j.ownPrice} catalog={j.catalogPrice} label={j.name} />}
                    </li>
                  ))}</ul>
                )}
              </section>
            ))}
          </>
        )}
      </div>
    </AppShell>
  );
}

/** Weekly working hours and days off: customers can only book you inside them. */
export function ServicesSchedulePage() {
  const q = useServicesSchedule();
  const toast = useToast();
  const saveHours = useServicesMutation((hours: ServicesSchedule['hours']) => api.services.setHours(hours));
  const addOff = useServicesMutation((body: { startsOn: string; endsOn: string; reason?: string }) => api.services.addTimeOff(body));
  const removeOff = useServicesMutation((id: string) => api.services.removeTimeOff(id));
  const [hours, setHours] = useState<ServicesSchedule['hours']>([]);
  const [off, setOff] = useState({ startsOn: '', endsOn: '', reason: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => { if (q.data) setHours(q.data.hours); }, [q.data]);
  const setSlot = (wd: number, i: number, k: 'startsAt' | 'endsAt', v: string) =>
    setHours((hs) => hs.map((h) => (h.weekday === wd ? { ...h, slots: h.slots.map((s, j) => (j === i ? { ...s, [k]: v } : s)) } : h)));
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Schedule</h1><p className="muted small">Customers can book you only inside these hours, and never on your days off.</p></div>
        {q.isPending ? <Skeleton height={300} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : (
          <>
            <section className="mod editor">
              <h2 className="mod__title"><Icon name="clock" size={18} />Working hours</h2>
              {hours.map((h) => (
                <div key={h.weekday} className="hours-row">
                  <strong>{h.day}</strong>
                  <div className="hours-row__slots">
                    {h.slots.length === 0 && <span className="small muted">Not working</span>}
                    {h.slots.map((s, i) => (
                      <span key={i} className="hours-slot">
                        <input type="time" className="field__input" aria-label={`${h.day} start`} value={s.startsAt} onChange={(e) => setSlot(h.weekday, i, 'startsAt', e.target.value)} />
                        <span aria-hidden="true">–</span>
                        <input type="time" className="field__input" aria-label={`${h.day} end`} value={s.endsAt} onChange={(e) => setSlot(h.weekday, i, 'endsAt', e.target.value)} />
                        <button type="button" className="icon-btn icon-btn--sm" aria-label={`Remove ${h.day} hours`}
                          onClick={() => setHours((hs) => hs.map((x) => (x.weekday === h.weekday ? { ...x, slots: x.slots.filter((_, j) => j !== i) } : x)))}><Icon name="close" size={14} /></button>
                      </span>
                    ))}
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => setHours((hs) => hs.map((x) => (x.weekday === h.weekday ? { ...x, slots: [...x.slots, { startsAt: '09:00', endsAt: '18:00' }] } : x)))}>
                      <Icon name="plus" size={14} /> Add hours</button>
                  </div>
                </div>
              ))}
              {errors.hours && <span className="field__error">{errors.hours}</span>}
              <div className="dialog__actions">
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => { const mon = hours[0]?.slots ?? []; setHours((hs) => hs.map((x) => (x.weekday < 6 ? { ...x, slots: mon } : x))); }}>Copy Monday to Mon–Sat</button>
                <Button size="sm" loading={saveHours.isPending} onClick={() => { setErrors({}); saveHours.mutate(hours, { onSuccess: () => toast('Hours saved'), onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); } }); }}>Save hours</Button>
              </div>
            </section>
            <section className="mod editor">
              <h2 className="mod__title"><Icon name="history" size={18} />Days off</h2>
              {q.data!.timeOff.length === 0 ? <p className="small muted">No days off planned.</p> : (
                <ul className="txn">{q.data!.timeOff.map((o) => (
                  <li key={o.id}><span><strong>{o.startsOn === o.endsOn ? o.startsOn : `${o.startsOn} – ${o.endsOn}`}</strong>{o.reason && <span className="small muted"> · {o.reason}</span>}</span>
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => removeOff.mutate(o.id)}>Remove</button></li>))}</ul>
              )}
              <div className="editor__grid">
                <label className="field"><span className="field__label">From</span><input type="date" className="field__input" value={off.startsOn} onChange={(e) => setOff((x) => ({ ...x, startsOn: e.target.value }))} />
                  {errors.startsOn && <span className="field__error">{errors.startsOn}</span>}</label>
                <label className="field"><span className="field__label">To</span><input type="date" className="field__input" value={off.endsOn} min={off.startsOn} onChange={(e) => setOff((x) => ({ ...x, endsOn: e.target.value }))} />
                  {errors.endsOn && <span className="field__error">{errors.endsOn}</span>}</label>
                <label className="field"><span className="field__label">Reason (optional)</span><input className="field__input" value={off.reason} onChange={(e) => setOff((x) => ({ ...x, reason: e.target.value }))} /></label>
              </div>
              <div className="dialog__actions"><Button size="sm" variant="outline" disabled={!off.startsOn} loading={addOff.isPending}
                onClick={() => { setErrors({}); addOff.mutate({ ...off, endsOn: off.endsOn || off.startsOn }, { onSuccess: () => { toast('Day off added'); setOff({ startsOn: '', endsOn: '', reason: '' }); },
                  onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); } }); }}>Add days off</Button></div>
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}

/** Photos of your work customers see on your Click profile. */
export function ServicesPortfolioPage() {
  const q = useServicesPortfolio();
  const toast = useToast();
  const add = useServicesMutation(({ file, caption }: { file: File; caption: string }) => api.services.addPhoto(file, caption));
  const remove = useServicesMutation((id: string) => api.services.removePhoto(id));
  const [caption, setCaption] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Portfolio</h1><p className="muted small">Real photos of your work help customers choose you. Up to {q.data?.max ?? 24}.</p></div>
        <section className="mod editor">
          <div className="search-row">
            <input className="field__input" placeholder="Caption, e.g. Kitchen sink fitting" maxLength={160} value={caption} onChange={(e) => setCaption(e.target.value)} />
            <label className="btn btn--primary btn--sm"><Icon name="camera" size={16} /> {add.isPending ? 'Uploading…' : 'Add photo'}
              <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" className="visually-hidden" disabled={add.isPending}
                onChange={(e) => { const f = e.target.files?.[0]; if (!f) return; add.mutate({ file: f, caption }, { onSuccess: () => { toast('Photo added'); setCaption(''); }, onError: (er) => toast(apiMessage(er), 'error') }); if (fileRef.current) fileRef.current.value = ''; }} /></label>
          </div>
        </section>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : q.data!.photos.length === 0
          ? <Empty icon="camera" title="No photos yet." message="Add before-and-after photos of jobs you’ve done." /> : (
          <ul className="pf-grid">{q.data!.photos.map((p) => (
            <li key={p.id} className="pf"><img src={p.url} alt={p.caption || 'Work photo'} loading="lazy" />
              <span className="small">{p.caption}</span>
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => remove.mutate(p.id)}>Remove</button></li>))}</ul>
        )}
      </div>
    </AppShell>
  );
}

/** Jobs, value, cash vs Click, acceptance and quote approval, ratings and reviews, from real bookings. */
export function ServicesPerformancePage() {
  const [days, setDays] = useState(7);
  const q = useServicesPerformance(days);
  const d = q.data;
  const max = Math.max(1, ...(d?.byDay ?? []).map((x) => Number(x.value)));
  const pct = (v: number | null) => (v === null ? '—' : `${v}%`);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Earnings & performance</h1><p className="muted small">From your jobs on Click.</p></div>
          <div className="seg">{[[1, 'Today'], [7, '7 days'], [30, '30 days']].map(([n, l]) => <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n as number)}>{l}</button>)}</div></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <dl className="money-hero">
              <div><dt>Job value</dt><dd>{formatMoney(d.value)}</dd></div>
              <div><dt>Jobs completed</dt><dd>{d.completed}</dd></div>
              <div><dt>Cash received</dt><dd>{formatMoney(d.cash)}</dd></div>
              <div><dt>Paid via Click</dt><dd>{formatMoney(d.paidViaClick)}</dd></div>
            </dl>
            {days > 1 && <section className="mod"><h2 className="mod__title"><Icon name="chart" size={18} />By day</h2>
              <div className="vbars" role="img" aria-label="Job value by day">{d.byDay.map((x) => <span key={x.date} className="vbars__bar" style={{ height: `${Math.max(2, (Number(x.value) / max) * 100)}%` }} title={`${x.date}: ${x.jobs} · ${formatMoney(x.value)}`} />)}</div></section>}
            <section className="mod"><dl className="ledger">
              <div><dt>Requests accepted</dt><dd>{pct(d.acceptanceRate)}</dd></div>
              <div><dt>Quotes approved</dt><dd>{pct(d.quoteApprovalRate)}</dd></div>
              <div><dt>Cancelled</dt><dd>{d.cancelled}</dd></div>
              <div><dt>Rating</dt><dd>{d.rating.count ? `${d.rating.overall}★ · ${d.rating.count} reviews` : 'No reviews yet'}</dd></div>
            </dl></section>
            {d.byService.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="wrench" size={18} />By service</h2>
              <ol className="rank">{d.byService.map((s) => <li key={s.name}><span>{s.name}</span><span className="muted small">{s.jobs} jobs · {formatMoney(s.value)}</span></li>)}</ol></section>}
            {d.recentReviews.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="star" size={18} />Recent reviews</h2>
              {d.recentReviews.map((r, i) => <p key={i} className="quote">{'★'.repeat(r.stars)} {r.comment}</p>)}</section>}
            <p className="small muted">{d.note}</p>
          </>
        )}
      </div>
    </AppShell>
  );
}
