/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 7 — Supply Chain & Logistics: command center, control tower, network, shipments, last mile, mobile delivery. */
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { supplyChain } from '../../lib/api';
import { fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status } from '../../components/ui';

export const SK = ['os', 'supply-chain'];
export const ST = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Supply Chain & Logistics" root="/supply-chain" title={title} desc={desc} actions={actions} />;
export function useS<T = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<T>({ queryKey: [...SK, path, query], queryFn: () => supplyChain.get<T>(path, query), enabled });
}
export function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
export const tone = (s: string) => (['delivered', 'active', 'completed', 'resolved', 'closed', 'available'].includes(s) ? 'approved'
  : ['failed', 'lost', 'damaged', 'exception', 'cancelled', 'critical', 'suspended', 'inactive'].includes(s) ? 'rejected' : 'pending');
export const PARTY: Record<string, string> = { click: 'Click', partner: 'Partner', supplier: 'Supplier', carrier: 'Carrier / 3PL', customer: 'Customer', third_party: 'Third party' };
export const when = (v: any, est?: boolean) => (v ? <>{fmtDateTime(v)}{est && <span className="flag" style={{ marginLeft: 4 }}>estimate</span>}</> : '—');

export function SupplyChainLayout() { return <ModuleShell api={supplyChain} label="Supply Chain & Logistics" root="/supply-chain" icon="parcel" />; }

export function SupplyChainHome() {
  const q = useS('home');
  return <>{ST('Supply Chain & Logistics', 'What is coming in, what is going out, what is late and who is moving it. Click is never assumed to own the goods or to be the carrier.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Card title="Supply chain pulse"><Kpis items={d.pulse.map((p: any) => ({ label: p.label, value: p.value, to: p.path,
        tone: ['late', 'failed', 'critical', 'supplier_late'].includes(p.key) && p.value > 0 ? 'alert' as const : undefined }))} /></Card>
      {d.kpis && <Card title="Last 30 days" actions={<Link to="/supply-chain/analytics">All KPIs</Link>}><Kpis items={[
        { label: 'On-time delivery', value: d.kpis.onTimePct !== null ? `${d.kpis.onTimePct}%` : '—' }, { label: 'OTIF', value: d.kpis.otifPct !== null ? `${d.kpis.otifPct}%` : '—' },
        { label: 'First-attempt success', value: d.kpis.firstAttemptPct !== null ? `${d.kpis.firstAttemptPct}%` : '—' },
        { label: 'Supplier on-time', value: d.kpis.supplierOnTimePct !== null ? `${d.kpis.supplierOnTimePct}%` : '—' },
        { label: 'Cost per shipment', value: money(d.kpis.costPerShipment) }]} /></Card>}
      {d.risks.length > 0 && <Card title="Risk watch" actions={<Link to="/supply-chain/risk">Risk register</Link>} flush><ul className="list">{d.risks.map((r: any) =>
        <li key={r.number} className="list-row"><span className={`sev sev--${r.severity === 'critical' ? 'high' : r.severity}`} /><span className="grow small">{r.title}</span><span className="chip">{r.score}</span></li>)}</ul></Card>}
    </div>; }}</Load></>;
}

