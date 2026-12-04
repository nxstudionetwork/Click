/* eslint-disable @typescript-eslint/no-explicit-any */
/** Supply chain: inbound & ASN, routes, returns, carriers, cost, planning, scenarios, risk, exceptions, analytics, settings. */
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Button, Icon } from '@click/ui';
import { supplyChain } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Pager, Status, Tabs } from '../../components/ui';
import { Load, PARTY, SK, ST, ShipmentDrawer, ShipmentTable, tone, useS } from './index';

export function Inbound() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const q = useS('shipments', { direction: 'inbound', open: 1, page });
  const asn = useS('asn');
  const lk = useS('lookups');
  return <>{ST('Inbound & ASN', 'Purchase orders become expected inbound shipments automatically; a supplier ASN confirms what is coming and when. Goods stay the supplier\'s until delivered.',
    <Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />Record ASN</Button>)}
    <Load q={q}>{() => <Card title="Expected & inbound" flush><ShipmentTable rows={q.data.results} onRow={(s) => setParams({ open: s.id })} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card>}</Load>
    <Load q={asn}>{() => <Card title="Advance shipping notices" flush><DataTable rows={asn.data.results} empty="No ASNs" columns={[
      { key: 'n', label: 'ASN', render: (a: any) => <><strong className="mono">{a.number}</strong><div className="xs muted">{a.po} · {a.supplier}</div></> },
      { key: 'e', label: 'Expected', render: (a: any) => fmtDateTime(a.expected) }, { key: 's', label: 'Shipment', render: (a: any) => <Link to={`?open=${a.shipmentId}`} className="mono">{a.shipment}</Link> },
      { key: 'st', label: 'Status', render: (a: any) => a.status }]} /></Card>}</Load>
    {params.get('open') && <ShipmentDrawer id={params.get('open')!} onClose={() => setParams({})} />}
    {params.get('new') === '1' && <FormDialog title="Advance shipping notice" onClose={() => setParams({})} submitLabel="Record"
      fields={[{ name: 'purchase_order_id', label: 'Purchase order', type: 'select', required: true, options: (lk.data?.openPos ?? []).map((p: any) => ({ value: p.id, label: `${p.number} · ${p.supplier}` })) },
        { name: 'expected_at', label: 'Expected arrival (YYYY-MM-DDTHH:MM)', required: true, half: true }, { name: 'supplier_reference', label: 'Supplier dispatch note', half: true },
        { name: 'carrier_id', label: 'Carrier', type: 'select', half: true, options: (lk.data?.carriers ?? []).filter((c: any) => c.status === 'active').map((c: any) => ({ value: c.id, label: c.name })) },
        { name: 'tracking_number', label: 'Tracking', half: true }, { name: 'package_count', label: 'Packages', type: 'number', half: true }]}
      onSubmit={(v) => supplyChain.post('asn', v)} onDone={() => { setParams({}); void q.refetch(); void asn.refetch(); }} />}</>;
}

