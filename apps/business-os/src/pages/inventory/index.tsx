/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 6 — Inventory & Warehouse: home, items, stock, ledger, partner-owned stock, warehouses. */
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { inventory } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status, Tabs } from '../../components/ui';

export const IK = ['os', 'inventory'];
export const IT = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Inventory & Warehouse" root="/inventory" title={title} desc={desc} actions={actions} />;
export function useI<T = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<T>({ queryKey: [...IK, path, query], queryFn: () => inventory.get<T>(path, query), enabled });
}
export function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
export const tone = (s: string) => (['available', 'completed', 'received', 'posted', 'dispatched', 'closed', 'resolved', 'done', 'active', 'approved', 'reserved'].includes(s) ? 'approved'
  : ['damaged', 'expired', 'missing', 'rejected', 'cancelled', 'blocked', 'critical', 'backordered'].includes(s) ? 'rejected' : 'pending');
export const qty = (v: any, uom?: string) => (v === null || v === undefined ? '—' : `${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 3 })}${uom ? ` ${uom}` : ''}`);
export const OWNER: Record<string, string> = { click: 'Click-owned', partner: 'Partner-owned', consignment: 'Consignment', third_party: 'Third-party' };
export const Owner = ({ kind, name }: { kind: string; name?: string }) => <span className={`chip${kind === 'click' ? '' : ' chip--muted'}`} title={name}>{OWNER[kind] ?? kind}</span>;

export function InventoryLayout() { return <ModuleShell api={inventory} label="Inventory & Warehouse" root="/inventory" icon="warehouse" />; }