export function ControlTower() {
  const q = useS('control-tower');
  return <>{ST('Control tower', 'Visibility → exceptions → action. Positions come only from recorded tracking events and scans.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Alert tone="info">{d.note}</Alert>
      <div className="grid grid--3">
        <Card title={`Open shipments (${d.open})`}><dl className="kv">{Object.entries(d.byStatus).map(([k, v]: any) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{v}</dd></div>)}</dl></Card>
        <Card title="By region"><dl className="kv">{Object.entries(d.byRegion).map(([k, v]: any) => <div key={k} style={{ display: 'contents' }}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></Card>
        <Card title="Open exceptions" flush><ul className="list">{d.exceptions.map((x: any, i: number) => <li key={i}><Link className="list-row" to={`/supply-chain/exceptions?kind=${x.kind}`}>
          <span className={`sev sev--${x.severity === 'critical' ? 'high' : x.severity}`} /><span className="grow small">{humanize(x.kind)}</span><span className="chip">{x.n}</span></Link></li>)}</ul></Card>
      </div>
      <Card title="Late (past promise)" flush><TowerRows rows={d.late} /></Card>
      <Card title="At risk (due within 4 h or ETA after promise)" flush><TowerRows rows={d.atRisk} /></Card>
    </div>; }}</Load></>;
}

function TowerRows({ rows }: { rows: any[] }) {
  return <DataTable rows={rows} empty="Nothing here" columns={[
    { key: 'n', label: 'Shipment', render: (s: any) => <Link to={`/supply-chain/shipments?open=${s.id}`} className="mono">{s.number}</Link> },
    { key: 'r', label: 'Route', render: (s: any) => <span className="small">{s.from} → {s.to}</span> }, { key: 'c', label: 'Carrier', render: (s: any) => s.carrier ?? '—' },
    { key: 'p', label: 'Promised', render: (s: any) => when(s.promised) }, { key: 'e', label: 'ETA', render: (s: any) => when(s.eta, s.etaIsEstimate) },
    { key: 's', label: 'Status', render: (s: any) => <Status value={tone(s.status)} label={s.statusLabel} /> }]} />;
}

export function Network() {
  const q = useS('network');
  const lk = useS('lookups');
  const [add, setAdd] = useState(false);
  return <>{ST('Network', 'Every place goods start, stop or end. Warehouses come from Inventory and are referenced, never copied; owner and operator are explicit.',
    <Button onClick={() => setAdd(true)}><Icon name="plus" size={16} />Add node</Button>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Nodes" flush><DataTable rows={q.data.nodes} columns={[
        { key: 'n', label: 'Node', render: (n: any) => <><strong>{n.name}</strong><div className="xs muted mono">{n.code} · {n.kindLabel}</div></> },
        { key: 'o', label: 'Owner / operator', render: (n: any) => <span className="small">{PARTY[n.owner]} / {PARTY[n.operator]}{n.operatorName ? ` (${n.operatorName})` : ''}</span> },
        { key: 'r', label: 'Linked record', render: (n: any) => <span className="xs">{n.warehouse ? `Warehouse ${n.warehouse}` : n.supplier ? `Supplier ${n.supplier}` : '—'}</span> },
        { key: 'c', label: 'City', render: (n: any) => n.city }, { key: 'cap', label: 'Capacity / day', num: true, render: (n: any) => n.capacity ?? '—' }]} /></Card>
      <Card title="Active lanes" flush><DataTable rows={q.data.lanes.map((l: any, i: number) => ({ ...l, id: String(i) }))} empty="No open shipments" columns={[
        { key: 'f', label: 'From', render: (l: any) => l.from }, { key: 't', label: 'To', render: (l: any) => l.to }, { key: 'd', label: 'Direction', render: (l: any) => humanize(l.direction) },
        { key: 'p', label: 'Packages', num: true, render: (l: any) => l.packages }]} /></Card></div>}</Load>
    {add && <FormDialog title="Add network node" onClose={() => setAdd(false)} initial={{ kind: 'hub', owner_kind: 'click', operator_kind: 'click' }}
      fields={[{ name: 'name', label: 'Name', required: true }, { name: 'kind', label: 'Type', type: 'select', half: true, options: ['supplier', 'manufacturer', 'fulfillment', 'dark_store', 'store',
        'partner', '3pl', 'cross_dock', 'hub', 'customer_zone'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'supplier_id', label: 'Supplier (if a supplier site)', type: 'select', half: true, options: (lk.data?.suppliers ?? []).map((s: any) => ({ value: s.id, label: s.name })) },
        { name: 'owner_kind', label: 'Owner', type: 'select', half: true, options: Object.entries(PARTY).map(([v, l]) => ({ value: v, label: l })) },
        { name: 'operator_kind', label: 'Operator', type: 'select', half: true, options: Object.entries(PARTY).map(([v, l]) => ({ value: v, label: l })) },
        { name: 'operator_name', label: 'Operator name (if not Click)', half: true }, { name: 'city', label: 'City', half: true }, { name: 'address', label: 'Address' },
        { name: 'capacity_per_day', label: 'Capacity / day', type: 'number', half: true }]}
      onSubmit={(v) => supplyChain.post('network', v)} onDone={() => void q.refetch()} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function ShipmentTable({ rows, onRow }: { rows: any[]; onRow: (s: any) => void }) {
  return <DataTable rows={rows} onRow={onRow} empty="No shipments" columns={[
    { key: 'n', label: 'Shipment', render: (s: any) => <><strong className="mono">{s.number}</strong>{s.late && <span className="flag flag--overdue" style={{ marginLeft: 6 }}>late</span>}
      <div className="xs muted">{s.directionLabel}{s.reference ? ` · ${s.reference}` : ''}</div></> },
    { key: 'r', label: 'From → to', render: (s: any) => <span className="small">{s.from} → {s.to ?? s.toName}</span> },
    { key: 'o', label: 'Goods owner / mover', render: (s: any) => <span className="xs">{PARTY[s.ownerKind]}: {s.owner}<div className="muted">moved by {PARTY[s.operatorKind]}{s.carrier ? ` · ${s.carrier}` : ''}</div></span> },
    { key: 'p', label: 'Promised / ETA', render: (s: any) => <span className="xs">{when(s.promised)}<div>{s.eta ? when(s.eta, s.etaIsEstimate) : ''}</div></span> },
    { key: 's', label: 'Status', render: (s: any) => <Status value={tone(s.status)} label={s.statusLabel} /> }]} />;
}

export function Shipments() {
  const [params, setParams] = useSearchParams();
  const lk = useS('lookups');
  const [f, setF] = useState({ q: '', direction: params.get('direction') ?? '', status: params.get('status') ?? '', page: 1 });
  const query = { q: f.q || undefined, direction: f.direction || undefined, status: f.status || undefined, page: f.page };
  const q = useS('shipments', query);
  const open = params.get('open');
  return <>{ST('Shipments', 'Every movement with its source, destination, goods owner, operator, carrier and promise. Status changes follow the allowed flow only.',
    <><DownloadButton api={supplyChain} path="shipments" query={query} filename="shipments.csv" /><Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New shipment</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="SHP-, tracking, PO or order" aria-label="Search shipments" /></div>
      <select className="field__input" aria-label="Direction" value={f.direction} onChange={(e) => setF({ ...f, direction: e.target.value, page: 1 })}><option value="">All directions</option>
        {['inbound', 'outbound', 'transfer', 'return', 'cross_dock'].map((d) => <option key={d} value={d}>{humanize(d)}</option>)}</select>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">All statuses</option>
        {(lk.data?.statuses ?? []).map((s: any) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>
      <Load q={q}>{() => <><ShipmentTable rows={q.data.results} onRow={(s) => setParams({ open: s.id })} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {open && <ShipmentDrawer id={open} onClose={() => setParams({})} />}
    {params.get('new') === '1' && <FormDialog title="New shipment" wide onClose={() => setParams({})} submitLabel="Create" initial={{ direction: 'outbound', goods_owner_kind: '', operator_kind: 'click', package_count: 1 }}
      intro={<p className="small muted">Say who owns the goods and who moves them — Click is never assumed to be either.</p>}
      fields={[{ name: 'direction', label: 'Direction', type: 'select', half: true, options: ['outbound', 'inbound', 'transfer', 'return', 'cross_dock'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'source_id', label: 'From', type: 'select', required: true, half: true, options: (lk.data?.nodes ?? []).map((n: any) => ({ value: n.id, label: `${n.code} · ${n.name}` })) },
        { name: 'destination_id', label: 'To (node)', type: 'select', half: true, options: (lk.data?.nodes ?? []).map((n: any) => ({ value: n.id, label: `${n.code} · ${n.name}` })) },
        { name: 'destination_text', label: '…or address', half: true },
        { name: 'goods_owner_kind', label: 'Goods owner', type: 'select', required: true, half: true, options: Object.entries(PARTY).map(([v, l]) => ({ value: v, label: l })) },
        { name: 'goods_owner_name', label: 'Owner name', half: true },
        { name: 'operator_kind', label: 'Moved by', type: 'select', half: true, options: Object.entries(PARTY).map(([v, l]) => ({ value: v, label: l })) },
        { name: 'carrier_id', label: 'Carrier', type: 'select', half: true, options: (lk.data?.carriers ?? []).filter((c: any) => c.status === 'active').map((c: any) => ({ value: c.id, label: c.name })) },
        { name: 'service_level_id', label: 'Service level', type: 'select', half: true, options: (lk.data?.serviceLevels ?? []).map((s: any) => ({ value: s.id, label: s.name })) },
        { name: 'package_count', label: 'Packages', type: 'number', half: true }, { name: 'weight_kg', label: 'Weight (kg)', type: 'number', half: true },
        { name: 'declared_value', label: 'Declared value', type: 'number', half: true }, { name: 'description', label: 'Contents', required: true }, { name: 'quantity', label: 'Quantity', type: 'number', half: true }]}
      onSubmit={(v: any) => supplyChain.post('shipments', { ...v, lines: [{ description: v.description, quantity: v.quantity || 1 }] })} onDone={(r: any) => setParams({ open: r.id })} />}</>;
}

export function ShipmentDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useS(`shipments/${id}`);
  const lk = useS('lookups');
  const [dlg, setDlg] = useState('');
  const [otp, setOtp] = useState<string | null>(null);
  const issue = useAction(() => supplyChain.post(`shipments/${id}/otp`).then((r: any) => { setOtp(r.code ?? 'sent to the customer'); return r; }), [SK], 'Delivery code issued');
  const d = q.data;
  return <Dialog title={d ? `${d.number} · ${d.directionLabel}` : 'Shipment'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} />{d.late && <span className="flag flag--overdue">past promise</span>}
      <span className="small muted">{d.fromName} → {d.toName}{d.reference ? ` · ${d.reference}` : ''}</span></div>
    <dl className="kv"><dt>Goods owner</dt><dd>{PARTY[d.ownerKind]}: {d.owner}</dd><dt>Moved by</dt><dd>{PARTY[d.operatorKind]}{d.carrier ? ` · ${d.carrier}` : ''}{d.driver ? ` · ${d.driver}` : ''}</dd>
      <dt>Service level</dt><dd>{d.serviceLevel ?? '—'}</dd><dt>Promised</dt><dd>{when(d.promised)}</dd><dt>ETA</dt><dd>{when(d.eta, d.etaIsEstimate)}</dd>
      <dt>Packages / weight</dt><dd>{d.packages} · {d.weightKg ? `${d.weightKg} kg` : '—'}</dd><dt>Tracking</dt><dd className="mono">{d.tracking || '—'}</dd>
      {d.costEstimate !== null && <><dt>Cost estimate</dt><dd>{money(d.costEstimate)}</dd></>}<dt>Responsible (delays)</dt><dd>{d.responsible ? humanize(d.responsible) : 'Not determined'}</dd></dl>
    {otp && <Alert tone="success">Delivery code: <strong className="mono">{otp}</strong> — give it to the recipient only.</Alert>}
    <div className="row row--wrap">
      {d.nextStatuses.filter((s: string) => !['delivered', 'failed'].includes(s) || !['outbound', 'return'].includes(d.direction)).length > 0 && <Button variant="outline" onClick={() => setDlg('status')}>Update status</Button>}
      {d.status === 'out_for_delivery' && <><Button variant="outline" onClick={() => issue.mutate(undefined)}>Issue delivery code</Button><Button onClick={() => setDlg('attempt')}>Record delivery attempt</Button></>}
      {d.status === 'failed' && <Button onClick={() => setDlg('reattempt')}>Reattempt</Button>}
      <Button variant="ghost" onClick={() => setDlg('eta')}>Change ETA</Button><Button variant="ghost" onClick={() => setDlg('cost')}>Add cost</Button>
      <Button variant="ghost" onClick={() => setDlg('responsible')}>Set responsibility</Button></div>
    <div className="grid grid--2">
      <Card title="Tracking timeline"><ul className="timeline">{d.events.map((e: any, i: number) => <li key={i}><strong>{e.label}</strong> · {fmtDateTime(e.at)}<div className="xs muted">{e.source}{e.location ? ` · ${e.location}` : ''} · {e.by}</div>{e.note && <div className="xs">{e.note}</div>}</li>)}</ul></Card>
      <div className="stack">
        <Card title="Contents" flush><DataTable rows={d.lines.map((l: any, i: number) => ({ ...l, id: String(i) }))} columns={[{ key: 'd', label: 'Item', render: (l: any) => <>{l.description}{l.sku ? <span className="xs mono"> · {l.sku}</span> : null}</> },
          { key: 'q', label: 'Qty', num: true, render: (l: any) => l.quantity }]} /></Card>
        {d.attempts.length > 0 && <Card title="Delivery attempts" flush><DataTable rows={d.attempts.map((a: any) => ({ ...a, id: String(a.number) }))} columns={[{ key: 'n', label: '#', render: (a: any) => a.number },
          { key: 'o', label: 'Outcome', render: (a: any) => <Status value={a.outcome === 'delivered' ? 'approved' : 'rejected'} label={humanize(a.outcome)} /> },
          { key: 'r', label: 'Detail', render: (a: any) => <span className="xs">{a.outcome === 'delivered' ? `${a.recipient} · proof: ${a.proof}${a.otpVerified ? ' ✓' : ''}` : `${a.reason} → ${a.next}`}</span> }]} /></Card>}
        {d.etaChanges.length > 0 && <Card title="ETA history"><ul className="small">{d.etaChanges.map((c: any, i: number) => <li key={i}>{c.new ? fmtDateTime(c.new) : ''}{c.estimate ? ' (estimate)' : ''} — {c.reason}</li>)}</ul></Card>}
        {d.exceptions.length > 0 && <Card title="Exceptions"><ul className="small">{d.exceptions.map((x: any) => <li key={x.number}>{humanize(x.kind)} · {x.status}: {x.description}</li>)}</ul></Card>}
      </div>
    </div>
    {dlg === 'status' && <FormDialog title="Update status" onClose={() => setDlg('')} initial={{ status: d.nextStatuses.find((s: string) => !['delivered', 'failed'].includes(s)) }}
      fields={[{ name: 'status', label: 'New status', type: 'select', options: d.nextStatuses.filter((s: string) => !['delivered', 'failed'].includes(s) || !['outbound', 'return'].includes(d.direction))
        .map((s: string) => ({ value: s, label: humanize(s) })) }, { name: 'location', label: 'Location', half: true }, { name: 'note', label: 'Note', half: true }]}
      onSubmit={(v) => supplyChain.post(`shipments/${id}/status`, { ...v, idempotencyKey: `ui-${id}-${Date.now()}` })} onDone={() => void q.refetch()} />}
    {dlg === 'attempt' && <AttemptDialog id={id} reasons={lk.data?.failureReasons ?? []} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'reattempt' && <FormDialog title="Reattempt delivery" onClose={() => setDlg('')} fields={[{ name: 'driver_name', label: 'Driver (if changed)' }, { name: 'instructions', label: 'Customer instructions' }]}
      onSubmit={(v) => supplyChain.post(`shipments/${id}/reattempt`, { ...v, idempotencyKey: `re-${id}-${d.attempts.length}` })} onDone={() => void q.refetch()} />}
    {dlg === 'eta' && <FormDialog title="Change ETA" onClose={() => setDlg('')} fields={[{ name: 'eta', label: 'New ETA (YYYY-MM-DDTHH:MM)', required: true }, { name: 'is_estimate', label: 'This is an estimate, not a carrier commitment', type: 'checkbox' },
      { name: 'reason', label: 'Reason', required: true }, { name: 'delay_reason', label: 'Delay reason code' }]} onSubmit={(v) => supplyChain.post(`shipments/${id}/eta`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'cost' && <FormDialog title="Add logistics cost" onClose={() => setDlg('')} initial={{ basis: 'actual', bearer: 'click', kind: 'transport' }}
      fields={[{ name: 'kind', label: 'Type', type: 'select', half: true, options: ['transport', 'delivery', 'fuel', 'carrier_charge', 'handling', 'packaging', 'return', 'failed_delivery', 'storage', 'expedite', 'cross_dock', 'other'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'amount', label: 'Amount', type: 'number', required: true, half: true }, { name: 'basis', label: 'Basis', type: 'select', half: true, options: ['estimate', 'actual'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'bearer', label: 'Paid by', type: 'select', half: true, options: Object.entries(PARTY).map(([v, l]) => ({ value: v, label: l })) }, { name: 'note', label: 'Note' }]}
      onSubmit={(v) => supplyChain.post(`shipments/${id}/cost`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'responsible' && <FormDialog title="Who caused the delay?" onClose={() => setDlg('')} intro={<p className="small muted">Set from evidence only. The system never blames a party automatically.</p>}
      fields={[{ name: 'responsible_party', label: 'Responsible', type: 'select', required: true, options: ['click', 'partner', 'carrier', 'warehouse', 'supplier', 'customer', 'external', 'unknown'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'delay_reason', label: 'Delay reason' }, { name: 'reason', label: 'Evidence', type: 'textarea', required: true }]}
      onSubmit={(v) => supplyChain.post(`shipments/${id}/responsible`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

function AttemptDialog({ id, reasons, onClose, onDone }: { id: string; reasons: any[]; onClose: () => void; onDone: () => void }) {
  const [key] = useState(() => `att-${id}-${Date.now()}`);
  return <FormDialog title="Delivery attempt" onClose={onClose} submitLabel="Record" initial={{ outcome: 'delivered', proof_method: 'otp' }}
    intro={<p className="small muted">Delivered needs proof (OTP, signature or photo per the service level and value). Failed needs a reason and what happens next.</p>}
    fields={[{ name: 'outcome', label: 'Outcome', type: 'select', half: true, options: [{ value: 'delivered', label: 'Delivered' }, { value: 'failed', label: 'Failed' }] },
      { name: 'proof_method', label: 'Proof', type: 'select', half: true, options: ['otp', 'signature', 'photo', 'none'].map((x) => ({ value: x, label: humanize(x) })) },
      { name: 'otp', label: 'Delivery code', half: true }, { name: 'recipient_name', label: 'Received by', half: true }, { name: 'proof_document_id', label: 'Signature / photo document id' },
      { name: 'failure_reason', label: 'Failure reason', type: 'select', half: true, options: reasons },
      { name: 'next_action', label: 'Next step', type: 'select', half: true, options: [{ value: 'reattempt', label: 'Reattempt' }, { value: 'return', label: 'Return to origin' }, { value: 'cancel', label: 'Cancel' }] },
      { name: 'reattempt_cost', label: 'Reattempt cost', type: 'number', half: true }, { name: 'note', label: 'Note' }]}
    onSubmit={(v) => supplyChain.post(`shipments/${id}/attempt`, { ...v, idempotencyKey: key })} onDone={onDone} />;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Delivery() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const q = useS('shipments', { direction: 'outbound', open: 1, page });
  return <>{ST('Last-mile delivery', 'Delivery queue, assignments, proof of delivery, failed deliveries and reattempts.')}
    <Load q={q}>{() => <Card flush><ShipmentTable rows={q.data.results} onRow={(s) => setParams({ open: s.id })} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card>}</Load>
    {params.get('open') && <ShipmentDrawer id={params.get('open')!} onClose={() => setParams({})} />}</>;
}

/** Touch-first delivery screen for drivers / delivery staff: scan → act. No desktop navigation needed. */
export function MobileDelivery() {
  const [code, setCode] = useState('');
  const [found, setFound] = useState<any>(null);
  const [err, setErr] = useState('');
  const lookup = async () => {
    setErr('');
    try {
      const r: any = await supplyChain.get('shipments', { q: code });
      if (!r.results.length) { setFound(null); setErr('No shipment with that number or tracking code in your area.'); return; }
      setFound(r.results[0]);
    } catch (e: any) { setErr(e.message); }
  };
  return <div className="operator">{ST('Mobile delivery', 'Scan the shipment label, then confirm pickup, update status or record the delivery with proof.')}
    <Card><form className="row" onSubmit={(e) => { e.preventDefault(); void lookup(); }}>
      <input className="field__input grow" style={{ fontSize: 20, padding: 14 }} autoFocus value={code} onChange={(e) => setCode(e.target.value)} placeholder="SHP- or tracking number" aria-label="Shipment code" />
      <Button type="submit"><Icon name="scan" size={18} />Find</Button></form>{err && <Alert tone="error">{err}</Alert>}</Card>
    {found && <ShipmentDrawer id={found.id} onClose={() => setFound(null)} />}
  </div>;
}