export function Routes() {
  const [page, setPage] = useState(1);
  const q = useS('routes', { page });
  const lk = useS('lookups');
  const ships = useS('shipments', { open: 1, direction: 'outbound' });
  const [add, setAdd] = useState(false);
  const stop = useAction((b: any) => supplyChain.post(`stops/${b.id}/${b.action}`), [SK], 'Stop updated');
  return <>{ST('Routes', 'Multi-stop routes with vehicle and driver. Distance is entered by the planner — no live routing or traffic service is connected.',
    <Button onClick={() => setAdd(true)}><Icon name="plus" size={16} />Plan route</Button>)}
    <Load q={q}>{() => <div className="stack">{q.data.results.length === 0 && <Card><p className="muted small">No routes yet.</p></Card>}
      {q.data.results.map((r: any) => <Card key={r.id} title={`${r.number} · ${fmtDate(r.date)} · ${r.origin}`} actions={<Status value={tone(r.status)} label={humanize(r.status)} />}>
        <p className="small muted">{r.vehicle ?? 'No vehicle'} · {r.driver || 'No driver'}{r.driverKind ? ` (${humanize(r.driverKind)})` : ''}{r.estimatedKm ? ` · ~${r.estimatedKm} km (planner estimate)` : ''}</p>
        <DataTable rows={r.stops} columns={[{ key: 's', label: '#', render: (s: any) => s.sequence }, { key: 'k', label: 'Stop', render: (s: any) => humanize(s.kind) },
          { key: 'a', label: 'Where', render: (s: any) => <span className="small">{s.shipment ? `${s.shipment} · ` : ''}{s.address}</span> },
          { key: 't', label: 'Status', render: (s: any) => <span className="small">{humanize(s.status)}{s.arrived ? ` · in ${fmtDateTime(s.arrived)}` : ''}</span> },
          { key: 'x', label: '', render: (s: any) => <span className="row" style={{ gap: 4 }}>{s.status === 'pending' && <Button size="sm" variant="ghost" onClick={() => stop.mutate({ id: s.id, action: 'arrive' })}>Arrived</Button>}
            {s.status === 'arrived' && <Button size="sm" variant="ghost" onClick={() => stop.mutate({ id: s.id, action: 'depart' })}>Departed</Button>}</span> }]} /></Card>)}
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></div>}</Load>
    {add && <FormDialog title="Plan a route" wide onClose={() => setAdd(false)} initial={{ driver_kind: 'employee' }}
      fields={[{ name: 'origin_id', label: 'Starts at', type: 'select', required: true, half: true, options: (lk.data?.nodes ?? []).map((n: any) => ({ value: n.id, label: n.code })) },
        { name: 'date', label: 'Date', type: 'date', half: true }, { name: 'vehicle_id', label: 'Vehicle', type: 'select', half: true, options: (lk.data?.vehicles ?? []).map((v: any) => ({ value: v.id, label: `${v.registration} · ${v.status}` })) },
        { name: 'carrier_id', label: 'Carrier', type: 'select', half: true, options: (lk.data?.carriers ?? []).filter((c: any) => c.status === 'active').map((c: any) => ({ value: c.id, label: c.name })) },
        { name: 'driver_kind', label: 'Driver is', type: 'select', half: true, options: [['employee', 'Click employee'], ['contractor', 'Contractor'], ['partner', 'Click partner'], ['carrier', 'Carrier worker']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'driver_name', label: 'Driver name', half: true }, { name: 'estimated_km', label: 'Estimated km', type: 'number', half: true },
        { name: 'shipment_ids', label: 'Shipments', type: 'multiselect', options: (ships.data?.results ?? []).map((s: any) => ({ value: s.id, label: `${s.number} → ${s.toName ?? s.to}` })) }]}
      onSubmit={(v) => supplyChain.post('routes', v)} onDone={() => void q.refetch()} />}</>;
}

export function Returns() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const q = useS('shipments', { direction: 'return', page });
  return <>{ST('Returns in transit', 'Return pickups and return shipments. Inspection and the restock / quarantine decision happen in Inventory; refunds are Finance\'s.')}
    <Load q={q}>{() => <Card flush><ShipmentTable rows={q.data.results} onRow={(s) => setParams({ open: s.id })} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card>}</Load>
    <p className="xs muted">Inspect received returns in <Link to="/inventory/returns">Inventory → Returns</Link>.</p>
    {params.get('open') && <ShipmentDrawer id={params.get('open')!} onClose={() => setParams({})} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Carriers() {
  const q = useS('carriers');
  const lk = useS('lookups');
  const [dlg, setDlg] = useState<any>(null);
  return <>{ST('Carriers, vehicles & rates', 'A carrier is not an employee, a partner or a supplier unless that relationship is explicit. New carriers are activated by approval.',
    <><Button variant="outline" onClick={() => setDlg({ kind: 'vehicle' })}>Add vehicle</Button><Button onClick={() => setDlg({ kind: 'carrier' })}><Icon name="plus" size={16} />Add carrier</Button></>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Carriers" flush><DataTable rows={q.data.results} empty="No carriers" columns={[
        { key: 'n', label: 'Carrier', render: (c: any) => <><strong>{c.name}</strong><div className="xs muted">{c.kindLabel}{c.supplier ? ` · supplier ${c.supplier}` : ''}</div></> },
        { key: 'm', label: 'Modes / areas', render: (c: any) => <span className="xs">{c.modes.join(', ')}<div className="muted">{c.areas.join(', ')}</div></span> },
        { key: 'r', label: 'Rate cards', render: (c: any) => <span className="xs">{c.rateCards.map((r: any) => `${r.name}: ${money(r.base)} + ${money(r.perPackage)}/pkg`).join('; ') || '—'}</span> },
        { key: 'i', label: 'Tracking', render: (c: any) => <span className="xs">{c.integration}</span> }, { key: 'o', label: 'Open', num: true, render: (c: any) => c.openShipments },
        { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={humanize(c.status)} /> },
        { key: 'a', label: '', render: (c: any) => <span className="row" style={{ gap: 4 }}><Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'rate', c })}>Rate card</Button>
          {c.supplier && <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'freight', c })}>Freight invoice</Button>}</span> }]} /></Card>
      <Card title="Vehicles" flush><DataTable rows={q.data.vehicles} empty="No vehicles" columns={[{ key: 'r', label: 'Registration', render: (v: any) => <span className="mono">{v.registration}</span> },
        { key: 'k', label: 'Type', render: (v: any) => `${v.kind}${v.cold ? ' · cold chain' : ''}` }, { key: 'o', label: 'Owner', render: (v: any) => PARTY[v.owner] },
        { key: 'c', label: 'Carrier', render: (v: any) => v.carrier ?? '—' }, { key: 'i', label: 'Insurance', render: (v: any) => fmtDate(v.insuranceExpiry) },
        { key: 's', label: 'Status', render: (v: any) => humanize(v.status) }]} /></Card></div>}</Load>
    {dlg?.kind === 'carrier' && <FormDialog title="Add carrier" onClose={() => setDlg(null)} initial={{ kind: 'company' }}
      intro={<p className="small muted">When Click buys the service, link the procurement supplier — contracts and bills go through Procurement and Finance.</p>}
      fields={[{ name: 'name', label: 'Name', required: true }, { name: 'kind', label: 'Type', type: 'select', half: true, options: [['company', 'Courier / transport company'], ['3pl', '3PL provider'],
        ['partner_network', 'Click partner network'], ['own_fleet', 'Click fleet'], ['supplier_delivery', 'Supplier-managed'], ['partner_delivery', 'Partner-managed']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'supplier_id', label: 'Procurement supplier', type: 'select', half: true, options: (lk.data?.suppliers ?? []).map((s: any) => ({ value: s.id, label: s.name })) },
        { name: 'modes', label: 'Modes', type: 'multiselect', options: (lk.data?.modes ?? []).map((m: any) => ({ value: m.code, label: m.name })) },
        { name: 'contact_name', label: 'Contact', half: true }, { name: 'contact_phone', label: 'Phone', half: true }, { name: 'insurance_expiry', label: 'Insurance expiry', type: 'date', half: true },
        { name: 'daily_capacity', label: 'Daily capacity', type: 'number', half: true }]} onSubmit={(v) => supplyChain.post('carriers', v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'vehicle' && <FormDialog title="Add vehicle" onClose={() => setDlg(null)} initial={{ owner_kind: 'click', kind: 'van' }}
      fields={[{ name: 'registration', label: 'Registration', required: true, half: true }, { name: 'kind', label: 'Type', type: 'select', half: true, options: (lk.data?.modes ?? []).map((m: any) => ({ value: m.code, label: m.name })) },
        { name: 'owner_kind', label: 'Owner', type: 'select', half: true, options: Object.entries(PARTY).map(([v, l]) => ({ value: v, label: l })) },
        { name: 'carrier_id', label: 'Carrier', type: 'select', half: true, options: (lk.data?.carriers ?? []).map((c: any) => ({ value: c.id, label: c.name })) },
        { name: 'capacity_kg', label: 'Capacity (kg)', type: 'number', half: true }, { name: 'capacity_packages', label: 'Capacity (packages)', type: 'number', half: true },
        { name: 'insurance_expiry', label: 'Insurance expiry', type: 'date', half: true }, { name: 'temperature_controlled', label: 'Temperature controlled', type: 'checkbox' }]}
      onSubmit={(v) => supplyChain.post('carriers', { ...v, kindOf: 'vehicle' })} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'rate' && <FormDialog title={`Rate card · ${dlg.c.name}`} onClose={() => setDlg(null)}
      fields={[{ name: 'name', label: 'Name', required: true, half: true }, { name: 'zone', label: 'Zone (blank = any)', half: true }, { name: 'base', label: 'Base', type: 'number', half: true },
        { name: 'per_km', label: 'Per km', type: 'number', half: true }, { name: 'per_kg', label: 'Per kg', type: 'number', half: true }, { name: 'per_package', label: 'Per package', type: 'number', half: true },
        { name: 'minimum', label: 'Minimum', type: 'number', half: true }, { name: 'fuel_surcharge_pct', label: 'Fuel surcharge %', type: 'number', half: true }]}
      onSubmit={(v) => supplyChain.post(`carriers/${dlg.c.id}/rate-card`, v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'freight' && <FreightDialog carrier={dlg.c} onClose={() => setDlg(null)} />}</>;
}

function FreightDialog({ carrier, onClose }: { carrier: any; onClose: () => void }) {
  const ships = useS('shipments', { carrier: carrier.id });
  return <FormDialog title={`Freight invoice · ${carrier.name}`} onClose={onClose} submitLabel="Check & send for approval"
    intro={<p className="small muted">Compared with the recorded costs of the chosen shipments; once approved it becomes a draft vendor bill in Finance.</p>}
    fields={[{ name: 'invoice_number', label: 'Carrier invoice number', required: true, half: true }, { name: 'amount', label: 'Amount', type: 'number', required: true, half: true },
      { name: 'shipment_ids', label: 'Shipments covered', type: 'multiselect', options: (ships.data?.results ?? []).map((s: any) => ({ value: s.id, label: s.number })) }]}
    onSubmit={(v) => supplyChain.post(`carriers/${carrier.id}/freight-invoice`, v)} onDone={onClose} />;
}

export function Cost() {
  const q = useS('cost');
  return <>{ST('Logistics cost & freight', 'Operational cost data by type and carrier. Finance owns accounting; approved carrier invoices become vendor bills.',
    <DownloadButton api={supplyChain} path="cost" filename="logistics-cost.csv" />)}
    <Load q={q}>{() => <div className="stack">
      <Alert tone="info">{q.data.note}</Alert>
      <div className="grid grid--2">
        <Card title="By type (Click-borne)" flush><DataTable rows={q.data.byKind.map((r: any) => ({ ...r, id: r.kind }))} empty="No costs" columns={[{ key: 'k', label: 'Type', render: (r: any) => humanize(r.kind) },
          { key: 't', label: 'Total', num: true, render: (r: any) => money(r.total) }]} /></Card>
        <Card title="By carrier" flush><DataTable rows={q.data.byCarrier.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No costs" columns={[{ key: 'c', label: 'Carrier', render: (r: any) => r.carrier },
          { key: 't', label: 'Total', num: true, render: (r: any) => money(r.total) }]} /></Card></div>
      <Card title="Cost lines" flush><DataTable rows={q.data.results} empty="No costs recorded" columns={[{ key: 's', label: 'Shipment', render: (c: any) => c.shipment ?? '—' },
        { key: 'k', label: 'Type', render: (c: any) => c.kind }, { key: 'a', label: 'Amount', num: true, render: (c: any) => money(c.amount) },
        { key: 'b', label: 'Basis / paid by', render: (c: any) => <span className="xs">{c.basis} · {PARTY[c.bearer]}</span> }, { key: 'f', label: 'Finance bill', render: (c: any) => c.bill ?? '—' }]} /></Card>
    </div>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Planning() {
  const [h, setH] = useState(30);
  const q = useS('plan', { horizon: h });
  const save = useAction(() => supplyChain.post('plan', { horizon: h }), [SK], 'Plan saved');
  return <>{ST('Demand & supply plan', 'Actual demand vs estimate, current stock, inbound and safety stock → supply gap and the recommended source. Recommendations only.',
    <span className="row"><select className="field__input" aria-label="Horizon" value={h} onChange={(e) => setH(Number(e.target.value))}>{[14, 30, 60, 90].map((d) => <option key={d} value={d}>{d} days</option>)}</select>
      <Button variant="outline" onClick={() => save.mutate(undefined)}>Save plan</Button></span>)}
    <Load q={q}>{() => <div className="stack">
      <Alert tone="info">{q.data.method}</Alert>
      <Card flush><DataTable rows={q.data.lines.map((l: any, i: number) => ({ ...l, id: String(i) }))} empty="No reorder rules yet — set them on Inventory items." columns={[
        { key: 's', label: 'Item / warehouse', render: (l: any) => <><span className="mono">{l.sku}</span> · {l.warehouse}<div className="xs muted">{l.name}</div></> },
        { key: 'a', label: 'Actual / day', num: true, render: (l: any) => l.actualDaily }, { key: 'f', label: 'Forecast (est.)', num: true, render: (l: any) => l.forecastUnits },
        { key: 'v', label: 'Available', num: true, render: (l: any) => l.available }, { key: 'i', label: 'Inbound', num: true, render: (l: any) => l.inbound },
        { key: 'ss', label: 'Safety', num: true, render: (l: any) => l.safetyStock }, { key: 'g', label: 'Gap', num: true, render: (l: any) => <strong>{l.gap}</strong> },
        { key: 'r', label: 'Recommended source', render: (l: any) => (l.source ? <span className="small">{humanize(l.source)} · {l.sourceDetail}</span> : '—') }]} /></Card>
      <p className="small">Act on recommendations in <Link to="/inventory/replenishment">Inventory → Replenishment</Link> (purchase request or transfer, with approvals).</p>
      {q.data.history.length > 0 && <Card title="Saved plans"><ul className="small">{q.data.history.map((p: any) => <li key={p.number}>{p.number} · {fmtDateTime(p.at)} · {p.horizon} days · {p.lines} lines</li>)}</ul></Card>}
    </div>}</Load></>;
}

export function Scenarios() {
  const q = useS('scenarios');
  const lk = useS('lookups');
  const [kind, setKind] = useState('');
  return <>{ST('Scenario planning', 'What-if simulations on current data. Every result is labelled a simulation — not a forecast commitment.')}
    <div className="row row--wrap">{[['demand_change', 'Demand changes'], ['supplier_unavailable', 'Supplier unavailable'], ['warehouse_capacity', 'Warehouse capacity'], ['cost_change', 'Delivery cost changes'],
      ['carrier_failure', 'Carrier fails']].map(([v, l]) => <Button key={v} variant="outline" onClick={() => setKind(v!)}>{l}</Button>)}</div>
    <Load q={q}>{() => <div className="stack">{q.data.results.map((s: any) => <Card key={s.id} title={`${s.number} · ${s.kind}`} actions={<span className="flag">simulation</span>}>
      <p className="small"><strong>{s.result.summary}</strong></p>
      {s.result.actions && <ul className="small">{s.result.actions.map((a: string) => <li key={a}>{a}</li>)}</ul>}
      {s.result.shortages?.length > 0 && <p className="xs muted">Short: {s.result.shortages.map((x: any) => `${x.sku}@${x.warehouse} (${x.shortage})`).join(', ')}</p>}
      {s.result.alternatives && <p className="xs muted">Alternatives: {JSON.stringify(s.result.alternatives).slice(0, 300)}</p>}</Card>)}
      {q.data.results.length === 0 && <Card><p className="muted small">No scenarios run yet.</p></Card>}</div>}</Load>
    {kind && <FormDialog title={`Simulate: ${humanize(kind)}`} onClose={() => setKind('')} submitLabel="Run simulation"
      fields={kind === 'demand_change' || kind === 'cost_change' ? [{ name: 'percent', label: 'Change %', type: 'number', required: true }]
        : kind === 'supplier_unavailable' ? [{ name: 'supplier_id', label: 'Supplier', type: 'select', required: true, options: (lk.data?.suppliers ?? []).map((s: any) => ({ value: s.id, label: s.name })) }]
          : kind === 'carrier_failure' ? [{ name: 'carrier_id', label: 'Carrier', type: 'select', required: true, options: (lk.data?.carriers ?? []).map((c: any) => ({ value: c.id, label: c.name })) }]
            : [{ name: 'warehouse_id', label: 'Warehouse node id', required: true }, { name: 'percent', label: 'Capacity %', type: 'number' }]}
      onSubmit={(v: any) => supplyChain.post('scenarios', { kind, inputs: { percent: v.percent, supplier_id: v.supplierId, carrier_id: v.carrierId, warehouse_id: v.warehouseId } })}
      onDone={() => void q.refetch()} />}</>;
}

export function Risk() {
  const q = useS('risks');
  const detect = useAction(() => supplyChain.post('risks', { detect: true }), [SK], 'Risk checks run');
  const [add, setAdd] = useState(false);
  const [edit, setEdit] = useState<any>(null);
  return <>{ST('Supply chain risk', 'Probability × impact, owner, mitigation and status. Detected risks are suggestions to review.',
    <><Button variant="outline" onClick={() => detect.mutate(undefined)}>Detect risks</Button><Button onClick={() => setAdd(true)}><Icon name="plus" size={16} />Add risk</Button></>)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No open risks" onRow={(r: any) => setEdit(r)} columns={[
      { key: 't', label: 'Risk', render: (r: any) => <><strong className="small">{r.title}</strong>{r.detected && <span className="flag" style={{ marginLeft: 6 }}>detected</span>}<div className="xs muted">{r.number} · {humanize(r.category)}</div></> },
      { key: 's', label: 'Score', render: (r: any) => <><span className={`sev sev--${r.severity === 'critical' ? 'high' : r.severity}`} /> {r.score} ({r.probability}×{r.impact})</> },
      { key: 'o', label: 'Owner', render: (r: any) => r.owner ?? '—' }, { key: 'm', label: 'Mitigation', render: (r: any) => <span className="xs">{r.mitigation || '—'}</span> },
      { key: 'st', label: 'Status', render: (r: any) => humanize(r.status) }]} /></Card>}</Load>
    {add && <FormDialog title="Add risk" onClose={() => setAdd(false)} initial={{ probability: 3, impact: 3, category: 'other' }}
      fields={[{ name: 'title', label: 'Risk', required: true }, { name: 'category', label: 'Category', type: 'select', half: true, options: ['supplier_concentration', 'single_source', 'long_lead_time', 'transport_dependency',
        'warehouse_capacity', 'stockout', 'weather', 'external', 'carrier_dependency', 'demand_volatility', 'quality', 'inventory_aging', 'compliance', 'other'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'probability', label: 'Probability (1–5)', type: 'number', half: true }, { name: 'impact', label: 'Impact (1–5)', type: 'number', half: true },
        { name: 'description', label: 'Description', type: 'textarea' }, { name: 'mitigation', label: 'Mitigation', type: 'textarea' }]}
      onSubmit={(v) => supplyChain.post('risks', v)} onDone={() => void q.refetch()} />}
    {edit && <FormDialog title={`${edit.number} · ${edit.title}`} onClose={() => setEdit(null)} initial={{ status: edit.status, mitigation: edit.mitigation, probability: edit.probability, impact: edit.impact }}
      fields={[{ name: 'status', label: 'Status', type: 'select', half: true, options: ['open', 'mitigating', 'accepted', 'closed'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'probability', label: 'Probability', type: 'number', half: true }, { name: 'impact', label: 'Impact', type: 'number', half: true }, { name: 'mitigation', label: 'Mitigation', type: 'textarea' }]}
      onSubmit={(v) => supplyChain.patch(`risks/${edit.id}`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Exceptions() {
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState('active');
  const [page, setPage] = useState(1);
  const q = useS('exceptions', { status, kind: params.get('kind') || undefined, page });
  const run = useAction(() => supplyChain.post('exceptions'), [SK], 'Sync and checks run');
  const [act, setAct] = useState<any>(null);
  return <>{ST('Alerts & exceptions', 'Supplier late, delays, failed deliveries, missing tracking, damage, temperature, SLA breaches. Each has an owner and a resolution; responsibility is set from evidence.',
    <Button variant="outline" loading={run.isPending} onClick={() => run.mutate(undefined)}>Sync & run checks</Button>)}
    <Card flush><div className="toolbar"><select className="field__input" aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
      {['active', 'resolved', 'dismissed', 'all'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      {params.get('kind') && <Button variant="ghost" size="sm" onClick={() => setParams({})}>Clear filter: {humanize(params.get('kind')!)}</Button>}</div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} empty="No exceptions" columns={[
        { key: 'k', label: 'Exception', render: (x: any) => <><span className={`sev sev--${x.severity === 'critical' ? 'high' : x.severity}`} /> <strong className="small">{x.kindLabel}</strong><div className="xs muted mono">{x.number}{x.shipment ? ` · ${x.shipment}` : ''}</div></> },
        { key: 'd', label: 'Detail', render: (x: any) => <span className="small">{x.description}{x.resolution ? <div className="xs">Resolution: {x.resolution}</div> : null}</span> },
        { key: 'r', label: 'Responsible', render: (x: any) => <span className="xs">{x.responsible}</span> }, { key: 'o', label: 'Owner / due', render: (x: any) => <span className="xs">{x.owner ?? '—'}<div>{x.due ? fmtDateTime(x.due) : ''}</div></span> },
        { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> },
        { key: 'a', label: '', render: (x: any) => ['open', 'in_progress'].includes(x.status) && <Button size="sm" variant="ghost" onClick={() => setAct(x)}>Work on it</Button> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {act && <FormDialog title={`${act.number} · ${act.kindLabel}`} onClose={() => setAct(null)} submitLabel="Save"
      fields={[{ name: 'assign', label: 'Assign to me', type: 'checkbox' }, { name: 'note', label: 'Note', type: 'textarea' },
        { name: 'responsible_party', label: 'Responsible (from evidence)', type: 'select', options: ['click', 'partner', 'carrier', 'warehouse', 'supplier', 'customer', 'external', 'unknown'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'resolve', label: 'Resolve now', type: 'checkbox' }, { name: 'resolution', label: 'Resolution', type: 'textarea' }, { name: 'dismiss', label: 'Not an issue (dismiss)', type: 'checkbox' }]}
      onSubmit={(v) => supplyChain.post(`exceptions/${act.id}`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Analytics() {
  const [days, setDays] = useState(30);
  const q = useS('analytics', { days });
  const pct = (v: any) => (v === null || v === undefined ? '—' : `${v}%`);
  return <>{ST('KPIs & analytics', 'Every KPI has a defined formula (below). No figure is shown without data behind it.',
    <span className="row"><select className="field__input" aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}</select>
      <DownloadButton api={supplyChain} path="analytics" query={{ days }} filename="carrier-performance.csv" /></span>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Kpis items={[{ label: 'Shipments', value: d.shipments }, { label: 'On-time delivery', value: pct(d.onTimePct) }, { label: 'OTIF', value: pct(d.otifPct) },
        { label: 'First-attempt success', value: pct(d.firstAttemptPct) }, { label: 'Failed delivery rate', value: pct(d.failedDeliveryPct) }, { label: 'Supplier on-time', value: pct(d.supplierOnTimePct) },
        { label: 'Supplier fill rate', value: pct(d.supplierFillPct) }, { label: 'Avg delivery time', value: d.avgDeliveryHours !== null ? `${d.avgDeliveryHours} h` : '—' },
        { label: 'ETA variance', value: d.etaVarianceMin !== null ? `${d.etaVarianceMin} min` : '—' }, { label: 'SLA breach rate', value: pct(d.slaBreachPct) },
        { label: 'Cost per shipment', value: money(d.costPerShipment) }, { label: 'Return rate', value: pct(d.returnRatePct) }, { label: 'Perfect order', value: pct(d.perfectOrderPct) }]} />
      <div className="grid grid--2">
        <Card title="Carrier performance" flush><DataTable rows={d.byCarrier.map((c: any) => ({ ...c, id: c.carrier }))} empty="No carrier shipments" columns={[{ key: 'c', label: 'Carrier', render: (c: any) => c.carrier },
          { key: 's', label: 'Shipments', num: true, render: (c: any) => c.shipments }, { key: 'o', label: 'On time', num: true, render: (c: any) => pct(c.onTimePct) },
          { key: 'f', label: 'Failed', num: true, render: (c: any) => c.failed }, { key: 'k', label: 'Cost', num: true, render: (c: any) => money(c.cost) }]} /></Card>
        <Card title="Failed delivery reasons" flush><DataTable rows={d.failureReasons.map((r: any) => ({ ...r, id: r.failureReason }))} empty="No failed deliveries" columns={[
          { key: 'r', label: 'Reason', render: (r: any) => humanize(r.failureReason) }, { key: 'n', label: 'Count', num: true, render: (r: any) => r.n }]} /></Card></div>
      <Card title="Delay responsibility (set from evidence)" flush><DataTable rows={d.responsibility.map((r: any) => ({ ...r, id: r.responsibleParty }))} empty="Nothing attributed yet" columns={[
        { key: 'p', label: 'Party', render: (r: any) => humanize(r.responsibleParty) }, { key: 'n', label: 'Shipments', num: true, render: (r: any) => r.n }]} /></Card>
      <Card title="Definitions"><pre className="xs" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{d.definitions}</pre></Card></div>; }}</Load></>;
}

export function Settings() {
  const q = useS('settings');
  const lk = useS('lookups');
  const [tab, setTab] = useState<'policy' | 'levels' | 'modes'>('policy');
  const [dlg, setDlg] = useState('');
  return <>{ST('Logistics settings', 'Policy values, service levels, transport modes and failure reasons. Every change is audited.')}
    <Tabs value={tab} onChange={setTab} items={[{ value: 'policy', label: 'Policy' }, { value: 'levels', label: 'Service levels' }, { value: 'modes', label: 'Transport modes' }]} />
    <Load q={q}>{() => { const d = q.data; return <>
      {tab === 'policy' && <Card title="Policy" actions={<Button size="sm" onClick={() => setDlg('policy')}>Edit</Button>}><dl className="kv">{Object.entries(d.policy).map(([k, v]: any) =>
        <div key={k} style={{ display: 'contents' }}><dt>{humanize(k.replace(/([A-Z])/g, '_$1').toLowerCase())}</dt><dd>{typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v)}</dd></div>)}</dl></Card>}
      {tab === 'levels' && <Card title="Service levels" actions={<Button size="sm" onClick={() => setDlg('level')}>Add</Button>} flush><DataTable rows={d.serviceLevels} columns={[
        { key: 'n', label: 'Service level', render: (s: any) => <>{s.name}<div className="xs muted mono">{s.code}</div></> }, { key: 'd', label: 'Direction', render: (s: any) => humanize(s.direction) },
        { key: 'p', label: 'Pickup / delivery', render: (s: any) => `${s.pickupHours} h / ${s.deliveryHours} h` }, { key: 'pr', label: 'Proof', render: (s: any) => s.proof.join(', ') || '—' },
        { key: 'c', label: 'Carrier', render: (s: any) => s.carrier }]} /></Card>}
      {tab === 'modes' && <Card title="Transport modes" actions={<Button size="sm" onClick={() => setDlg('mode')}>Add</Button>} flush><DataTable rows={d.modes.map((m: any) => ({ ...m, id: m.code }))} columns={[
        { key: 'c', label: 'Code', render: (m: any) => m.code }, { key: 'n', label: 'Name', render: (m: any) => m.name }, { key: 'k', label: 'Max kg', num: true, render: (m: any) => m.maxKg ?? '—' }]} /></Card>}
      {dlg === 'policy' && <FormDialog title="Logistics policy" onClose={() => setDlg('')} initial={Object.fromEntries(Object.entries(d.policy).map(([k, v]) => [k.replace(/([A-Z])/g, '_$1').toLowerCase(), v]))}
        fields={[{ name: 'default_delivery_hours', label: 'Default delivery promise (h)', type: 'number', half: true }, { name: 'max_attempts', label: 'Max delivery attempts', type: 'number', half: true },
          { name: 'otp_above_value', label: 'OTP / signature above value', type: 'number', half: true }, { name: 'reattempt_cost_approval', label: 'Reattempt cost needs approval above', type: 'number', half: true },
          { name: 'eta_slip_minutes', label: 'ETA slip alert (min)', type: 'number', half: true }, { name: 'tracking_silence_hours', label: 'No-tracking alert (h)', type: 'number', half: true },
          { name: 'inbound_grace_days', label: 'Supplier late after (days)', type: 'number', half: true }]} onSubmit={(v) => supplyChain.patch('settings', v)} onDone={() => void q.refetch()} />}
      {dlg === 'level' && <FormDialog title="Service level" onClose={() => setDlg('')} initial={{ direction: 'outbound' }}
        fields={[{ name: 'code', label: 'Code', required: true, half: true }, { name: 'name', label: 'Name', required: true, half: true },
          { name: 'direction', label: 'Direction', type: 'select', half: true, options: ['outbound', 'inbound', 'transfer', 'return'].map((x) => ({ value: x, label: humanize(x) })) },
          { name: 'carrier_id', label: 'Carrier (blank = any)', type: 'select', half: true, options: (lk.data?.carriers ?? []).map((c: any) => ({ value: c.id, label: c.name })) },
          { name: 'pickup_hours', label: 'Pickup within (h)', type: 'number', half: true }, { name: 'delivery_hours', label: 'Deliver within (h)', type: 'number', half: true },
          { name: 'proof_required', label: 'Proof required', type: 'multiselect', options: ['otp', 'signature', 'photo'].map((x) => ({ value: x, label: humanize(x) })) }]}
        onSubmit={(v) => supplyChain.post('settings', { ...v, kind: 'service_level' })} onDone={() => void q.refetch()} />}
      {dlg === 'mode' && <FormDialog title="Transport mode" onClose={() => setDlg('')} fields={[{ name: 'code', label: 'Code', required: true, half: true }, { name: 'name', label: 'Name', required: true, half: true },
        { name: 'max_weight_kg', label: 'Max kg', type: 'number' }]} onSubmit={(v) => supplyChain.post('settings', { ...v, kind: 'mode' })} onDone={() => void q.refetch()} />}</>; }}</Load></>;
}
