import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { Medicine, Medicines } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useCompliance, useMedicines, usePharmacyInsights, usePharmacyMutation, useStockHistory } from '../../features/pharmacy/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

const STATE: Record<Medicine['state'], [string, string]> = { ok: ['success', 'In stock'], low: ['urgent', 'Low stock'], out: ['urgent', 'Out of stock'],
  untracked: ['info', 'Not tracked'], off: ['muted', 'Unavailable'], hidden: ['muted', 'Hidden'] };

function MedicineForm({ med, onDone }: { med?: Medicine; onDone: () => void }) {
  const toast = useToast();
  const save = usePharmacyMutation((body: Record<string, unknown>) => (med ? api.pharmacy.updateMedicine(med.id, body) : api.pharmacy.createMedicine(body)));
  const [f, setF] = useState<Record<string, string | boolean>>(med ? { name: med.name, brand: med.brand, unit: med.unit, price: med.price, mrp: med.mrp ?? '',
    barcode: med.barcode, description: med.description, requiresPrescription: med.requiresPrescription } : { requiresPrescription: false, stock: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (p: Record<string, string | boolean>) => setF((x) => ({ ...x, ...p }));
  const input = (k: string, label: string, mode?: 'decimal' | 'numeric') => (
    <label className="field"><span className="field__label">{label}</span>
      <input className="field__input" inputMode={mode} value={String(f[k] ?? '')} onChange={(e) => set({ [k]: e.target.value })} />
      {errors[k] && <span className="field__error">{errors[k]}</span>}</label>
  );
  return (
    <form className="mod editor" noValidate onSubmit={(e) => {
      e.preventDefault(); setErrors({});
      save.mutate(f, { onSuccess: () => { toast(med ? 'Medicine saved' : 'Medicine added'); onDone(); },
        onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
    }}>
      <h2 className="mod__title">{med ? `Edit ${med.name}` : 'Add a medicine'}</h2>
      <div className="editor__grid">
        {input('name', 'Name and strength, e.g. Paracetamol 500 mg')}
        {input('brand', 'Brand / manufacturer')}
        {input('unit', 'Pack, e.g. 10 tablets')}
        {input('barcode', 'Barcode (optional)', 'numeric')}
        {input('price', 'Selling price (₹)', 'decimal')}
        {input('mrp', 'MRP (₹)', 'decimal')}
        {!med && input('stock', 'Opening stock (units, empty = not tracked)', 'numeric')}
      </div>
      <label className="check"><input type="checkbox" checked={!!f.requiresPrescription} onChange={(e) => set({ requiresPrescription: e.target.checked })} />
        Prescription only (Schedule H / H1 / X): customers need a prescription you verified</label>
      <div className="dialog__actions">
        <button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
        <Button type="submit" loading={save.isPending}>{med ? 'Save' : 'Add medicine'}</Button>
      </div>
    </form>
  );
}

function StockForm({ med, data, onDone }: { med: Medicine; data: Medicines; onDone: () => void }) {
  const toast = useToast();
  const save = usePharmacyMutation((body: { change: number; reason: string; note?: string; batch?: string; expiresOn?: string }) => api.pharmacy.adjustStock(med.id, body));
  const [f, setF] = useState({ change: '', reason: 'received', note: '', batch: '', expiresOn: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  return (
    <form className="editor rate-form" noValidate onSubmit={(e) => {
      e.preventDefault(); setErrors({});
      const removing = ['damaged', 'expired'].includes(f.reason);
      const n = Math.abs(Number(f.change)) * (removing || f.change.trim().startsWith('-') ? -1 : 1);
      save.mutate({ change: n, reason: f.reason, note: f.note || undefined, batch: f.batch || undefined, expiresOn: f.expiresOn || undefined }, {
        onSuccess: () => { toast('Stock updated'); onDone(); }, onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
    }}>
      <div className="editor__grid">
        <label className="field"><span className="field__label">Reason</span>
          <select className="field__input" value={f.reason} onChange={(e) => setF((x) => ({ ...x, reason: e.target.value }))}>
            {data.reasons.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}</select></label>
        <label className="field"><span className="field__label">{['damaged', 'expired'].includes(f.reason) ? 'Units to remove' : 'Units (use − to remove)'}</span>
          <input className="field__input" inputMode="numeric" value={f.change} onChange={(e) => setF((x) => ({ ...x, change: e.target.value }))} />
          {errors.change && <span className="field__error">{errors.change}</span>}</label>
        {f.reason === 'received' && <>
          <label className="field"><span className="field__label">Batch number</span><input className="field__input" value={f.batch} onChange={(e) => setF((x) => ({ ...x, batch: e.target.value }))} /></label>
          <label className="field"><span className="field__label">Expiry date</span><input className="field__input" type="date" value={f.expiresOn} onChange={(e) => setF((x) => ({ ...x, expiresOn: e.target.value }))} />
            {errors.expiresOn && <span className="field__error">{errors.expiresOn}</span>}</label>
        </>}
      </div>
      <label className="field"><span className="field__label">Note (optional)</span><input className="field__input" value={f.note} onChange={(e) => setF((x) => ({ ...x, note: e.target.value }))} /></label>
      <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
        <Button type="submit" size="sm" loading={save.isPending}>Update stock</Button></div>
    </form>
  );
}

/** Medicines customers can order: price vs MRP, prescription-only flag, availability and stock with batch/expiry history. */
export function MedicinesPage() {
  const [view, setView] = useState('all');
  const [q, setQ] = useState('');
  const meds = useMedicines(view, q);
  const history = useStockHistory();
  const toast = useToast();
  const toggle = usePharmacyMutation((m: Medicine) => api.pharmacy.updateMedicine(m.id, { isAvailable: !m.isAvailable }));
  const [editing, setEditing] = useState<Medicine | 'new' | null>(null);
  const [stockFor, setStockFor] = useState<string | null>(null);
  const d = meds.data;
  const expiring = history.data?.expiring ?? [];
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Medicines & stock</h1><p className="muted small">What customers can order from you. Orders deduct stock automatically.</p></div>
          {!editing && <Button size="sm" onClick={() => setEditing('new')}><Icon name="plus" size={16} /> Medicine</Button>}</div>
        {expiring.length > 0 && (
          <div className="notice notice--warning" role="status"><Icon name="alert" size={18} />
            <span>{expiring.filter((x) => x.expired).length ? `${expiring.filter((x) => x.expired).length} batch(es) expired. ` : ''}{expiring.length} batch(es) expire within 60 days: {expiring.slice(0, 3).map((x) => `${x.medicine}${x.batch ? ` (${x.batch})` : ''} ${x.expiresOn}`).join(', ')}. Remove expired stock with reason “Expired”.</span></div>
        )}
        {editing && <MedicineForm med={editing === 'new' ? undefined : editing} onDone={() => setEditing(null)} />}
        <div className="seg seg--wrap" role="tablist" aria-label="Filter medicines">
          {(d?.views ?? []).map((v) => <button key={v.key} type="button" role="tab" aria-selected={view === v.key} className={`seg__btn ${view === v.key ? 'is-active' : ''}`} onClick={() => setView(v.key)}>{v.label} · {v.count}</button>)}
        </div>
        <div className="search-row"><input className="field__input" type="search" placeholder="Search name, brand or barcode" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        {meds.isPending ? <Skeleton height={200} radius={20} /> : meds.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(meds.error)}</p><Button onClick={() => void meds.refetch()}>Try again</Button></div>
        ) : d!.results.length === 0 ? <Empty icon="plus" title="No medicines here." message="Add the medicines you sell, with price, MRP and stock." /> : (
          <section className="mod"><ul className="mlist">
            {d!.results.map((m) => (
              <li key={m.id} className={`mitem ${m.isAvailable && m.isActive ? '' : 'mitem--off'}`}>
                <div className="mitem__main"><div className="mitem__text">
                  <p className="mitem__name">{m.name}{m.requiresPrescription && <span className="tag tag--info">Rx</span>}<span className={`tag tag--${STATE[m.state][0]}`}>{STATE[m.state][1]}</span></p>
                  <p className="small muted">{[m.brand, m.unit].filter(Boolean).join(' · ')} · {formatMoney(m.price, true)}{m.mrp ? ` (MRP ${formatMoney(m.mrp, true)})` : ''} · stock {m.stock ?? '—'} · {m.unitsSold} sold</p>
                </div></div>
                <div className="mitem__actions">
                  <label className="switch"><input type="checkbox" role="switch" aria-label={`${m.name} available to order`} checked={m.isAvailable}
                    onChange={() => toggle.mutate(m, { onError: (e) => toast(apiMessage(e), 'error') })} /><span className="switch__track" aria-hidden="true" /></label>
                  <button type="button" className="icon-btn icon-btn--sm" aria-label={`Update stock of ${m.name}`} onClick={() => setStockFor(stockFor === m.id ? null : m.id)}><Icon name="warehouse" size={14} /></button>
                  <button type="button" className="icon-btn icon-btn--sm" aria-label={`Edit ${m.name}`} onClick={() => setEditing(m)}><Icon name="edit" size={14} /></button>
                </div>
                {stockFor === m.id && <StockForm med={m} data={d!} onDone={() => setStockFor(null)} />}
              </li>
            ))}
          </ul></section>
        )}
        {history.data && history.data.moves.length > 0 && (
          <section className="mod"><h2 className="mod__title"><Icon name="history" size={18} />Stock history</h2>
            <ul className="txn">{history.data.moves.slice(0, 20).map((m) => (
              <li key={m.id}><span><strong>{m.medicine}</strong><span className="small muted"> · {m.reason}{m.batch ? ` · batch ${m.batch}` : ''}{m.expiresOn ? ` · exp ${m.expiresOn}` : ''}{m.note ? ` · ${m.note}` : ''} · {new Date(m.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}{m.by ? ` · ${m.by}` : ''}</span></span>
                <span className={`txn__amt ${m.change > 0 ? 'txn__amt--in' : ''}`}>{m.change > 0 ? '+' : ''}{m.change} → {m.stockAfter}</span></li>))}</ul></section>
        )}
      </div>
    </AppShell>
  );
}

/** Pharmacist on record, licences, stock and prescription rules. */
export function PharmacyCompliancePage() {
  const q = useCompliance();
  const toast = useToast();
  const save = usePharmacyMutation((body: Record<string, unknown>) => api.pharmacy.updateCompliance(body));
  const [f, setF] = useState({ pharmacistName: '', pharmacistRegistration: '', lowStockThreshold: '10', rxValidDays: '30' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => { if (q.data) setF({ pharmacistName: q.data.pharmacistName, pharmacistRegistration: q.data.pharmacistRegistration,
    lowStockThreshold: String(q.data.lowStockThreshold), rxValidDays: String(q.data.rxValidDays) }); }, [q.data]);
  const d = q.data;
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Compliance</h1><p className="muted small">Who dispenses, your licences, and the rules Click applies for medicines.</p></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            {!d.ready && <div className="notice notice--warning" role="status"><Icon name="alert" size={18} /><span>Add your registered pharmacist’s name and registration number.</span></div>}
            <form className="mod editor" noValidate onSubmit={(e) => {
              e.preventDefault(); setErrors({});
              save.mutate({ ...f, lowStockThreshold: Number(f.lowStockThreshold), rxValidDays: Number(f.rxValidDays) }, {
                onSuccess: () => toast('Saved'), onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
            }}>
              <h2 className="mod__title"><Icon name="user" size={18} />Pharmacist on record</h2>
              <div className="editor__grid">
                {([['pharmacistName', 'Registered pharmacist'], ['pharmacistRegistration', 'Pharmacy council registration no.'],
                  ['lowStockThreshold', 'Low-stock alert at (units)'], ['rxValidDays', 'Default prescription validity (days)']] as const).map(([k, l]) => (
                  <label key={k} className="field"><span className="field__label">{l}</span>
                    <input className="field__input" value={f[k]} onChange={(e) => setF((x) => ({ ...x, [k]: e.target.value }))} />
                    {errors[k] && <span className="field__error">{errors[k]}</span>}</label>
                ))}
              </div>
              <div className="dialog__actions"><Button type="submit" size="sm" loading={save.isPending}>Save</Button></div>
            </form>
            <section className="mod"><h2 className="mod__title"><Icon name="card" size={18} />Licences & documents</h2>
              <ul className="txn">{d.documents.map((doc) => (
                <li key={doc.key}><span><strong>{doc.label}</strong>{doc.required ? '' : <span className="small muted"> · optional</span>}</span><span className="small">{doc.stateLabel}</span></li>))}</ul>
              <Link to="/documents" className="small">Update documents →</Link></section>
            <section className="mod"><h2 className="mod__title"><Icon name="shield" size={18} />Rules on Click</h2>
              <ul className="help">{d.rules.map((r) => <li key={r}>{r}</li>)}</ul>
              <p className="small muted">{d.rxOnlyListed} prescription-only medicines listed · {d.awaitingReview} prescriptions waiting for review.</p></section>
          </>
        )}
      </div>
    </AppShell>
  );
}

/** Sales, prescription turnaround and approval rate, stock health and best sellers, from real orders. */
export function PharmacyInsightsPage() {
  const [days, setDays] = useState(30);
  const q = usePharmacyInsights(days);
  const d = q.data;
  return (
    <AppShell>
      <div className="page">
        <div className="page__head spread"><div><h1>Insights</h1><p className="muted small">From your orders and prescriptions on Click.</p></div>
          <div className="seg">{[7, 30, 90].map((n) => <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n)}>{n} days</button>)}</div></div>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? <p className="muted">{apiMessage(q.error)}</p> : d && (
          <>
            <dl className="money-hero">
              <div><dt>Sales</dt><dd>{formatMoney(d.sales)}</dd></div>
              <div><dt>Orders</dt><dd>{d.orders}</dd></div>
              <div><dt>Prescriptions</dt><dd>{d.prescriptions}</dd></div>
              <div><dt>Review time (avg.)</dt><dd>{d.avgReviewHours === null ? '—' : `${d.avgReviewHours} h`}</dd></div>
            </dl>
            <section className="mod"><dl className="ledger">
              <div><dt>Average order</dt><dd>{d.avgOrder ? formatMoney(d.avgOrder) : '—'}</dd></div>
              <div><dt>Prescriptions accepted</dt><dd>{d.approvalRate === null ? '—' : `${d.approvalRate}% of ${d.reviewed}`}</dd></div>
              <div><dt>Low stock / out of stock</dt><dd>{d.lowStock} / {d.outOfStock}</dd></div>
            </dl></section>
            {d.top.length > 0 && <section className="mod"><h2 className="mod__title"><Icon name="chart" size={18} />Best sellers</h2>
              <ol className="rank">{d.top.map((t) => <li key={t.name}><span>{t.name}</span><span className="muted small">{t.units} units</span></li>)}</ol></section>}
            <p className="small muted">{d.note}</p>
          </>
        )}
      </div>
    </AppShell>
  );
}
