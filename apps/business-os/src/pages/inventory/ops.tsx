/* eslint-disable @typescript-eslint/no-explicit-any */
/** Inventory operations: receiving & put-away, fulfillment (pick / pack / dispatch), transfers, operator (scan) screen. */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Icon } from '@click/ui';
import { inventory } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, Pager, Status, Tabs } from '../../components/ui';
import { IK, IT, Load, Owner, qty, tone, useI } from './index';

// ---------------------------------------------------------------------------------------------------------------------
export function Receiving() {
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<'receipts' | 'expected' | 'putaway'>('receipts');
  const [page, setPage] = useState(1);
  const q = useI('receipts', { page }, tab === 'receipts');
  const exp = useI('receipts', { expected: 1 }, tab === 'expected');
  const tasks = useI('tasks', { kind: 'putaway' }, tab === 'putaway');
  const open = params.get('open');
  return <>{IT('Receiving & put-away', 'Procurement goods receipts arrive here automatically. Each line needs a mapped SKU (and batch, expiry or serials when controlled) before stock is posted; then it is put away.')}
    <Tabs value={tab} onChange={setTab} items={[{ value: 'receipts', label: 'Receipts' }, { value: 'expected', label: 'Expected (open POs)' }, { value: 'putaway', label: 'Put-away tasks' }]} />
    {tab === 'receipts' && <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} onRow={(r: any) => setParams({ open: r.id })} empty="No receipts yet" columns={[
      { key: 'n', label: 'Receipt', render: (r: any) => <><strong className="mono">{r.number}</strong><div className="xs muted">{r.sourceLabel}</div></> },
      { key: 'w', label: 'Warehouse', render: (r: any) => r.warehouse }, { key: 's', label: 'Supplier', render: (r: any) => r.supplier ?? '—' },
      { key: 'st', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={r.statusLabel} /> }, { key: 'd', label: 'Received', render: (r: any) => fmtDateTime(r.createdAt) }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card>}</Load>}
    {tab === 'expected' && <Load q={exp}>{() => <Card flush><DataTable rows={exp.data.results.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No open inventory purchase orders" columns={[
      { key: 'p', label: 'PO', render: (r: any) => <><strong className="mono">{r.po}</strong><div className="xs muted">{r.supplier}</div></> },
      { key: 'd', label: 'Item', render: (r: any) => <>{r.description}<div className="xs mono">{r.sku || 'no SKU'}{!r.mapped && <span className="flag" style={{ marginLeft: 6 }}>unmapped</span>}</div></> },
      { key: 'q', label: 'Pending', num: true, render: (r: any) => `${qty(r.pending)} of ${qty(r.ordered)}` }, { key: 'e', label: 'Expected', render: (r: any) => fmtDate(r.expected) },
      { key: 'w', label: 'Lands at', render: (r: any) => r.warehouse ?? '—' }]} /></Card>}</Load>}
    {tab === 'putaway' && <TaskList q={tasks} />}
    {open && <ReceiptDrawer id={open} onClose={() => setParams({})} />}</>;
}

function ReceiptDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useI(`receipts/${id}`);
  const lk = useI('lookups');
  const [line, setLine] = useState<any>(null);
  const d = q.data;
  return <Dialog title={d ? `${d.number} · ${d.sourceLabel}` : 'Receipt'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row"><Status value={tone(d.status)} label={d.statusLabel} /><span className="small muted">{d.warehouse} · {d.supplier}</span></div>
    {d.status === 'mapping' && <Alert tone="warning">Some lines need details before stock can be posted. Nothing is added to stock until they are complete.</Alert>}
    <Card title="Lines" flush><DataTable rows={d.lines} columns={[
      { key: 'd', label: 'Line', render: (l: any) => <>{l.description}<div className="xs muted mono">{l.item ?? `ref: ${l.skuReference || '—'}`}</div></> },
      { key: 'q', label: 'Qty', num: true, render: (l: any) => qty(l.quantity) },
      { key: 'b', label: 'Batch / expiry', render: (l: any) => <span className="small">{l.batch || '—'}{l.expiry ? ` · ${fmtDate(l.expiry)}` : ''}</span> },
      { key: 's', label: 'Status', render: (l: any) => (l.posted ? <Status value="approved" label="Posted" /> : <span className="flag">{l.missing}</span>) },
      { key: 'a', label: '', render: (l: any) => !l.posted && <Button size="sm" variant="outline" onClick={() => setLine(l)}>Complete</Button> }]} /></Card>
    <Card title="Put-away" flush><TaskRows rows={d.putaway} onDone={() => void q.refetch()} /></Card>
    {line && <FormDialog title={`Complete: ${line.description}`} onClose={() => setLine(null)} initial={{ item_id: line.itemId ?? '', batch_no: line.batch, expiry_date: line.expiry ?? '' }}
      fields={[{ name: 'item_id', label: 'Inventory SKU', type: 'select', required: true, options: (lk.data?.items ?? []).map((i: any) => ({ value: i.id, label: `${i.sku} — ${i.name}` })) },
        { name: 'batch_no', label: 'Batch / lot', half: true }, { name: 'expiry_date', label: 'Expiry date', type: 'date', half: true },
        { name: 'serials', label: 'Serial numbers (one per line)', type: 'textarea' }]}
      onSubmit={(v: any) => inventory.post(`receipt-lines/${line.id}`, { ...v, serials: v.serials ? String(v.serials).split(/\s+/).filter(Boolean) : undefined })}
      onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

export function TaskList({ q }: { q: any }) {
  return <Load q={q}>{() => <Card flush><TaskRows rows={q.data.results} onDone={() => void q.refetch()} /></Card>}</Load>;
}

function TaskRows({ rows, onDone }: { rows: any[]; onDone: () => void }) {
  const [t, setT] = useState<any>(null);
  return <><DataTable rows={rows} empty="No tasks" columns={[
    { key: 'k', label: 'Task', render: (x: any) => <><strong className="small">{x.kindLabel}</strong><div className="xs muted">{x.reference}</div></> },
    { key: 's', label: 'Item', render: (x: any) => <><span className="mono">{x.sku}</span>{x.batch ? <span className="xs muted"> · {x.batch}</span> : null}</> },
    { key: 'q', label: 'Qty', num: true, render: (x: any) => `${qty(x.done)} / ${qty(x.quantity)}` },
    { key: 'f', label: 'From → suggested', render: (x: any) => <span className="mono xs">{x.from} → {x.to ?? x.suggested ?? 'choose'}</span> },
    { key: 'st', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> },
    { key: 'a', label: '', render: (x: any) => x.status === 'open' && x.kind !== 'pick' && <Button size="sm" onClick={() => setT(x)}>Put away</Button> }]} />
    {t && <PutAway task={t} onClose={() => setT(null)} onDone={onDone} />}</>;
}

function PutAway({ task, onClose, onDone }: { task: any; onClose: () => void; onDone: () => void }) {
  const w = useI('warehouses');
  const wh = (w.data?.results ?? []).find((x: any) => x.code === task.warehouse);
  const detail = useI(`warehouses/${wh?.id}`, {}, Boolean(wh));
  const locs = (detail.data?.locations ?? []).filter((l: any) => ['zone', 'aisle', 'rack', 'shelf', 'bin', 'staging'].includes(l.kind));
  return <FormDialog title={`Put away ${task.sku}`} onClose={onClose} submitLabel="Confirm" initial={{ location_id: task.suggestedId ?? '', quantity: String(Number(task.quantity) - Number(task.done)) }}
    intro={<p className="small muted">Suggested: <strong className="mono">{task.suggested ?? 'none'}</strong>. Choosing another location needs a reason (audited).</p>}
    fields={[{ name: 'location_id', label: 'Destination (scan or choose)', type: 'select', required: true, options: locs.map((l: any) => ({ value: l.id, label: `${l.code}${l.temperature ? ` · ${l.temperature}` : ''}` })) },
      { name: 'quantity', label: 'Quantity', type: 'number', half: true }, { name: 'override_reason', label: 'Reason if not the suggested location', half: true }]}
    onSubmit={(v) => inventory.post(`tasks/${task.id}/complete`, v)} onDone={onDone} />;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Fulfillment() {
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState('active');
  const [page, setPage] = useState(1);
  const q = useI('fulfillment', { status, page });
  const lk = useI('lookups');
  const sync = useAction(() => inventory.post('fulfillment', { sync: true }), [IK], 'Orders synced');
  const open = params.get('open');
  return <>{IT('Picking, packing & dispatch', 'Warehouse work for orders of stores whose goods Click holds, and internal issues. Reservations hold stock without reducing on hand; nothing is ever oversold.',
    <><Button variant="outline" loading={sync.isPending} onClick={() => sync.mutate(undefined)}>Sync orders</Button><Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />Internal issue</Button></>)}
    <Card flush><div className="toolbar"><select className="field__input" aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
      {['active', 'backordered', 'reserved', 'picking', 'picked', 'packed', 'dispatched', 'cancelled', 'all'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(f: any) => setParams({ open: f.id })} empty="Nothing to fulfil" columns={[
        { key: 'n', label: 'Fulfillment', render: (f: any) => <><strong className="mono">{f.number}</strong><div className="xs muted">{f.order ? `Order ${f.order}` : f.reference}</div></> },
        { key: 'w', label: 'Warehouse', render: (f: any) => f.warehouse }, { key: 'o', label: 'Owner', render: (f: any) => <Owner kind={f.ownerKind} name={f.owner} /> },
        { key: 'p', label: 'Priority', render: (f: any) => f.priority }, { key: 's', label: 'Status', render: (f: any) => <Status value={tone(f.status)} label={f.statusLabel} /> },
        { key: 't', label: 'Tracking', render: (f: any) => <span className="xs">{f.carrier} {f.tracking}</span> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {open && <FulfillmentDrawer id={open} onClose={() => setParams({})} />}
    {params.get('new') === '1' && <FormDialog title="Internal issue" onClose={() => setParams({})} submitLabel="Reserve"
      fields={[{ name: 'warehouse_id', label: 'Warehouse', type: 'select', required: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
        { name: 'purpose', label: 'Purpose', required: true }, { name: 'item_id', label: 'Item', type: 'select', required: true, half: true,
          options: (lk.data?.items ?? []).map((i: any) => ({ value: i.id, label: i.sku })) }, { name: 'quantity', label: 'Quantity', type: 'number', required: true, half: true },
        { name: 'destination', label: 'Destination' }]}
      onSubmit={(v: any) => inventory.post('fulfillment', { warehouseId: v.warehouseId, purpose: v.purpose, destination: v.destination, lines: [{ itemId: v.itemId, quantity: v.quantity }] })}
      onDone={(r: any) => setParams({ open: r.id })} />}</>;
}

function FulfillmentDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useI(`fulfillment/${id}`);
  const act = useAction((b: any) => inventory.post(`fulfillment/${id}/${b.action}`, b), [IK], 'Updated');
  const [dlg, setDlg] = useState('');
  const [pick, setPick] = useState<any>(null);
  const d = q.data;
  return <Dialog title={d ? `${d.number}${d.order ? ` · order ${d.order}` : ''}` : 'Fulfillment'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} /><Owner kind={d.ownerKind} name={d.owner} /><span className="small muted">{d.warehouse}{d.destination ? ` → ${d.destination}` : ''}</span></div>
    {d.status === 'backordered' && <Alert tone="warning">Not enough free stock for every line. Reserved what exists; retry once stock arrives.</Alert>}
    <Card title="Lines" flush><DataTable rows={d.lines} columns={[{ key: 's', label: 'Item', render: (l: any) => <><span className="mono">{l.sku}</span><div className="xs muted">{l.name}</div></> },
      ...['quantity', 'reserved', 'picked', 'packed', 'dispatched'].map((k) => ({ key: k, label: humanize(k), num: true, render: (l: any) => qty(l[k]) }))]} /></Card>
    {d.picks.length > 0 && <Card title="Pick tasks (FEFO / FIFO)" flush><DataTable rows={d.picks} columns={[{ key: 'l', label: 'From', render: (t: any) => <span className="mono">{t.from}</span> },
      { key: 's', label: 'Item / batch', render: (t: any) => <span className="small">{t.sku}{t.batch ? ` · ${t.batch}` : ''}</span> }, { key: 'q', label: 'Qty', num: true, render: (t: any) => `${qty(t.done)} / ${qty(t.quantity)}` },
      { key: 'a', label: '', render: (t: any) => t.status === 'open' ? <Button size="sm" onClick={() => setPick(t)}>Confirm pick</Button> : <Status value="approved" label="Picked" /> }]} /></Card>}
    {d.packages.length > 0 && <Card title="Packages" flush><DataTable rows={d.packages.map((p: any) => ({ ...p, id: p.number }))} columns={[{ key: 'n', label: 'Package', render: (p: any) => <span className="mono">{p.number}</span> },
      { key: 'c', label: 'Contents', render: (p: any) => <span className="xs">{p.contents.map((c: any) => `${c.sku} × ${qty(c.quantity)}`).join(', ')}</span> },
      { key: 'w', label: 'Weight', render: (p: any) => (p.weight ? `${p.weight} kg` : '—') }, { key: 'b', label: 'Packed by', render: (p: any) => p.packedBy }]} /></Card>}
    <div className="row row--wrap">
      {['reserved', 'backordered'].includes(d.status) && <Button onClick={() => act.mutate({ action: 'pick' })}>Start picking</Button>}
      {d.status === 'backordered' && <Button variant="outline" onClick={() => act.mutate({ action: 'retry' })}>Retry reservation</Button>}
      {['picked', 'picking'].includes(d.status) && <Button onClick={() => setDlg('pack')}>Pack</Button>}
      {d.status === 'packed' && <Button onClick={() => setDlg('dispatch')}>Confirm dispatch</Button>}
      {!['dispatched', 'cancelled'].includes(d.status) && <Button variant="ghost" onClick={() => setDlg('cancel')}>Cancel</Button>}
    </div>
    {pick && <FormDialog title={`Pick ${pick.sku} from ${pick.from}`} onClose={() => setPick(null)} submitLabel="Confirm"
      intro={<p className="small muted">Scan the location and the item. A wrong scan is refused.</p>} initial={{ quantity: String(Number(pick.quantity) - Number(pick.done)) }}
      fields={[{ name: 'location_code', label: 'Scanned location', half: true }, { name: 'item_code', label: 'Scanned item', half: true }, { name: 'quantity', label: 'Quantity', type: 'number' }]}
      onSubmit={(v) => inventory.post(`tasks/${pick.id}/pick`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'pack' && <FormDialog title="Pack" onClose={() => setDlg('')} submitLabel="Create package"
      fields={[{ name: 'weight_kg', label: 'Weight (kg)', type: 'number', half: true }, { name: 'dimensions_cm', label: 'Dimensions (cm)', half: true }]}
      onSubmit={(v) => inventory.post(`fulfillment/${id}/pack`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'dispatch' && <FormDialog title="Confirm dispatch" onClose={() => setDlg('')} submitLabel="Dispatch"
      intro={<p className="small muted">Stock leaves the warehouse. For Click-owned goods sold to a customer, Finance records the cost of goods sold.</p>}
      fields={[{ name: 'carrier', label: 'Carrier', half: true }, { name: 'tracking', label: 'Tracking number', half: true }]}
      onSubmit={(v) => inventory.post(`fulfillment/${id}/dispatch`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'cancel' && <FormDialog title="Cancel fulfillment" onClose={() => setDlg('')} submitLabel="Cancel fulfillment"
      fields={[{ name: 'reason', label: 'Reason', required: true }]} onSubmit={(v) => inventory.post(`fulfillment/${id}/cancel`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Transfers() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const q = useI('transfers', { page });
  const lk = useI('lookups');
  const [act, setAct] = useState<any>(null);
  return <>{IT('Transfers & in transit', 'Stock moves A → B through transit: never available at the destination until it is received; shortages stay visible as missing.',
    <Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New transfer</Button>)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No transfers" columns={[
      { key: 'n', label: 'Transfer', render: (t: any) => <><strong className="mono">{t.number}</strong><div className="xs muted">{t.reason}</div></> },
      { key: 'r', label: 'Route', render: (t: any) => <span className="mono">{t.from} → {t.to}</span> },
      { key: 'l', label: 'Items', render: (t: any) => <span className="xs">{t.lines.map((l: any) => `${l.sku} ${qty(l.quantity)}${Number(l.missing) ? ` (${qty(l.missing)} missing)` : ''}`).join(', ')}</span> },
      { key: 's', label: 'Status', render: (t: any) => <Status value={tone(t.status)} label={t.statusLabel} /> },
      { key: 'a', label: '', render: (t: any) => <span className="row" style={{ gap: 4 }}>
        {t.status === 'approved' && <Button size="sm" onClick={() => setAct({ t, action: 'ship' })}>Ship</Button>}
        {['in_transit', 'partially_received'].includes(t.status) && <Button size="sm" onClick={() => setAct({ t, action: 'receive' })}>Receive</Button>}</span> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card>}</Load>
    {params.get('new') === '1' && <FormDialog title="New transfer" onClose={() => setParams({})} submitLabel="Request"
      intro={<p className="small muted">Transfers above the policy value go for approval; otherwise stock is reserved at the source straight away.</p>}
      fields={[{ name: 'from_warehouse_id', label: 'From', type: 'select', required: true, half: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
        { name: 'to_warehouse_id', label: 'To', type: 'select', required: true, half: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
        { name: 'item_id', label: 'Item', type: 'select', required: true, half: true, options: (lk.data?.items ?? []).map((i: any) => ({ value: i.id, label: i.sku })) },
        { name: 'quantity', label: 'Quantity', type: 'number', required: true, half: true }, { name: 'reason', label: 'Reason', required: true }, { name: 'needed_by', label: 'Needed by', type: 'date' }]}
      onSubmit={(v: any) => inventory.post('transfers', { fromWarehouseId: v.fromWarehouseId, toWarehouseId: v.toWarehouseId, reason: v.reason, neededBy: v.neededBy || null,
        lines: [{ itemId: v.itemId, quantity: v.quantity }] })} onDone={() => { setParams({}); void q.refetch(); }} />}
    {act?.action === 'ship' && <FormDialog title={`Ship ${act.t.number}`} onClose={() => setAct(null)} submitLabel="Ship"
      fields={[{ name: 'carrier', label: 'Carrier / vehicle', half: true }, { name: 'tracking', label: 'Tracking', half: true }]}
      onSubmit={(v) => inventory.post(`transfers/${act.t.id}/ship`, v)} onDone={() => void q.refetch()} />}
    {act?.action === 'receive' && <FormDialog title={`Receive ${act.t.number}`} onClose={() => setAct(null)} submitLabel="Receive"
      intro={<p className="small muted">Enter what actually arrived. Anything short is recorded as missing and flagged.</p>}
      initial={Object.fromEntries(act.t.lines.map((l: any, i: number) => [`r${i}`, String(Number(l.shipped) - Number(l.received) - Number(l.missing))]))}
      fields={act.t.lines.map((l: any, i: number) => ({ name: `r${i}`, label: `${l.sku} received`, type: 'number', half: true }))}
      onSubmit={(v: any) => inventory.post(`transfers/${act.t.id}/receive`, { lines: act.t.lines.map((l: any, i: number) => ({ lineId: l.id, receivedQty: v[`r${i}`] })) })}
      onDone={() => void q.refetch()} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
/** Focused, touch-friendly screen for warehouse staff: scan → see → act. */
export function Operator() {
  const [code, setCode] = useState('');
  const [scan, setScan] = useState<any>(null);
  const [err, setErr] = useState('');
  const [kind, setKind] = useState<'putaway' | 'pick'>('putaway');
  const tasks = useI('tasks', { kind, mine: 1 });
  const lookup = async () => {
    setErr('');
    try { setScan(await inventory.get('scan', { code })); } catch (e: any) { setScan(null); setErr(e.message); }
  };
  return <div className="operator">{IT('Operator', 'Scan an item, bin, serial or document. Every action is checked and audited; repeated scans never move stock twice.')}
    <Card><form className="row" onSubmit={(e) => { e.preventDefault(); void lookup(); }}>
      <input className="field__input grow" style={{ fontSize: 20, padding: 14 }} autoFocus value={code} onChange={(e) => setCode(e.target.value)} placeholder="Scan or type a code" aria-label="Scan code" />
      <Button type="submit"><Icon name="scan" size={18} />Look up</Button></form>
      {err && <Alert tone="error">{err}</Alert>}
      {scan && <div className="stack" style={{ marginTop: 12 }}>{!scan.matches.length ? <p className="muted">Nothing found for “{scan.code}” in your warehouses.</p> :
        scan.matches.map((m: any, i: number) => <Card key={i} title={`${humanize(m.type)}: ${m.label}`}>
          {m.stock && <DataTable rows={m.stock} columns={[{ key: 's', label: 'Item', render: (b: any) => <span className="mono">{b.sku}</span> },
            { key: 'b', label: 'Batch', render: (b: any) => b.batch || '—' }, { key: 'st', label: 'State', render: (b: any) => humanize(b.state) },
            { key: 'q', label: 'Qty', num: true, render: (b: any) => qty(b.quantity, b.uom) }]} />}
          {m.location && <p className="small">At {m.location}</p>}{m.path && <a href={m.path}>Open</a>}</Card>)}</div>}</Card>
    <Tabs value={kind} onChange={setKind} items={[{ value: 'putaway', label: 'My put-away' }, { value: 'pick', label: 'My picks' }]} />
    <TaskList q={tasks} />
  </div>;
}
