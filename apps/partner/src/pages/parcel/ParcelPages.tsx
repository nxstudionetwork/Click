import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import { AppShell } from '../../components/AppShell';
import { useParcelPerformance, useParcelPrefs, useUpdateParcelPrefs } from '../../features/parcel/queries';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

/** What jobs this partner takes: distance, services, weight, cash and multi-stop. Matching follows it. */
export function ParcelPrefsPage() {
  const q = useParcelPrefs();
  const save = useUpdateParcelPrefs();
  const toast = useToast();
  const [radius, setRadius] = useState('8');
  const [weight, setWeight] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => { if (q.data) { setRadius(q.data.radiusKm); setWeight(q.data.maxWeightKg ?? ''); } }, [q.data]);
  const d = q.data;
  const update = (body: Parameters<typeof save.mutate>[0], ok = 'Saved. New requests follow it.') => {
    setErrors({});
    save.mutate(body, { onSuccess: () => toast(ok), onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); } });
  };
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Delivery preferences</h1><p className="muted small">Choose the jobs you get. Click still checks your vehicle can carry each one.</p></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d && (
          <>
            <section className="mod editor">
              <h2 className="mod__title"><Icon name="pin" size={18} />Pickup distance</h2>
              <label className="field"><span className="field__label">Travel up to {radius} km to a pickup</span>
                <input type="range" min={1} max={25} step={1} value={Number(radius)} onChange={(e) => setRadius(e.target.value)}
                  onMouseUp={() => update({ radiusKm: radius })} onTouchEnd={() => update({ radiusKm: radius })} onKeyUp={() => update({ radiusKm: radius })} />
                {errors.radiusKm && <span className="field__error">{errors.radiusKm}</span>}</label>
            </section>
            <section className="mod editor">
              <h2 className="mod__title"><Icon name="parcel" size={18} />Services you take</h2>
              <p className="small muted">{d.services.length ? 'Only the ticked services.' : 'All services (tick some to limit).'}</p>
              {d.serviceChoices.map((s) => {
                const on = d.services.length === 0 || d.services.includes(s.value);
                return (
                  <label key={s.value} className="setting">
                    <span><strong>{s.label}</strong><span className="small muted">{s.hint}</span></span>
                    <span className="switch"><input type="checkbox" role="switch" aria-label={s.label} checked={on}
                      onChange={() => {
                        const base = d.services.length ? d.services : d.serviceChoices.map((x) => x.value);
                        const next = on ? base.filter((x) => x !== s.value) : [...base, s.value];
                        if (next.length === 0) { toast('Keep at least one service.', 'error'); return; }
                        update({ services: next.length === d.serviceChoices.length ? [] : next });
                      }} /><span className="switch__track" aria-hidden="true" /></span>
                  </label>
                );
              })}
            </section>
            <section className="mod editor">
              <h2 className="mod__title"><Icon name="bag" size={18} />Package and payment</h2>
              <label className="field"><span className="field__label">Heaviest package (kg), empty = what your vehicle allows ({d.vehicleMaxKg} kg)</span>
                <div className="search-row">
                  <input className="field__input" inputMode="decimal" value={weight} onChange={(e) => setWeight(e.target.value)} />
                  <Button size="sm" variant="outline" onClick={() => update({ maxWeightKg: weight || null })}>Save</Button>
                </div>
                {errors.maxWeightKg && <span className="field__error">{errors.maxWeightKg}</span>}</label>
              <label className="setting"><span><strong>Cash at pickup</strong><span className="small muted">Jobs where the sender pays you in cash.</span></span>
                <span className="switch"><input type="checkbox" role="switch" aria-label="Cash at pickup" checked={d.acceptCash} onChange={(e) => update({ acceptCash: e.target.checked })} />
                  <span className="switch__track" aria-hidden="true" /></span></label>
              <label className="setting"><span><strong>Multi-stop jobs</strong><span className="small muted">Jobs with extra drops on the way.</span></span>
                <span className="switch"><input type="checkbox" role="switch" aria-label="Multi-stop jobs" checked={d.acceptStops} onChange={(e) => update({ acceptStops: e.target.checked })} />
                  <span className="switch__track" aria-hidden="true" /></span></label>
            </section>
            <p className="small muted">Vehicle on your profile: {d.vehicleType || 'not set'}. Change it in <Link to="/profile/edit">Business profile</Link> (Click inspects it).</p>
          </>
        )}
      </div>
    </AppShell>
  );
}

/** Deliveries, value, cash vs paid via Click, on-time and success rates, from real jobs. */
export function ParcelPerformancePage() {
  const [days, setDays] = useState(7);
  const q = useParcelPerformance(days);
  const d = q.data;
  const max = Math.max(1, ...(d?.byDay ?? []).map((x) => Number(x.value)));
  const pct = (v: number | null) => (v === null ? '—' : `${v}%`);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Earnings & performance</h1><p className="muted small">From your deliveries on Click.</p></div>
          <div className="seg">{[[1, 'Today'], [7, '7 days'], [30, '30 days']].map(([n, l]) => (
            <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n as number)}>{l}</button>))}</div></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <dl className="money-hero">
              <div><dt>Delivery value</dt><dd>{formatMoney(d.value)}</dd></div>
              <div><dt>Delivered</dt><dd>{d.delivered}</dd></div>
              <div><dt>Cash collected</dt><dd>{formatMoney(d.cashCollected)}</dd></div>
              <div><dt>Paid via Click</dt><dd>{formatMoney(d.paidViaClick)}</dd></div>
            </dl>
            {days > 1 && (
              <section className="mod"><h2 className="mod__title"><Icon name="chart" size={18} />By day</h2>
                <div className="vbars" role="img" aria-label="Delivery value by day">
                  {d.byDay.map((x) => <span key={x.date} className="vbars__bar" style={{ height: `${Math.max(2, (Number(x.value) / max) * 100)}%` }} title={`${x.date}: ${x.deliveries} · ${formatMoney(x.value)}`} />)}
                </div></section>
            )}
            <section className="mod">
              <dl className="ledger">
                <div><dt>On time</dt><dd>{pct(d.onTimeRate)}</dd></div>
                <div><dt>Delivered successfully</dt><dd>{pct(d.successRate)}</dd></div>
                <div><dt>Requests accepted</dt><dd>{pct(d.acceptanceRate)}</dd></div>
                <div><dt>Time to pickup (avg.)</dt><dd>{d.avgPickupMinutes === null ? '—' : `${d.avgPickupMinutes} min`}</dd></div>
                <div><dt>Pickup to drop (avg.)</dt><dd>{d.avgDeliveryMinutes === null ? '—' : `${d.avgDeliveryMinutes} min`}</dd></div>
                <div><dt>Failed / cancelled</dt><dd>{d.failed} / {d.cancelled}</dd></div>
                <div><dt>Distance</dt><dd>{d.distanceKm} km</dd></div>
              </dl>
            </section>
            {d.recent.length > 0 && (
              <section className="mod"><h2 className="mod__title"><Icon name="history" size={18} />Recent deliveries</h2>
                <ul className="txn">{d.recent.map((r) => (
                  <li key={r.number}><span><strong>{r.route}</strong><span className="small muted"> · <span className="mono">{r.number}</span>{r.at ? ` · ${new Date(r.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}` : ''} · {r.payment === 'cash' ? 'Cash' : 'Click'}</span></span>
                    <span className="txn__amt">{formatMoney(r.value)}</span></li>))}</ul></section>
            )}
            <p className="small muted">{d.note} <Link to="/wallet">Wallet</Link></p>
          </>
        )}
      </div>
    </AppShell>
  );
}