export function InventoryHome() {
  const q = useI('home');
  return <>{IT('Inventory & Warehouse', 'What we hold, where it is, whose it is, what is free to sell and what is moving. Partner-owned stock is never counted as Click inventory.',
    <Link to="/inventory/operator" className="btn btn--outline" style={{ textDecoration: 'none' }}><Icon name="scan" size={16} />Operator</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Card title="Inventory pulse"><Kpis items={[...d.inventory.map((k: any) => ({ label: k.label, value: qty(k.value), to: k.path,
        tone: ['damaged', 'expired', 'expiring'].includes(k.key) && Number(k.value) > 0 ? 'alert' as const : undefined })),
        ...(d.clickValue !== undefined ? [{ label: 'Click-owned inventory value', value: money(d.clickValue), to: '/inventory/valuation' }] : [])]} /></Card>
      <Card title="Warehouse pulse"><Kpis items={d.warehouse.map((k: any) => ({ label: k.label, value: qty(k.value), to: k.path }))} /></Card>
      <div className="grid grid--3">
        <Card title="Alerts & exceptions" flush>{!d.exceptions.length ? <p className="muted small" style={{ padding: 16 }}>No open exceptions.</p> :
          <ul className="list">{d.exceptions.map((x: any) => <li key={x.kind}><Link className="list-row" to={`/inventory/exceptions?kind=${x.kind}`}>
            <span className="grow small">{humanize(x.kind)}</span><span className="chip">{x.n}</span></Link></li>)}</ul>}</Card>
        <Card title="My work"><Kpis items={[{ label: 'Open tasks', value: d.myWork.tasks, to: '/inventory/operator' }, { label: 'My counts', value: d.myWork.counts, to: '/inventory/counts' },
          { label: 'My adjustments awaiting approval', value: d.myWork.adjustmentsWaiting, to: '/inventory/adjustments' }]} /></Card>
        <Card title="Units by owner"><dl className="kv">{d.ownership.map((o: any) => <div key={o.kind} style={{ display: 'contents' }}><dt>{OWNER[o.kind] ?? o.kind}</dt><dd>{qty(o.units)}</dd></div>)}</dl>
          <p className="xs muted">Only Click-owned stock carries value. Consignment, partner and third-party stock is held, not owned.</p></Card>
      </div></div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Items() {
  const [params, setParams] = useSearchParams();
  const [f, setF] = useState({ q: '', type: '', page: 1 });
  const q = useI('items', { q: f.q || undefined, type: f.type || undefined, page: f.page });
  const lk = useI('lookups');
  const open = params.get('open');
  return <>{IT('Items / SKUs', 'Inventory items. Catalog products link to the central catalog instead of copying it; operational items (packaging, spares, consumables) have their own SKU.',
    <><DownloadButton api={inventory} path="items" filename="inventory-items.csv" /><Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New item</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="SKU, name or barcode" aria-label="Search items" /></div>
      <select className="field__input" aria-label="Type" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value, page: 1 })}><option value="">All types</option>
        {(lk.data?.itemTypes ?? []).map((t: any) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(i: any) => setParams({ open: i.id })} empty="No items" columns={[
        { key: 's', label: 'SKU', render: (i: any) => <><strong className="mono">{i.sku}</strong><div className="small">{i.name}</div></> },
        { key: 't', label: 'Type', render: (i: any) => <span className="small">{i.typeLabel}{i.category ? ` · ${i.category}` : ''}</span> },
        { key: 'u', label: 'UOM', render: (i: any) => i.uom },
        { key: 'c', label: 'Control', render: (i: any) => <span className="row" style={{ gap: 4 }}>{i.batch && <span className="flag">batch</span>}{i.expiry && <span className="flag">expiry</span>}
          {i.serial && <span className="flag">serial</span>}{i.catalog && <span className="flag">catalog</span>}{i.abc && <span className="chip">{i.abc}</span>}</span> },
        { key: 'st', label: 'Storage', render: (i: any) => humanize(i.storage) }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {open && <ItemDrawer id={open} onClose={() => setParams({})} />}
    {params.get('new') === '1' && <FormDialog title="New inventory item" wide onClose={() => setParams({})} submitLabel="Create"
      intro={<p className="small muted">If this is a catalog product Click holds, link it (catalog product id) so name and barcode come from the catalog. Batch / serial control can't change after stock moves.</p>}
      initial={{ item_type: 'goods', storage: 'ambient', rotation: 'default' }}
      fields={[{ name: 'sku', label: 'SKU', required: true, half: true }, { name: 'name', label: 'Name', half: true },
        { name: 'item_type', label: 'Type', type: 'select', half: true, options: lk.data?.itemTypes ?? [] },
        { name: 'uom_id', label: 'Unit of measure', type: 'select', required: true, half: true, options: (lk.data?.uoms ?? []).map((u: any) => ({ value: u.id, label: `${u.code} — ${u.name}` })) },
        { name: 'category', label: 'Category', half: true }, { name: 'barcode', label: 'Internal barcode', half: true }, { name: 'gtin', label: 'GTIN / EAN', half: true },
        { name: 'catalog_product_id', label: 'Catalog product id (optional)', half: true },
        { name: 'storage', label: 'Storage', type: 'select', half: true, options: ['ambient', 'chilled', 'frozen'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'rotation', label: 'Rotation', type: 'select', half: true, options: [{ value: 'default', label: 'Policy default' }, { value: 'fifo', label: 'FIFO' }, { value: 'fefo', label: 'FEFO' }] },
        { name: 'shelf_life_days', label: 'Shelf life (days)', type: 'number', half: true }, { name: 'weight_kg', label: 'Weight (kg)', type: 'number', half: true },
        { name: 'track_batch', label: 'Batch / lot controlled', type: 'checkbox' }, { name: 'track_expiry', label: 'Expiry controlled (FEFO)', type: 'checkbox' },
        { name: 'track_serial', label: 'Serial controlled', type: 'checkbox' }, { name: 'hazardous', label: 'Hazardous', type: 'checkbox' }]}
      onSubmit={(v) => inventory.post('items', v)} onDone={(r: any) => setParams({ open: r.id })} />}</>;
}

function ItemDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useI(`items/${id}`);
  const lk = useI('lookups');
  const [dlg, setDlg] = useState('');
  const d = q.data;
  return <Dialog title={d ? `${d.sku} · ${d.name}` : 'Item'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><span className="chip">{d.typeLabel}</span><span className="small muted">{d.uom} · {humanize(d.storage)}{d.catalogProduct ? ` · catalog: ${d.catalogProduct.name} (${d.catalogProduct.store})` : ''}</span>
      {d.avgCost !== null && <span className="small">Average cost {money(d.avgCost)}</span>}</div>
    <Card title="By warehouse (Click-owned)" flush><DataTable rows={d.byWarehouse.map((w: any) => ({ ...w, id: w.warehouseId }))} empty="No stock or rules" columns={[
      { key: 'w', label: 'Warehouse', render: (w: any) => w.warehouse }, { key: 'o', label: 'On hand', num: true, render: (w: any) => qty(w.onHand) },
      { key: 'r', label: 'Reserved', num: true, render: (w: any) => qty(w.reserved) }, { key: 'a', label: 'Available', num: true, render: (w: any) => <strong>{qty(w.available)}</strong> },
      { key: 'i', label: 'Inbound', num: true, render: (w: any) => qty(w.inbound) }]} /></Card>
    <Card title="Stock by location, owner and state" flush><DataTable rows={d.balances} empty="No stock" columns={[
      { key: 'l', label: 'Location', render: (b: any) => <span className="mono small">{b.warehouse}/{b.location}</span> }, { key: 'o', label: 'Owner', render: (b: any) => <Owner kind={b.ownerKind} name={b.owner} /> },
      { key: 'b', label: 'Batch', render: (b: any) => <span className="small">{b.batch || '—'}{b.expiry ? ` · exp ${fmtDate(b.expiry)}` : ''}</span> },
      { key: 's', label: 'State', render: (b: any) => <Status value={tone(b.state)} label={humanize(b.state)} /> }, { key: 'q', label: 'Qty', num: true, render: (b: any) => qty(b.quantity) }]} /></Card>
    <div className="grid grid--2">
      <Card title="Reorder rules" actions={<Button size="sm" variant="outline" onClick={() => setDlg('policy')}>Set rule</Button>} flush><DataTable rows={d.policies} empty="No rules" columns={[
        { key: 'w', label: 'Warehouse', render: (p: any) => p.warehouse }, { key: 'r', label: 'Reorder at', num: true, render: (p: any) => qty(p.reorderPoint) },
        { key: 's', label: 'Safety', num: true, render: (p: any) => qty(p.safetyStock) }, { key: 'm', label: 'Min / max', render: (p: any) => `${qty(p.min)} / ${qty(p.max)}` },
        { key: 'l', label: 'Lead time', render: (p: any) => `${p.leadTimeDays} d` }]} /></Card>
      <Card title="Forecast (estimate)"><dl className="kv"><dt>Basis</dt><dd className="small">{d.forecast.basis}</dd><dt>Daily (28 / 90 d)</dt><dd>{d.forecast.daily28} / {d.forecast.daily90}</dd>
        <dt>Trend</dt><dd>{d.forecast.trend}</dd><dt>Next {d.forecast.horizonDays} days</dt><dd>{d.forecast.forecastUnits} (estimate)</dd>
        <dt>Projected stockout</dt><dd>{d.forecast.projectedStockout ? fmtDate(d.forecast.projectedStockout) : '—'}</dd><dt>Confidence</dt><dd>{d.forecast.confidence}</dd></dl></Card>
    </div>
    {d.serials.length > 0 && <Card title="Serial numbers" flush><DataTable rows={d.serials.map((s: any) => ({ ...s, id: s.serial }))} columns={[{ key: 's', label: 'Serial', render: (s: any) => <span className="mono">{s.serial}</span> },
      { key: 'st', label: 'Status', render: (s: any) => humanize(s.status) }, { key: 'l', label: 'Location', render: (s: any) => s.location ?? '—' }]} /></Card>}
    <Card title="Recent movements" actions={<Link to={`/inventory/ledger?item=${d.id}`}>Full ledger</Link>} flush><MovesTable rows={d.recentMoves} /></Card>
    {dlg === 'policy' && <FormDialog title="Reorder rule" onClose={() => setDlg('')} initial={{ lead_time_days: 7 }}
      fields={[{ name: 'warehouse_id', label: 'Warehouse (blank = all)', type: 'select', options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.code })) },
        { name: 'reorder_point', label: 'Reorder point', type: 'number', required: true, half: true }, { name: 'safety_stock', label: 'Safety stock', type: 'number', half: true },
        { name: 'min_qty', label: 'Minimum', type: 'number', half: true }, { name: 'max_qty', label: 'Maximum', type: 'number', half: true },
        { name: 'lead_time_days', label: 'Lead time (days)', type: 'number', half: true }]}
      onSubmit={(v) => inventory.post(`items/${id}/policy`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

export function MovesTable({ rows }: { rows: any[] }) {
  return <DataTable rows={rows} empty="No movements" columns={[
    { key: 't', label: 'When', render: (m: any) => <span className="xs">{fmtDateTime(m.at)}</span> },
    { key: 'k', label: 'Movement', render: (m: any) => <><strong className="small">{m.kindLabel}</strong><div className="xs muted mono">{m.sku}{m.batch ? ` · ${m.batch}` : ''}</div></> },
    { key: 'q', label: 'Qty', num: true, render: (m: any) => qty(m.quantity, m.uom) },
    { key: 'f', label: 'From → to', render: (m: any) => <span className="xs mono">{m.from ? `${m.from} (${m.fromState})` : 'in'} → {m.to ? `${m.to} (${m.toState})` : 'out'}</span> },
    { key: 'o', label: 'Owner', render: (m: any) => <span className="xs">{m.owner}{m.toOwner ? ` → ${m.toOwner}` : ''}</span> },
    { key: 'r', label: 'Reference / reason', render: (m: any) => <span className="xs">{m.reference}{m.reason ? ` · ${humanize(m.reason)}` : ''}{m.note ? <div className="muted">{m.note}</div> : null}</span> },
    { key: 'u', label: 'By', render: (m: any) => <span className="xs">{m.user}{m.approved ? ' ✓ approved' : ''}{m.journal ? ` · ${m.journal}` : ''}</span> },
    ...(rows.some((m) => m.value !== undefined) ? [{ key: 'v', label: 'Value', num: true, render: (m: any) => money(m.value) }] : [])]} />;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Stock() {
  const [params] = useSearchParams();
  const lk = useI('lookups');
  const [f, setF] = useState({ q: params.get('q') ?? '', warehouse: '', state: '', owner_kind: '', group: '', page: 1 });
  const query = { q: f.q || undefined, warehouse: f.warehouse || undefined, state: f.state || undefined, owner_kind: f.owner_kind || undefined, group: f.group || undefined, page: f.page };
  const q = useI('stock', query);
  return <>{IT('Stock by SKU & location', 'Every quantity has an owner, a location and a state. Available = on hand (available state) − reservations.',
    <DownloadButton api={inventory} path="stock" query={query} filename="stock.csv" />)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="SKU, bin or batch" aria-label="Search stock" /></div>
      <select className="field__input" aria-label="Warehouse" value={f.warehouse} onChange={(e) => setF({ ...f, warehouse: e.target.value, page: 1 })}><option value="">All warehouses</option>
        {(lk.data?.warehouses ?? []).map((w: any) => <option key={w.id} value={w.id}>{w.code}</option>)}</select>
      <select className="field__input" aria-label="State" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value, page: 1 })}><option value="">All states</option>
        {(lk.data?.states ?? []).map((s: any) => <option key={s.value} value={s.value}>{s.label}</option>)}</select>
      <select className="field__input" aria-label="Owner" value={f.owner_kind} onChange={(e) => setF({ ...f, owner_kind: e.target.value, page: 1 })}><option value="">All owners</option>
        {Object.entries(OWNER).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      <select className="field__input" aria-label="Group" value={f.group} onChange={(e) => setF({ ...f, group: e.target.value, page: 1 })}><option value="">By location</option><option value="sku">By SKU</option></select></div>
      <Load q={q}>{() => f.group === 'sku' ? <DataTable rows={q.data.results.map((r: any, i: number) => ({ ...r, id: `${r.itemId}-${r.ownerKind}-${r.state}-${i}` }))} empty="No stock" columns={[
        { key: 's', label: 'SKU', render: (r: any) => <><strong className="mono">{r.sku}</strong><div className="small">{r.name}</div></> },
        { key: 'o', label: 'Owner', render: (r: any) => <Owner kind={r.ownerKind} /> }, { key: 'st', label: 'State', render: (r: any) => <Status value={tone(r.state)} label={humanize(r.state)} /> },
        { key: 'q', label: 'Quantity', num: true, render: (r: any) => qty(r.quantity, r.uom) }]} /> : <><DataTable rows={q.data.results} empty="No stock" columns={[
        { key: 's', label: 'SKU', render: (b: any) => <><Link to={`/inventory/items?open=${b.itemId}`} className="mono"><strong>{b.sku}</strong></Link><div className="small">{b.name}</div></> },
        { key: 'l', label: 'Location', render: (b: any) => <span className="mono small">{b.warehouse}/{b.location}</span> }, { key: 'o', label: 'Owner', render: (b: any) => <Owner kind={b.ownerKind} name={b.owner} /> },
        { key: 'b', label: 'Batch / expiry', render: (b: any) => <span className="small">{b.batch || '—'}{b.expiry ? ` · ${fmtDate(b.expiry)}` : ''}</span> },
        { key: 'st', label: 'State', render: (b: any) => <Status value={tone(b.state)} label={humanize(b.state)} /> }, { key: 'q', label: 'Qty', num: true, render: (b: any) => qty(b.quantity, b.uom) },
        ...(q.data.results.some((b: any) => b.value !== undefined) ? [{ key: 'v', label: 'Value', num: true, render: (b: any) => money(b.value) }] : [])]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card></>;
}

export function Ledger() {
  const [params] = useSearchParams();
  const [f, setF] = useState({ q: params.get('q') ?? '', kind: '', reference: '', page: 1 });
  const query = { q: f.q || undefined, kind: f.kind || undefined, reference: f.reference || undefined, item: params.get('item') || undefined, page: f.page };
  const q = useI('ledger', query);
  return <>{IT('Stock ledger', 'The immutable movement history. Nothing is ever edited or deleted — corrections are new movements, each with who, why, the source document and approval.',
    <DownloadButton api={inventory} path="ledger" query={query} filename="stock-ledger.csv" />)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="SKU, batch or serial" aria-label="Search ledger" /></div>
      <input className="field__input" placeholder="Reference (PO-, TO-, FO-…)" aria-label="Reference" value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value, page: 1 })} />
      <select className="field__input" aria-label="Movement" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, page: 1 })}><option value="">All movements</option>
        {['opening', 'receipt', 'putaway', 'move', 'pick', 'dispatch', 'transfer_out', 'transfer_in', 'return_in', 'supplier_return', 'adjustment', 'count', 'state', 'expiry', 'disposal', 'ownership'].map((k) =>
          <option key={k} value={k}>{humanize(k)}</option>)}</select></div>
      <Load q={q}>{() => <><MovesTable rows={q.data.results} /><Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card></>;
}

export function PartnerStock() {
  const [s, setS] = useState('');
  const q = useI('partner-stock', { q: s || undefined });
  return <>{IT('Partner-owned stock', 'Marketplace stock figures managed by partners in the catalog. Visibility only: partner-owned, never Click inventory, never Click asset value.')}
    <Alert tone="info">Click is the marketplace here. These quantities belong to the stores; Click doesn't count, value or adjust them.</Alert>
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={s} onChange={(e) => setS(e.target.value)} placeholder="Product or store" aria-label="Search partner stock" /></div></div>
      <Load q={q}>{() => <DataTable rows={q.data.results.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No partner-managed stock figures" columns={[
        { key: 'p', label: 'Product', render: (r: any) => r.product }, { key: 's', label: 'Store', render: (r: any) => <>{r.store}<div className="xs muted">{r.city}</div></> },
        { key: 'u', label: 'Units (partner-reported)', num: true, render: (r: any) => qty(r.units) }, { key: 'a', label: 'Selling', render: (r: any) => (r.available ? 'Yes' : 'Paused') },
        { key: 'o', label: 'Owner', render: (r: any) => <span className="chip chip--muted">{r.owner}{r.heldByClick ? ' · also held by Click' : ''}</span> }]} />}</Load></Card></>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Warehouses() {
  const [params, setParams] = useSearchParams();
  const q = useI('warehouses');
  const lk = useI('lookups');
  const open = params.get('open');
  return <>{IT('Warehouses & locations', 'Facilities with explicit ownership and operator. Warehouse → zone → aisle → rack → shelf → bin; access follows the branch / region each warehouse belongs to.',
    <Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New warehouse</Button>)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} onRow={(w: any) => setParams({ open: w.id })} empty="No warehouses" columns={[
      { key: 'n', label: 'Warehouse', render: (w: any) => <><strong>{w.name}</strong><div className="xs muted mono">{w.code} · {w.type} · {w.branch}</div></> },
      { key: 'o', label: 'Ownership / operator', render: (w: any) => <span className="small">{w.ownershipLabel}<div className="xs muted">{w.operatorLabel}{w.operatorName ? ` — ${w.operatorName}` : ''}</div></span> },
      { key: 'm', label: 'Manager', render: (w: any) => w.manager ?? '—' }, { key: 'u', label: 'Units / capacity', num: true, render: (w: any) => `${qty(w.units)}${w.capacity ? ` / ${qty(w.capacity)}` : ''}` },
      { key: 's', label: 'Status', render: (w: any) => <Status value={tone(w.status)} label={humanize(w.status)} /> }]} /></Card>}</Load>
    {open && <WarehouseDrawer id={open} onClose={() => setParams({})} />}
    {params.get('new') === '1' && <NewWarehouse lk={lk.data} onClose={() => setParams({})} onDone={(r: any) => setParams({ open: r.id })} />}</>;
}

function NewWarehouse({ lk, onClose, onDone }: { lk: any; onClose: () => void; onDone: (r: any) => void }) {
  return <FormDialog title="New warehouse" wide onClose={onClose} submitLabel="Create" initial={{ ownership: 'click_owned', operator: 'click' }}
    intro={<p className="small muted">Receiving, staging, dispatch, quarantine, returns and transit areas are created automatically. A partner or 3PL facility is not a Click asset.</p>}
    fields={[{ name: 'code', label: 'Code (blank = automatic)', half: true }, { name: 'name', label: 'Name', required: true, half: true },
      { name: 'type_id', label: 'Type', type: 'select', required: true, half: true, options: (lk?.types ?? []).map((t: any) => ({ value: t.id, label: t.name })) },
      { name: 'org_unit_id', label: 'Branch / region', type: 'select', required: true, half: true, options: (lk?.units ?? []).map((u: any) => ({ value: u.id, label: u.name })) },
      { name: 'ownership', label: 'Ownership', type: 'select', half: true, options: [['click_owned', 'Click-owned'], ['leased', 'Leased by Click'], ['partner', 'Partner facility'], ['third_party', 'Third-party (3PL)']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'operator', label: 'Operated by', type: 'select', half: true, options: [['click', 'Click'], ['partner', 'A partner'], ['third_party', 'A 3PL']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'operator_name', label: 'Operator name (partner / 3PL)', half: true }, { name: 'capacity_units', label: 'Capacity (units)', type: 'number', half: true },
      { name: 'city', label: 'City', half: true }, { name: 'state', label: 'State', half: true }, { name: 'address', label: 'Address' }, { name: 'operating_hours', label: 'Operating hours' }]}
    onSubmit={(v) => inventory.post('warehouses', v)} onDone={onDone} />;
}

function WarehouseDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useI(`warehouses/${id}`);
  const [add, setAdd] = useState(false);
  const [tab, setTab] = useState<'storage' | 'areas'>('storage');
  const d = q.data;
  return <Dialog title={d ? `${d.code} · ${d.name}` : 'Warehouse'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <dl className="kv"><dt>Type / branch</dt><dd>{d.type} · {d.branch}</dd><dt>Ownership</dt><dd>{d.ownershipLabel} — {d.operatorLabel}{d.operatorName ? ` (${d.operatorName})` : ''}</dd>
      <dt>Address</dt><dd>{d.address} {d.city} {d.state}</dd><dt>Hours</dt><dd>{d.operatingHours || '—'}</dd><dt>Units / capacity</dt><dd>{qty(d.units)} / {d.capacity ? qty(d.capacity) : '—'}</dd></dl>
    <div className="row"><Tabs value={tab} onChange={setTab} items={[{ value: 'storage', label: 'Storage locations' }, { value: 'areas', label: 'Operational areas' }]} />
      <span className="grow" /><Button size="sm" onClick={() => setAdd(true)}><Icon name="plus" size={14} />Location</Button></div>
    <Card flush><DataTable rows={d.locations.filter((l: any) => (tab === 'storage') === ['zone', 'aisle', 'rack', 'shelf', 'bin'].includes(l.kind))} empty="No locations" columns={[
      { key: 'c', label: 'Code', render: (l: any) => <span className="mono">{l.code}</span> }, { key: 'k', label: 'Kind', render: (l: any) => humanize(l.kind) },
      { key: 'b', label: 'Barcode', render: (l: any) => <span className="mono xs">{l.barcode}</span> }, { key: 't', label: 'Rules', render: (l: any) => <span className="xs">{l.temperature || ''}{l.hazardous ? ' · hazardous ok' : ''}</span> },
      { key: 'u', label: 'Units', num: true, render: (l: any) => qty(l.units) }]} /></Card>
    {add && <FormDialog title="New location" onClose={() => setAdd(false)} initial={{ kind: 'bin' }}
      fields={[{ name: 'kind', label: 'Kind', type: 'select', half: true, options: ['zone', 'aisle', 'rack', 'shelf', 'bin'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'code', label: 'Code (e.g. A-02-03)', required: true, half: true },
        { name: 'parent_id', label: 'Inside', type: 'select', options: d.locations.filter((l: any) => ['zone', 'aisle', 'rack', 'shelf'].includes(l.kind)).map((l: any) => ({ value: l.id, label: l.code })) },
        { name: 'temperature', label: 'Temperature', type: 'select', half: true, options: ['ambient', 'chilled', 'frozen'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'capacity_units', label: 'Capacity', type: 'number', half: true }, { name: 'hazardous_allowed', label: 'Approved for hazardous goods', type: 'checkbox' }]}
      onSubmit={(v) => inventory.post(`warehouses/${id}/locations`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

export const _unused = useAction;
