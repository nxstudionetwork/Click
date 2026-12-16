/* eslint-disable @typescript-eslint/no-explicit-any */
/** Inventory control & insight: counts, adjustments, quality, expiry, returns, replenishment, valuation, analytics, exceptions, settings. */
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Button, Icon } from '@click/ui';
import { inventory } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, Pager, Status, Tabs } from '../../components/ui';
import { IK, IT, Load, Owner, qty, tone, useI } from './index';

const reasonOpts = (lk: any, applies: string) => (lk?.reasons ?? []).filter((r: any) => !r.applies?.length || r.applies.includes(applies))
  .map((r: any) => ({ value: r.code, label: `${r.label}${r.evidence ? ' (evidence needed)' : ''}` }));

// ---------------------------------------------------------------------------------------------------------------------
export function Counts() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const q = useI('counts', { page });
  const lk = useI('lookups');
  const open = params.get('open');
  return <>{IT('Cycle counts', 'Blind counts by default: counters don\'t see the system quantity. Large variances need a recount; someone other than the counter approves before stock changes.',
    <Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New count</Button>)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} onRow={(c: any) => setParams({ open: c.id })} empty="No counts" columns={[
      { key: 'n', label: 'Count', render: (c: any) => <><strong className="mono">{c.number}</strong><div className="xs muted">{c.kind}{c.blind ? ' · blind' : ''}</div></> },
      { key: 'w', label: 'Warehouse', render: (c: any) => c.warehouse }, { key: 'p', label: 'Progress', render: (c: any) => `${c.counted} / ${c.lines} lines` },
      { key: 'a', label: 'Counter', render: (c: any) => c.assignedTo ?? '—' }, { key: 'd', label: 'Due', render: (c: any) => fmtDate(c.due) },
      { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={c.statusLabel} /> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card>}</Load>
    {open && <CountDrawer id={open} onClose={() => setParams({})} />}
    {params.get('new') === '1' && <FormDialog title="New count" onClose={() => setParams({})} initial={{ kind: 'scheduled', blind: true }} submitLabel="Create"
      fields={[{ name: 'warehouse_id', label: 'Warehouse', type: 'select', required: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
        { name: 'kind', label: 'Kind', type: 'select', half: true, options: [['scheduled', 'Scheduled'], ['random', 'Random sample'], ['abc', 'ABC class'], ['high_value', 'High value'],
          ['discrepancy', 'Discrepancy-triggered'], ['full', 'Full physical inventory']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'abc_class', label: 'ABC class (for ABC counts)', type: 'select', half: true, options: ['A', 'B', 'C'].map((x) => ({ value: x, label: x })) },
        { name: 'due_date', label: 'Due', type: 'date', half: true }, { name: 'blind', label: 'Blind count (recommended)', type: 'checkbox' }]}
      onSubmit={(v) => inventory.post('counts', v)} onDone={(r: any) => setParams({ open: r.id })} />}</>;
}

function CountDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useI(`counts/${id}`);
  const [vals, setVals] = useState<Record<string, string>>({});
  const save = useAction(() => inventory.post(`counts/${id}/record`, { lines: Object.entries(vals).filter(([, v]) => v !== '').map(([lineId, quantity]) => ({ lineId, quantity })) }),
    [IK], 'Counts saved');
  const submit = useAction(() => inventory.post(`counts/${id}/submit`), [IK], 'Submitted');
  const d = q.data;
  const editable = d && ['counting', 'review'].includes(d.status);
  return <Dialog title={d ? `${d.number} · ${d.warehouse}` : 'Count'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row"><Status value={tone(d.status)} label={d.statusLabel} />{d.blindHidden && <span className="chip">Blind — system quantities hidden</span>}</div>
    {d.status === 'review' && <Alert tone="warning">Some lines are over the variance threshold. Recount them before submitting.</Alert>}
    <Card flush><DataTable rows={d.detail} columns={[
      { key: 'l', label: 'Location', render: (l: any) => <span className="mono">{l.location}</span> }, { key: 's', label: 'Item', render: (l: any) => <><span className="mono">{l.sku}</span>{l.batch ? <span className="xs"> · {l.batch}</span> : null}</> },
      { key: 'o', label: 'Owner', render: (l: any) => <Owner kind={l.owner} /> }, { key: 'sy', label: 'System', num: true, render: (l: any) => (l.system === null ? '•••' : qty(l.system)) },
      { key: 'c', label: d.status === 'review' ? 'Recount' : 'Counted', render: (l: any) => editable && (d.status === 'counting' || l.needsRecount)
        ? <input className="field__input" style={{ width: 90 }} type="number" min="0" aria-label={`Count ${l.sku} at ${l.location}`} value={vals[l.id] ?? ''} placeholder={l.counted ?? ''}
                 onChange={(e) => setVals({ ...vals, [l.id]: e.target.value })} /> : qty(l.recount ?? l.counted) },
      { key: 'v', label: 'Variance', num: true, render: (l: any) => (l.variance === null || l.variance === undefined ? '—' : qty(l.variance)) },
      ...(d.detail.some((l: any) => l.varianceValue !== null && l.varianceValue !== undefined) ? [{ key: 'vv', label: 'Value', num: true, render: (l: any) => money(l.varianceValue) }] : [])]} /></Card>
    {editable && <div className="row"><Button variant="outline" loading={save.isPending} onClick={() => save.mutate(undefined)}>Save counts</Button>
      <Button loading={submit.isPending} onClick={() => submit.mutate(undefined)}>Submit for approval</Button></div>}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Adjustments() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const q = useI('adjustments', { page });
  const lk = useI('lookups');
  const wh = useI(`warehouses/${params.get('wh') ?? ''}`, {}, Boolean(params.get('wh')));
  const mode = params.get('new');
  return <>{IT('Adjustments & opening balances', 'Every manual change needs a reason; some need evidence; high-value or partner / consignment stock needs approval. Before and after are recorded.',
    <><DownloadButton api={inventory} path="adjustments" filename="adjustments.csv" /><Button variant="outline" onClick={() => setParams({ new: 'opening' })}>Opening balance</Button>
      <Button onClick={() => setParams({ new: 'adjust' })}><Icon name="plus" size={16} />Adjustment</Button></>)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No adjustments" columns={[
      { key: 'n', label: 'Adjustment', render: (a: any) => <><strong className="mono">{a.number}</strong><div className="xs muted">{a.count ? `from count ${a.count}` : humanize(a.reason)}</div></> },
      { key: 's', label: 'Item / location', render: (a: any) => <span className="small"><span className="mono">{a.sku}</span> at {a.warehouse}/{a.location}{a.batch ? ` · ${a.batch}` : ''}</span> },
      { key: 'd', label: 'Change', num: true, render: (a: any) => <>{Number(a.delta) > 0 ? '+' : ''}{qty(a.delta)}<div className="xs muted">{qty(a.before)} → {qty(a.after)}</div></> },
      { key: 'v', label: 'Value', num: true, render: (a: any) => money(a.value) }, { key: 'o', label: 'Owner', render: (a: any) => <span className="xs">{a.owner}</span> },
      { key: 'r', label: 'Note', render: (a: any) => <span className="xs">{a.note}{a.evidence ? <div className="muted">Evidence: {a.evidence}</div> : null}</span> },
      { key: 'st', label: 'Status', render: (a: any) => <><Status value={tone(a.status)} label={humanize(a.status)} /><div className="xs muted">{a.requestedBy}</div></> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card>}</Load>
    {mode === 'adjust' && !params.get('wh') && <FormDialog title="Choose warehouse" onClose={() => setParams({})} submitLabel="Next"
      fields={[{ name: 'warehouse_id', label: 'Warehouse', type: 'select', required: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) }]}
      onSubmit={async (v: any) => v} onDone={(v: any) => setParams({ new: 'adjust', wh: v.warehouseId })} />}
    {mode === 'adjust' && params.get('wh') && <FormDialog title="Stock adjustment" onClose={() => setParams({})} submitLabel="Submit" initial={{ state: 'available' }}
      fields={[{ name: 'location_id', label: 'Location', type: 'select', required: true, half: true, options: (wh.data?.locations ?? []).map((l: any) => ({ value: l.id, label: l.code })) },
        { name: 'item_id', label: 'Item', type: 'select', required: true, half: true, options: (lk.data?.items ?? []).map((i: any) => ({ value: i.id, label: i.sku })) },
        { name: 'owner_id', label: 'Owner (blank = Click)', type: 'select', half: true, options: (lk.data?.owners ?? []).map((o: any) => ({ value: o.id, label: o.name })) },
        { name: 'batch_no', label: 'Batch', half: true }, { name: 'delta', label: 'Change (+ / −)', type: 'number', required: true, half: true },
        { name: 'reason_code', label: 'Reason', type: 'select', required: true, half: true, options: reasonOpts(lk.data, 'adjustment') },
        { name: 'note', label: 'Explanation', type: 'textarea', required: true }, { name: 'evidence', label: 'Evidence (photo / report reference)' }]}
      onSubmit={(v) => inventory.post('adjustments', v)} onDone={() => setParams({})} />}
    {mode === 'opening' && <FormDialog title="Opening balance (CSV rows)" wide onClose={() => setParams({})} submitLabel="Validate & send for approval"
      intro={<p className="small muted">One row per line: <span className="mono">sku,location,quantity,batch,expiry(YYYY-MM-DD),unit_cost</span>. Every row is validated; nothing loads unless all rows are valid,
        and the load waits for Inventory and Finance approval.</p>}
      fields={[{ name: 'warehouse_id', label: 'Warehouse', type: 'select', required: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
        { name: 'rows', label: 'Rows', type: 'textarea', required: true }, { name: 'note', label: 'Source / note' }]}
      onSubmit={(v: any) => inventory.post('adjustments', { kind: 'opening', warehouseId: v.warehouseId, note: v.note, lines: String(v.rows).split(/\r?\n/).filter((r) => r.trim())
        .map((r) => { const [sku, location, quantity, batchNo, expiryDate, unitCost] = r.split(',').map((x) => x.trim()); return { sku, location, quantity, batchNo, expiryDate: expiryDate || null, unitCost }; }) })}
      onDone={() => setParams({})} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Quality() {
  const [status, setStatus] = useState('active');
  const [page, setPage] = useState(1);
  const q = useI('quality', { status, page });
  const [dec, setDec] = useState<any>(null);
  const lk = useI('lookups');
  return <>{IT('Quarantine & damage', 'Stock out of sale with a reason and evidence, then a decision: release, return to supplier, repair, rework, dispose or write off. Disposal and write-off need approval.')}
    <Card flush><div className="toolbar"><select className="field__input" aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
      {['active', 'open', 'pending_approval', 'closed', 'all'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} empty="No cases" columns={[
        { key: 'n', label: 'Case', render: (c: any) => <><strong className="mono">{c.number}</strong><div className="xs muted">{c.kindLabel} · {humanize(c.reason)}</div></> },
        { key: 's', label: 'Item', render: (c: any) => <span className="small"><span className="mono">{c.sku}</span> × {qty(c.quantity)}{c.batch ? ` · ${c.batch}` : ''}<div className="xs muted">{c.warehouse}/{c.location} · {c.owner}</div></span> },
        { key: 'v', label: 'Value', num: true, render: (c: any) => money(c.value) }, { key: 'd', label: 'Decision', render: (c: any) => c.decisionLabel || '—' },
        { key: 'st', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={c.statusLabel} /> },
        { key: 'a', label: '', render: (c: any) => ['open', 'rejected'].includes(c.status) && <Button size="sm" onClick={() => setDec(c)}>Decide</Button> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {dec && <FormDialog title={`Decision · ${dec.number}`} onClose={() => setDec(null)} initial={{ decision: dec.kind === 'expired' ? 'dispose' : 'release' }}
      intro={dec.kind === 'expired' ? <Alert tone="warning">Expired stock can never be released to sale.</Alert> : undefined}
      fields={[{ name: 'decision', label: 'Decision', type: 'select', options: [['release', 'Release to available'], ['supplier_return', 'Return to supplier'], ['repair', 'Repair'], ['rework', 'Rework'],
        ['dispose', 'Dispose (approval)'], ['write_off', 'Write off (approval)']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'supplier_id', label: 'Supplier (for returns to supplier)', type: 'select', options: (lk.data?.suppliers ?? []).map((x: any) => ({ value: x.id, label: x.name })) },
        { name: 'inspection_notes', label: 'Inspection findings', type: 'textarea', required: true }]}
      onSubmit={(v) => inventory.post(`quality/${dec.id}/decide`, v)} onDone={() => void q.refetch()} />}
    </>;
}

export function Expiry() {
  const [days, setDays] = useState(30);
  const q = useI('expiry', { days });
  const [hold, setHold] = useState<any>(null);
  return <>{IT('Expiry', 'Expired stock leaves "available" automatically every day and opens a case — it is never sold. FEFO picks the batch expiring first.',
    <select className="field__input" aria-label="Window" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 60, 90].map((d) => <option key={d} value={d}>Next {d} days</option>)}</select>)}
    <Load q={q}>{() => <div className="stack">
      <Kpis items={[{ label: 'Expired (still to decide)', value: q.data.buckets.expired, tone: q.data.buckets.expired ? 'alert' : undefined }, { label: 'Within 7 days', value: q.data.buckets['7'] },
        { label: '8–30 days', value: q.data.buckets['30'] }]} />
      <Card flush><DataTable rows={q.data.results} empty="Nothing expiring in this window" columns={[
        { key: 's', label: 'Item / batch', render: (b: any) => <><span className="mono">{b.sku}</span> · {b.batch || '—'}<div className="xs muted">{b.name}</div></> },
        { key: 'l', label: 'Location', render: (b: any) => <span className="mono small">{b.warehouse}/{b.location}</span> }, { key: 'o', label: 'Owner', render: (b: any) => <Owner kind={b.ownerKind} /> },
        { key: 'st', label: 'State', render: (b: any) => <Status value={tone(b.state)} label={humanize(b.state)} /> }, { key: 'q', label: 'Qty', num: true, render: (b: any) => qty(b.quantity, b.uom) },
        { key: 'e', label: 'Expires', render: (b: any) => <span style={{ color: b.daysLeft < 0 ? 'var(--c-danger)' : b.daysLeft <= 7 ? 'var(--c-warning)' : undefined }}>{fmtDate(b.expiry)} ({b.daysLeft} d)</span> },
        { key: 'a', label: '', render: (b: any) => b.state === 'available' && <Button size="sm" variant="outline" onClick={() => setHold(b)}>Quarantine</Button> }]} /></Card></div>}</Load>
    {hold && <FormDialog title={`Quarantine ${hold.sku} ${hold.batch}`} onClose={() => setHold(null)} initial={{ quantity: String(hold.quantity), reason_code: 'quality_hold' }}
      fields={[{ name: 'quantity', label: 'Quantity', type: 'number', half: true }, { name: 'note', label: 'Why', required: true }]}
      onSubmit={(v: any) => inventory.post('quality', { ...v, kind: 'quarantine', locationId: hold.locationId ?? undefined, itemId: hold.itemId, batchNo: hold.batch, reasonCode: 'quality_hold' })}
      onDone={() => void q.refetch()} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Returns() {
  const [params, setParams] = useSearchParams();
  const [kind, setKind] = useState('');
  const [page, setPage] = useState(1);
  const q = useI('returns', { kind: kind || undefined, page });
  const lk = useI('lookups');
  const [act, setAct] = useState<any>(null);
  return <>{IT('Returns', 'Customer and partner returns land in the returns area as "awaiting inspection" — never straight back to sale. Supplier returns are approved; Finance raises the debit note.',
    <Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New return</Button>)}
    <Card flush><div className="toolbar"><select className="field__input" aria-label="Kind" value={kind} onChange={(e) => { setKind(e.target.value); setPage(1); }}>
      <option value="">All returns</option><option value="customer">Customer</option><option value="partner">Partner</option><option value="supplier">To supplier</option></select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} empty="No returns" columns={[
        { key: 'n', label: 'Return', render: (r: any) => <><strong className="mono">{r.number}</strong><div className="xs muted">{r.kindLabel}{r.supplier ? ` · ${r.supplier}` : ''}</div></> },
        { key: 'l', label: 'Items', render: (r: any) => <span className="xs">{r.lines.map((l: any) => `${l.sku} × ${qty(l.quantity)}${l.decision ? ` → ${humanize(l.decision)}` : ''}`).join(', ')}</span> },
        { key: 'r', label: 'Reason', render: (r: any) => <span className="small">{r.reason}</span> }, { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={r.statusLabel} /> },
        { key: 'a', label: '', render: (r: any) => <span className="row" style={{ gap: 4 }}>
          {r.kind !== 'supplier' && r.status === 'authorized' && <Button size="sm" onClick={() => setAct({ r, action: 'receive' })}>Receive</Button>}
          {r.status === 'received' && <Button size="sm" onClick={() => setAct({ r, action: 'inspect' })}>Inspect</Button>}
          {r.kind === 'supplier' && r.status === 'authorized' && <Button size="sm" onClick={() => setAct({ r, action: 'dispatch' })}>Dispatch</Button>}</span> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {params.get('new') === '1' && <FormDialog title="New return" onClose={() => setParams({})} initial={{ kind: 'customer' }} submitLabel="Create"
      fields={[{ name: 'kind', label: 'Kind', type: 'select', half: true, options: [{ value: 'customer', label: 'Customer return' }, { value: 'partner', label: 'Partner return' }] },
        { name: 'warehouse_id', label: 'Warehouse', type: 'select', required: true, half: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
        { name: 'item_id', label: 'Item', type: 'select', required: true, half: true, options: (lk.data?.items ?? []).map((i: any) => ({ value: i.id, label: i.sku })) },
        { name: 'quantity', label: 'Quantity', type: 'number', required: true, half: true }, { name: 'reason', label: 'Reason', required: true }]}
      onSubmit={(v: any) => inventory.post('returns', { kind: v.kind, warehouseId: v.warehouseId, reason: v.reason, lines: [{ itemId: v.itemId, quantity: v.quantity }] })}
      onDone={() => { setParams({}); void q.refetch(); }} />}
    {act?.action === 'receive' && <FormDialog title={`Receive ${act.r.number}`} onClose={() => setAct(null)} submitLabel="Receive into returns area"
      initial={Object.fromEntries(act.r.lines.map((l: any, i: number) => [`r${i}`, String(l.quantity)]))}
      fields={act.r.lines.map((l: any, i: number) => ({ name: `r${i}`, label: `${l.sku} received`, type: 'number', half: true }))}
      onSubmit={(v: any) => inventory.post(`returns/${act.r.id}/receive`, { lines: act.r.lines.map((l: any, i: number) => ({ lineId: l.id, receivedQty: v[`r${i}`] })) })} onDone={() => void q.refetch()} />}
    {act?.action === 'inspect' && <FormDialog title={`Inspect ${act.r.number}`} onClose={() => setAct(null)} submitLabel="Record decisions"
      fields={act.r.lines.flatMap((l: any, i: number) => [{ name: `d${i}`, label: `${l.sku}: decision`, type: 'select', required: true, half: true,
        options: [['restock', 'Restock'], ['quarantine', 'Quarantine'], ['damaged', 'Damaged'], ['dispose', 'Dispose (approval)']].map(([v, lb]) => ({ value: v!, label: lb! })) },
        { name: `c${i}`, label: 'Condition', type: 'select', half: true, options: ['good', 'opened', 'damaged', 'expired'].map((x) => ({ value: x, label: humanize(x) })) }])}
      onSubmit={(v: any) => inventory.post(`returns/${act.r.id}/inspect`, { lines: act.r.lines.map((l: any, i: number) => ({ lineId: l.id, decision: v[`d${i}`], condition: v[`c${i}`] })) })}
      onDone={() => void q.refetch()} />}
    {act?.action === 'dispatch' && <FormDialog title={`Dispatch ${act.r.number} to ${act.r.supplier}`} onClose={() => setAct(null)} submitLabel="Dispatch"
      intro={<p className="small muted">Stock leaves; Finance is reminded to raise the debit note / claim credit.</p>} fields={[{ name: 'note', label: 'Carrier / note' }]}
      onSubmit={(v) => inventory.post(`returns/${act.r.id}/dispatch`, v)} onDone={() => void q.refetch()} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Replenishment() {
  const q = useI('replenishment');
  const [sel, setSel] = useState<Record<string, boolean>>({});
  const order = useAction((rows: any[]) => inventory.post('replenishment', { lines: rows.map((r) => ({ itemId: r.itemId, quantity: r.suggestedQty })) }), [IK], 'Purchase request drafted');
  const [tr, setTr] = useState<any>(null);
  return <>{IT('Replenishment', 'Suggestions only: nothing is bought automatically. A purchase request goes through Procurement approval; a transfer uses spare stock from another warehouse.')}
    <Load q={q}>{() => { const rows = q.data.results.map((r: any) => ({ ...r, id: `${r.itemId}-${r.warehouseId}` })); const chosen = rows.filter((r: any) => sel[r.id]);
      return <div className="stack"><p className="xs muted">{q.data.formula}. Days of cover = available ÷ average daily dispatch (last 28 days, an estimate).</p>
        <Card flush actions={<Button disabled={!chosen.length} loading={order.isPending} onClick={() => order.mutate(chosen)}>Draft purchase request ({chosen.length})</Button>} title="Below reorder point">
          <DataTable rows={rows} empty="Everything is above its reorder point" columns={[
            { key: 'c', label: '', render: (r: any) => <input type="checkbox" aria-label={`Select ${r.sku}`} checked={Boolean(sel[r.id])} onChange={(e) => setSel({ ...sel, [r.id]: e.target.checked })} /> },
            { key: 's', label: 'Item', render: (r: any) => <><span className="mono">{r.sku}</span>{r.urgent && <span className="flag flag--overdue" style={{ marginLeft: 6 }}>urgent</span>}<div className="xs muted">{r.name}</div></> },
            { key: 'w', label: 'Warehouse', render: (r: any) => r.warehouse }, { key: 'a', label: 'Available', num: true, render: (r: any) => qty(r.available) },
            { key: 'i', label: 'Inbound', num: true, render: (r: any) => qty(r.inbound) }, { key: 'rp', label: 'Reorder at', num: true, render: (r: any) => qty(r.reorderPoint) },
            { key: 'd', label: 'Cover', render: (r: any) => (r.daysOfCover !== null ? `${r.daysOfCover} d (lead ${r.leadTimeDays} d)` : '—') },
            { key: 'q', label: 'Suggested', num: true, render: (r: any) => <strong>{qty(r.suggestedQty, r.uom)}</strong> }, { key: 'e', label: 'Est. cost', num: true, render: (r: any) => money(r.estimatedCost) },
            { key: 't', label: 'Transfer instead', render: (r: any) => r.transferOptions.length ? <Button size="sm" variant="ghost" onClick={() => setTr(r)}>{r.transferOptions[0].warehouse} has {qty(r.transferOptions[0].spare)}</Button> : '—' }]} />
        </Card>
        {Boolean(order.data) && <Alert tone="success">Purchase request {(order.data as any).purchaseRequest} drafted. <Link to="/procurement/requests">Review and submit it in Procurement</Link>.</Alert>}</div>; }}</Load>
    {tr && <FormDialog title={`Transfer ${tr.sku} to ${tr.warehouse}`} onClose={() => setTr(null)} submitLabel="Request transfer"
      initial={{ quantity: String(Math.min(Number(tr.suggestedQty), Number(tr.transferOptions[0].spare))), reason: 'Replenishment from spare stock' }}
      fields={[{ name: 'quantity', label: 'Quantity', type: 'number', half: true }, { name: 'reason', label: 'Reason', half: true }]}
      onSubmit={(v: any) => inventory.post('replenishment', { action: 'transfer', fromWarehouseId: tr.transferOptions[0].warehouseId, toWarehouseId: tr.warehouseId, reason: v.reason,
        lines: [{ itemId: tr.itemId, quantity: v.quantity }] })} onDone={() => void q.refetch()} />}</>;
}

export function Valuation() {
  const q = useI('valuation');
  return <>{IT('Valuation & reconciliation', 'Click-owned stock only, at moving weighted average cost. Physical quantities are Inventory\'s; accounting value and postings are Finance\'s.',
    <DownloadButton api={inventory} path="valuation" filename="inventory-valuation.csv" />)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Kpis items={[{ label: 'Click-owned inventory value', value: money(d.total) },
        ...(d.reconciliation ? [{ label: 'Finance ledger (inventory account)', value: money(d.reconciliation.ledgerBalance) },
          { label: 'Difference', value: money(d.reconciliation.difference), tone: Number(d.reconciliation.difference) !== 0 ? 'alert' as const : 'good' as const }] : [])]} />
      {d.reconciliation && <Alert tone="info">{d.reconciliation.explanation}</Alert>}
      <Card title="Not Click-owned (held, not valued)" flush><DataTable rows={d.notClickOwned.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="None" columns={[
        { key: 'k', label: 'Owner', render: (r: any) => <><Owner kind={r.ownerKind} /> {r.ownerName}</> }, { key: 'u', label: 'Units', num: true, render: (r: any) => qty(r.units) },
        { key: 's', label: 'SKUs', num: true, render: (r: any) => r.skus }]} /></Card>
      <Card title={d.method} flush><DataTable rows={d.lines.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No Click-owned stock" columns={[
        { key: 's', label: 'Item', render: (r: any) => <><span className="mono">{r.sku}</span><div className="xs muted">{r.name}</div></> }, { key: 'w', label: 'Warehouse', render: (r: any) => r.warehouse },
        { key: 'q', label: 'Qty', num: true, render: (r: any) => qty(r.quantity) }, { key: 'c', label: 'Unit cost', num: true, render: (r: any) => money(r.unitCost) },
        { key: 'v', label: 'Value', num: true, render: (r: any) => money(r.value) }]} /></Card></div>; }}</Load></>;
}

export function Analytics() {
  const [days, setDays] = useState(90);
  const q = useI('analytics', { days });
  return <>{IT('Inventory analytics', 'Turnover, accuracy, shrinkage, aging, slow and dead stock, stockouts, overstock and utilization — each with its formula.',
    <select className="field__input" aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[30, 90, 180, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}</select>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Kpis items={[{ label: 'Click-owned value', value: money(d.clickInventoryValue) }, { label: 'Turnover (annual)', value: d.turnover ?? '—' },
        { label: 'Stock accuracy', value: d.stockAccuracyPct !== null ? `${d.stockAccuracyPct}%` : '—', hint: `${d.countedLines} lines counted` },
        { label: 'Shrinkage (period)', value: money(d.shrinkageValue), tone: Number(d.shrinkageValue) > 0 ? 'alert' : undefined },
        { label: 'Avg order → dispatch', value: d.avgFulfillmentHours !== null ? `${d.avgFulfillmentHours} h` : '—' }, { label: 'Stockouts', value: d.stockouts.length }, { label: 'Overstock', value: d.overstock.length }]} />
      <div className="grid grid--2">
        <Card title="Aging (Click-owned value)" flush><DataTable rows={d.aging.map((a: any) => ({ ...a, id: a.bucket }))} empty="No data" columns={[{ key: 'b', label: 'Age (days)', render: (a: any) => a.bucket },
          { key: 'v', label: 'Value', num: true, render: (a: any) => money(a.value) }]} /></Card>
        <Card title="Warehouse utilization" flush><DataTable rows={d.utilization.map((u: any) => ({ ...u, id: u.warehouse }))} columns={[{ key: 'w', label: 'Warehouse', render: (u: any) => u.name },
          { key: 'u', label: 'Units', num: true, render: (u: any) => qty(u.units) }, { key: 'p', label: 'Used', num: true, render: (u: any) => (u.utilizationPct !== null ? `${u.utilizationPct}%` : '—') }]} /></Card>
      </div>
      <div className="grid grid--2">
        <Card title="Slow-moving" actions={<DownloadButton api={inventory} path="analytics" query={{ section: 'slow_moving', days }} filename="slow-moving.csv" />} flush>
          <DataTable rows={d.slowMoving.map((r: any) => ({ ...r, id: r.sku }))} empty="None" columns={[{ key: 's', label: 'SKU', render: (r: any) => r.sku },
            { key: 'i', label: 'Idle', render: (r: any) => `${r.idleDays} d` }, { key: 'q', label: 'Qty', num: true, render: (r: any) => qty(r.quantity) }, { key: 'v', label: 'Value', num: true, render: (r: any) => money(r.value) }]} /></Card>
        <Card title="Dead stock" flush><DataTable rows={d.deadStock.map((r: any) => ({ ...r, id: r.sku }))} empty="None" columns={[{ key: 's', label: 'SKU', render: (r: any) => r.sku },
          { key: 'i', label: 'Idle', render: (r: any) => `${r.idleDays} d` }, { key: 'q', label: 'Qty', num: true, render: (r: any) => qty(r.quantity) }, { key: 'v', label: 'Value', num: true, render: (r: any) => money(r.value) }]} /></Card>
      </div>
      <Card title="ABC classes (90-day consumption value)" flush><DataTable rows={d.abc.map((r: any) => ({ ...r, id: r.sku }))} empty="No dispatches yet" columns={[{ key: 's', label: 'SKU', render: (r: any) => r.sku },
        { key: 'c', label: 'Class', render: (r: any) => <span className="chip">{r.class}</span> }, { key: 'v', label: 'Consumption value', num: true, render: (r: any) => money(r.value) }]} /></Card>
      <Card title="Definitions"><pre className="xs" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{d.definitions}</pre></Card></div>; }}</Load></>;
}

export function Exceptions() {
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState('open');
  const [page, setPage] = useState(1);
  const q = useI('exceptions', { status, kind: params.get('kind') || undefined, page });
  const detect = useAction(() => inventory.post('exceptions'), [IK], 'Checks run');
  const [res, setRes] = useState<any>(null);
  return <>{IT('Alerts & exceptions', 'Nothing is hidden or fixed silently: each exception has an owner, a status and a recorded resolution. Patterns are for review, not accusations.',
    <Button variant="outline" loading={detect.isPending} onClick={() => detect.mutate(undefined)}>Run checks now</Button>)}
    <Card flush><div className="toolbar"><select className="field__input" aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
      {['open', 'resolved', 'dismissed', 'all'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      {params.get('kind') && <Button variant="ghost" size="sm" onClick={() => setParams({})}>Clear filter: {humanize(params.get('kind')!)}</Button>}</div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} empty="No exceptions" columns={[
        { key: 'k', label: 'Exception', render: (x: any) => <><span className={`sev sev--${x.severity === 'critical' ? 'high' : x.severity}`} /> <strong className="small">{x.kindLabel}</strong><div className="xs muted mono">{x.number}{x.warehouse ? ` · ${x.warehouse}` : ''}</div></> },
        { key: 'd', label: 'Detail', render: (x: any) => <span className="small">{x.description}{x.resolution ? <div className="xs">Resolution: {x.resolution}</div> : null}</span> },
        { key: 't', label: 'Raised', render: (x: any) => <span className="xs">{fmtDateTime(x.createdAt)}</span> }, { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> },
        { key: 'a', label: '', render: (x: any) => x.status === 'open' && <Button size="sm" variant="ghost" onClick={() => setRes(x)}>Resolve</Button> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {res && <FormDialog title={`Resolve ${res.number}`} onClose={() => setRes(null)} submitLabel="Save"
      fields={[{ name: 'resolution', label: 'What was found and done', type: 'textarea', required: true }, { name: 'dismiss', label: 'Not an issue (dismiss)', type: 'checkbox' }]}
      onSubmit={(v) => inventory.post(`exceptions/${res.id}`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Settings() {
  const q = useI('settings');
  const lk = useI('lookups');
  const [tab, setTab] = useState<'policy' | 'uom' | 'reasons' | 'mapping'>('policy');
  const [dlg, setDlg] = useState('');
  return <>{IT('Inventory settings', 'Policy values, units and conversions, reason codes, warehouse types and store fulfillment mappings. Every change is audited.')}
    <Tabs value={tab} onChange={setTab} items={[{ value: 'policy', label: 'Policy' }, { value: 'uom', label: 'Units & conversions' }, { value: 'reasons', label: 'Reason codes' },
      { value: 'mapping', label: 'Store fulfillment' }]} />
    <Load q={q}>{() => { const d = q.data; return <>
      {tab === 'policy' && <Card title="Policy" actions={<Button size="sm" onClick={() => setDlg('policy')}>Edit</Button>}><dl className="kv">{Object.entries(d.policy).map(([k, v]: any) =>
        <div key={k} style={{ display: 'contents' }}><dt>{humanize(k.replace(/([A-Z])/g, '_$1').toLowerCase())}</dt><dd>{Array.isArray(v) ? v.join(', ') : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v || '—')}</dd></div>)}</dl></Card>}
      {tab === 'uom' && <div className="grid grid--2"><Card title="Units" flush><DataTable rows={d.uoms} columns={[{ key: 'c', label: 'Code', render: (u: any) => u.code }, { key: 'n', label: 'Name', render: (u: any) => u.name },
        { key: 'k', label: 'Kind', render: (u: any) => u.kind }, { key: 'd', label: 'Decimals', num: true, render: (u: any) => u.decimals }]} /></Card>
        <Card title="Conversions" actions={<Button size="sm" onClick={() => setDlg('conversion')}>Add</Button>} flush><DataTable rows={d.conversions} empty="None" columns={[{ key: 'i', label: 'Item', render: (c: any) => c.item },
          { key: 'f', label: 'Conversion', render: (c: any) => `1 ${c.from} = ${c.factor} ${c.to}` }, { key: 'a', label: 'Status', render: (c: any) => (c.active ? 'Active' : 'Superseded') }]} /></Card></div>}
      {tab === 'reasons' && <Card title="Reason codes" actions={<Button size="sm" onClick={() => setDlg('reason')}>Add</Button>} flush><DataTable rows={d.reasons.map((r: any) => ({ ...r, id: r.code }))} columns={[
        { key: 'c', label: 'Code', render: (r: any) => <span className="mono">{r.code}</span> }, { key: 'l', label: 'Label', render: (r: any) => r.label }, { key: 'a', label: 'Used for', render: (r: any) => r.applies.join(', ') },
        { key: 'e', label: 'Evidence', render: (r: any) => (r.evidence ? 'Required' : '') }]} /></Card>}
      {tab === 'mapping' && <Card title="Stores fulfilled from Click-held stock" actions={<Button size="sm" onClick={() => setDlg('mapping')}>Map a store</Button>} flush>
        <DataTable rows={d.storeMappings.map((m: any, i: number) => ({ ...m, id: String(i) }))} empty="No stores mapped — marketplace partners fulfil their own orders" columns={[
          { key: 's', label: 'Store', render: (m: any) => m.store }, { key: 'w', label: 'Warehouse', render: (m: any) => m.warehouse }, { key: 'o', label: 'Owner', render: (m: any) => m.owner }]} /></Card>}
      {dlg === 'policy' && <FormDialog title="Inventory policy" wide onClose={() => setDlg('')} initial={Object.fromEntries(Object.entries(d.policy).map(([k, v]) => [k.replace(/([A-Z])/g, '_$1').toLowerCase(), v]))}
        fields={[{ name: 'adjustment_approval_value', label: 'Adjustment approval at value', type: 'number', half: true }, { name: 'adjustment_approval_qty', label: '…or at quantity', type: 'number', half: true },
          { name: 'transfer_approval_value', label: 'Transfer approval at value', type: 'number', half: true }, { name: 'count_recount_pct', label: 'Recount above variance %', type: 'number', half: true },
          { name: 'reservation_hours', label: 'Reservation hold (hours)', type: 'number', half: true },
          { name: 'default_rotation', label: 'Default rotation', type: 'select', half: true, options: [{ value: 'fifo', label: 'FIFO' }, { value: 'fefo', label: 'FEFO' }] },
          { name: 'slow_moving_days', label: 'Slow-moving after (days)', type: 'number', half: true }, { name: 'dead_stock_days', label: 'Dead stock after (days)', type: 'number', half: true },
          { name: 'default_receiving_warehouse_id', label: 'Default receiving warehouse', type: 'select', options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
          { name: 'counter_not_approver', label: 'Counters may not submit others\' counts', type: 'checkbox' }, { name: 'receiver_not_adjuster', label: 'Receivers may not raise positive adjustments on what they received', type: 'checkbox' }]}
        onSubmit={(v) => inventory.patch('settings', v)} onDone={() => void q.refetch()} />}
      {dlg === 'conversion' && <FormDialog title="Unit conversion" onClose={() => setDlg('')} intro={<p className="small muted">Replaces the active conversion for the same pair; the old one is kept as history.</p>}
        fields={[{ name: 'from_uom_id', label: '1 of', type: 'select', required: true, half: true, options: d.uoms.map((u: any) => ({ value: u.id, label: u.code })) },
          { name: 'factor', label: '= factor', type: 'number', required: true, half: true }, { name: 'to_uom_id', label: 'of', type: 'select', required: true, half: true, options: d.uoms.map((u: any) => ({ value: u.id, label: u.code })) },
          { name: 'item_id', label: 'For item (blank = all)', type: 'select', half: true, options: (lk.data?.items ?? []).map((i: any) => ({ value: i.id, label: i.sku })) }]}
        onSubmit={(v) => inventory.post('settings', { ...v, kind: 'conversion' })} onDone={() => void q.refetch()} />}
      {dlg === 'reason' && <FormDialog title="Reason code" onClose={() => setDlg('')} fields={[{ name: 'code', label: 'Code', required: true, half: true }, { name: 'label', label: 'Label', required: true, half: true },
        { name: 'applies_to', label: 'Used for', type: 'multiselect', options: ['adjustment', 'damage', 'quarantine', 'disposal', 'return', 'count'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'requires_evidence', label: 'Evidence required', type: 'checkbox' }]} onSubmit={(v) => inventory.post('settings', { ...v, kind: 'reason' })} onDone={() => void q.refetch()} />}
      {dlg === 'mapping' && <FormDialog title="Map a store to Click-held stock" onClose={() => setDlg('')}
        intro={<Alert tone="warning">Only for stores whose goods Click actually holds (Click-owned stock, consignment or a fulfillment service). Marketplace partners keep fulfilling their own orders.</Alert>}
        fields={[{ name: 'store_id', label: 'Store id', required: true }, { name: 'warehouse_id', label: 'Warehouse', type: 'select', required: true, options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
          { name: 'owner_id', label: 'Stock owner (blank = Click)', type: 'select', options: (lk.data?.owners ?? []).map((o: any) => ({ value: o.id, label: o.name })) },
          { name: 'confirmation', label: 'Commercial basis (agreement reference)', required: true }]}
        onSubmit={(v) => inventory.post('settings', { ...v, kind: 'store_mapping' })} onDone={() => void q.refetch()} />}</>; }}</Load></>;
}
