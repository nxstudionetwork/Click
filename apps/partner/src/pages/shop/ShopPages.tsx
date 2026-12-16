import { useEffect, useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { ShopHours } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useShopHistory, useShopHours, useShopInsights, useShopMutation } from '../../features/shop/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

/** Weekly opening hours: customers can only order while the shop is open. */
export function ShopHoursPage() {
  const q = useShopHours();
  const toast = useToast();
  const save = useShopMutation((hours: ShopHours['hours']) => api.shop.setHours(hours));
  const [hours, setHours] = useState<ShopHours['hours']>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => { if (q.data) setHours(q.data.hours); }, [q.data]);
  const noneSet = hours.every((h) => h.slots.length === 0);
  const setSlot = (wd: number, i: number, k: 'opensAt' | 'closesAt', v: string) =>
    setHours((hs) => hs.map((h) => (h.weekday === wd ? { ...h, slots: h.slots.map((s, j) => (j === i ? { ...s, [k]: v } : s)) } : h)));
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Opening hours</h1><p className="muted small">{q.data ? `${q.data.store.name} · ` : ''}Customers can order only while you’re open. Use the status switch for a quick pause.</p></div>
        {q.isPending ? <Skeleton height={300} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : (
          <section className="mod editor">
            <h2 className="mod__title"><Icon name="clock" size={18} />Weekly hours</h2>
            {noneSet && <p className="small muted">No hours set: customers can order any time your status is Open. Add hours to take orders only when you’re open; days left empty are closed.</p>}
            {hours.map((h) => (
              <div key={h.weekday} className="hours-row">
                <strong>{h.day}</strong>
                <div className="hours-row__slots">
                  {h.slots.length === 0 && <span className="small muted">{noneSet ? 'Any time' : 'Closed'}</span>}
                  {h.slots.map((s, i) => (
                    <span key={i} className="hours-slot">
                      <input type="time" className="field__input" aria-label={`${h.day} opens`} value={s.opensAt} onChange={(e) => setSlot(h.weekday, i, 'opensAt', e.target.value)} />
                      <span aria-hidden="true">–</span>
                      <input type="time" className="field__input" aria-label={`${h.day} closes`} value={s.closesAt} onChange={(e) => setSlot(h.weekday, i, 'closesAt', e.target.value)} />
                      <button type="button" className="icon-btn icon-btn--sm" aria-label={`Remove ${h.day} hours`}
                        onClick={() => setHours((hs) => hs.map((x) => (x.weekday === h.weekday ? { ...x, slots: x.slots.filter((_, j) => j !== i) } : x)))}><Icon name="close" size={14} /></button>
                    </span>
                  ))}
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => setHours((hs) => hs.map((x) => (x.weekday === h.weekday ? { ...x, slots: [...x.slots, { opensAt: '09:00', closesAt: '21:00' }] } : x)))}>
                    <Icon name="plus" size={14} /> Add hours</button>
                </div>
              </div>
            ))}
            {errors.hours && <span className="field__error">{errors.hours}</span>}
            <div className="dialog__actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => { const mon = hours[0]?.slots ?? []; setHours((hs) => hs.map((x) => ({ ...x, slots: mon }))); }}>Copy Monday to every day</button>
              <Button size="sm" loading={save.isPending} onClick={() => { setErrors({}); save.mutate(hours, { onSuccess: () => toast('Hours saved'), onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); } }); }}>Save hours</Button>
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}

/** Every stock change, who made it and why: orders, deliveries received, counts, damage. */
export function ShopStockHistoryPage() {
  const q = useShopHistory();
  const label = (v: string) => q.data?.reasons.find((r) => r.value === v)?.label ?? v;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Stock history</h1><p className="muted small">The latest stock changes you and your team made. Orders deduct stock automatically.</p></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : q.data!.moves.length === 0
          ? <Empty icon="history" title="No stock changes yet." message="Open a product and use Update stock when a delivery arrives or after a count." /> : (
          <section className="mod"><ul className="txn">{q.data!.moves.map((m) => (
            <li key={m.id}><span><strong>{m.product}</strong><span className="small muted"> · {label(m.reason)}{m.note ? ` · ${m.note}` : ''} · {m.by} · {new Date(m.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}</span></span>
              <span className={`txn__amt ${m.change > 0 ? 'txn__amt--in' : ''}`}>{m.change > 0 ? '+' : ''}{m.change} → {m.stockAfter}</span></li>))}</ul></section>
        )}
      </div>
    </AppShell>
  );
}

/** Sales, orders, average order, top products, peak hours and repeat customers from real orders. */
export function ShopInsightsPage() {
  const [days, setDays] = useState(30);
  const q = useShopInsights(days);
  const d = q.data;
  const max = Math.max(1, ...(d?.peakHours ?? []).map((x) => x.orders));
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Insights</h1><p className="muted small">From orders customers placed with you on Click.</p></div>
          <div className="seg">{[[7, '7 days'], [30, '30 days'], [90, '90 days']].map(([n, l]) => <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n as number)}>{l}</button>)}</div></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <dl className="money-hero">
              <div><dt>Sales</dt><dd>{formatMoney(d.sales)}</dd></div>
              <div><dt>Orders</dt><dd>{d.orders}</dd></div>
              <div><dt>Average order</dt><dd>{d.avgOrder ? formatMoney(d.avgOrder) : '—'}</dd></div>
              <div><dt>Customers</dt><dd>{d.customers}{d.repeatCustomers ? ` · ${d.repeatCustomers} repeat` : ''}</dd></div>
            </dl>
            <section className="mod"><dl className="ledger">
              <div><dt>Cancelled orders</dt><dd>{d.cancellationRate === null ? '—' : `${d.cancellationRate}%`}</dd></div>
              <div><dt>Low stock</dt><dd>{d.lowStock}</dd></div>
              <div><dt>Out of stock</dt><dd>{d.outOfStock}</dd></div>
            </dl></section>
            {d.peakHours.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="clock" size={18} />Busy hours</h2>
              <div className="vbars" role="img" aria-label="Orders by hour of day">{d.peakHours.map((x) => <span key={x.hour} className="vbars__bar" style={{ height: `${Math.max(2, (x.orders / max) * 100)}%` }} title={`${x.hour}:00 · ${x.orders} orders`} />)}</div></section>}
            {d.top.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="star" size={18} />Top products</h2>
              <ol className="rank">{d.top.map((t) => <li key={t.name}><span>{t.name}</span><span className="muted small">{t.units} sold · {formatMoney(t.value)}</span></li>)}</ol></section>}
            <p className="small muted">{d.note}</p>
          </>
        )}
      </div>
    </AppShell>
  );
}
