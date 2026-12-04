/* eslint-disable @typescript-eslint/no-explicit-any */
/** Locations & Branches: the place master. Location ≠ branch; ownership is explicit; changes go through approval. */
import { Fragment, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { locationsApi as api } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status, Tabs } from '../../components/ui';

const K = ['os', 'locations'];
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Locations & Branches" root="/locations" title={title} desc={desc} actions={actions} />;
function useL<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
const tone = (s: string) => (['active', 'verified', 'applied', 'approved', 'complete', 'done', 'operating', 'open', 'ready', 'approved_for_launch'].includes(s) ? 'approved'
  : ['closed', 'decommissioned', 'archived', 'rejected', 'expired', 'temporarily_closed', 'suspended', 'failed', 'not_ready', 'down', 'critical', 'high'].includes(s) ? 'rejected' : 'pending');
function useOpen() {
  const [params, setParams] = useSearchParams();
  return { params, open: params.get('open'), show: (id: string) => setParams({ open: id }), close: () => setParams({}), set: setParams };
}
const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const hours = (w: any) => DAYS.map((d) => `${d.slice(0, 2)} ${(w?.[d] ?? []).map((s: any) => s.join('–')).join(', ') || 'closed'}`).join(' · ');

export function LocationsLayout() { return <ModuleShell api={api} label="Locations & Branches" root="/locations" icon="pin" />; }

export function LocationsHome() {
  const q = useL('home');
  return <>{T('Locations & Branches', 'Where Click operates, what exists at each place, who is responsible and its status. A location is not automatically a Click branch — or Click-owned.')}
    <Load q={q}>{() => { const d = q.data; const sum = (o: any) => Object.values(o).reduce((a: number, b: any) => a + Number(b), 0) as number; return <div className="stack">
      <Kpis items={[{ label: 'Locations', value: sum(d.locations), hint: `${d.locations.active ?? 0} active · ${d.locations.planned ?? 0} planned` },
        { label: 'Branches', value: sum(d.branches), hint: `${d.branches.active ?? 0} active · ${d.branches.under_setup ?? 0} in setup` },
        { label: 'Temporarily closed', value: d.branches.temporarily_closed ?? 0 }, { label: 'Requests awaiting approval', value: d.pendingRequests }]} />
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone}><a href={a.link}>{a.label}</a></Alert>)}</Card>}
      <div className="grid grid--2">
        <Card title="Ownership / operating model" flush><DataTable rows={Object.entries(d.byOwnership).map(([k, v]) => ({ id: k, k, v }))} empty="No locations" columns={[
          { key: 'k', label: 'Model', render: (r: any) => humanize(r.k) }, { key: 'v', label: 'Locations', num: true, render: (r: any) => r.v }]} /></Card>
        <Card title="Branches launching" flush><DataTable rows={d.launching} empty="Nothing in setup" columns={[
          { key: 'n', label: 'Branch', render: (b: any) => <><strong>{b.name}</strong><div className="xs muted mono">{b.code}</div></> },
          { key: 'r', label: 'Readiness', render: (b: any) => <Status value={tone(b.readiness.level)} label={`${b.readiness.overall}% · ${humanize(b.readiness.level)}`} /> }]} /></Card></div>
      {d.expiring?.length > 0 && <Card title="Expiring within 30 days" flush><DataTable rows={d.expiring} columns={[{ key: 'l', label: 'Location', render: (r: any) => r.name },
        { key: 'k', label: 'What', render: (r: any) => `${r.label} ${r.what}` }, { key: 'd', label: 'Date', render: (r: any) => `${fmtDate(r.date)} (${r.daysLeft} d)` }]} /></Card>}
    </div>; }}</Load></>;
}

export function LocationsList() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', status: '', category: '', ownership: '', page: 1 });
  const q = useL('locations', { q: f.q || undefined, status: f.status || undefined, category: f.category || undefined, ownership: f.ownership || undefined, page: f.page });
  const lk = useL('lookups');
  return <>{T('Locations', 'One record per physical place. Warehouses, supply nodes and partner sites stay in their modules and are linked here.',
    <><DownloadButton api={api} path="locations" filename="locations.csv" /><Button onClick={() => o.set({ new: '1' })}><Icon name="plus" size={16} />New location</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Code, name, city, PIN, branch code" aria-label="Search locations" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">Any status</option>
        {['planned', 'pending_approval', 'active', 'restricted', 'unavailable', 'maintenance', 'renovation', 'closed', 'decommissioned'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      <select className="field__input" aria-label="Category" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value, page: 1 })}><option value="">Any category</option>
        {['corporate', 'commerce', 'logistics', 'services', 'operations', 'partner', 'other'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      <select className="field__input" aria-label="Ownership" value={f.ownership} onChange={(e) => setF({ ...f, ownership: e.target.value, page: 1 })}><option value="">Any ownership</option>
        {(lk.data?.ownership ?? []).map((x: any) => <option key={x.value} value={x.value}>{x.label}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(x: any) => o.show(x.id)} empty="No locations" columns={[
        { key: 'n', label: 'Location', render: (x: any) => <><strong>{x.name}</strong><div className="xs muted mono">{x.code} · {x.type}</div></> },
        { key: 'c', label: 'City', render: (x: any) => <>{x.city}<div className="xs muted">{x.postalCode}</div></> },
        { key: 'o', label: 'Ownership', render: (x: any) => <>{x.ownershipLabel}{x.operator && <div className="xs muted">{x.operator}</div>}</> },
        { key: 'b', label: 'Branches', num: true, render: (x: any) => x.branches }, { key: 'l', label: 'Linked', render: (x: any) => <span className="xs">{x.linked.map(humanize).join(', ') || '—'}</span> },
        { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={x.statusLabel} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <Location360 id={o.open} onClose={o.close} />}
    {o.params.get('new') === '1' && <NewLocation onClose={o.close} onDone={(r: any) => o.show(r.id)} />}</>;
}

function NewLocation({ onClose, onDone }: { onClose: () => void; onDone: (r: any) => void }) {
  const lk = useL('lookups');
  const [msg, setMsg] = useState<any>(null);
  return <FormDialog title="New location" wide onClose={onClose} submitLabel="Create (sent for approval)" initial={{ country: 'IN', ownership: 'click_leased' }}
    intro={<>{msg?.duplicates?.length > 0 && <Alert tone="warning">Possible duplicates: {msg.duplicates.map((x: any) => `${x.code} ${x.name} (${x.why.join(', ')})`).join('; ')}. Tick “not a duplicate” to continue.</Alert>}
      <p className="small muted">A new location becomes active only after someone else approves it. Ownership must be explicit — partner-operated places stay partner places.</p></>}
    fields={[{ name: 'name', label: 'Name', required: true }, { name: 'location_type_id', label: 'Type', type: 'select', required: true, half: true, options: (lk.data?.types ?? []).map((t: any) => ({ value: t.id, label: `${t.name} (${t.category})` })) },
      { name: 'ownership', label: 'Ownership / operating model', type: 'select', required: true, half: true, options: lk.data?.ownership ?? [] },
      { name: 'operator_partner_id', label: 'Operating partner (if partner-owned / operated)', type: 'select', options: (lk.data?.partners ?? []).map((p: any) => ({ value: p.id, label: p.name })) },
      { name: 'address_line1', label: 'Address line 1', required: true }, { name: 'address_line2', label: 'Address line 2', half: true }, { name: 'landmark', label: 'Landmark', half: true },
      { name: 'area', label: 'Area / locality', half: true }, { name: 'city', label: 'City', required: true, half: true }, { name: 'district', label: 'District', half: true },
      { name: 'state', label: 'State', half: true }, { name: 'postal_code', label: 'PIN code', half: true },
      { name: 'geo_area_id', label: 'Geographic area', type: 'select', half: true, options: (lk.data?.geoAreas ?? []).filter((g: any) => ['city', 'area'].includes(g.level)).map((g: any) => ({ value: g.id, label: g.name })) },
      { name: 'latitude', label: 'Latitude', half: true }, { name: 'longitude', label: 'Longitude', half: true },
      { name: 'org_unit_id', label: 'Responsible unit (organizational)', type: 'select', half: true, options: lk.data?.units ?? [] },
      { name: 'cost_center_id', label: 'Cost center (Finance reference)', type: 'select', half: true, options: lk.data?.costCenters ?? [] },
      { name: 'phone', label: 'Main phone', half: true }, { name: 'email', label: 'Email', type: 'email', half: true },
      { name: 'is_temporary', label: 'Temporary site', type: 'checkbox' }, { name: 'temporary_until', label: 'Temporary until', type: 'date', half: true },
      { name: 'reason', label: 'Why this location', required: true }, { name: 'confirm_not_duplicate', label: 'I checked the matches — this is a different place', type: 'checkbox' }]}
    onSubmit={async (v) => { try { return await api.post('locations', v); } catch (e: any) { if (e.code === 'possible_duplicate') setMsg(e.details); throw e; } }} onDone={onDone} />;
}

function Location360({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useL(`locations/${id}`);
  const lk = useL('lookups');
  const [tab, setTab] = useState('overview');
  const [dlg, setDlg] = useState('');
  const [svc, setSvc] = useState<any>(null);
  const d = q.data;
  const toggle = useAction((v: any) => api.post(`locations/${id}/services`, v), [K], 'Service updated');
  const check = async (s: string) => setSvc(await api.get(`locations/${id}/serviceability`, { service: s }));
  return <Dialog title={d ? `${d.name} · ${d.code}` : 'Location'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} /><span className="chip">{d.type}</span><span className="chip">{d.ownershipLabel}</span>
      {d.operator && <span className="chip">Operated by {d.operator}</span>}{d.isTemporary && <span className="chip">Temporary until {fmtDate(d.temporaryUntil)}</span>}
      {d.mergedInto && <span className="chip">Merged into {d.mergedInto}</span>}<span className="xs muted">v{d.version} · {d.source}</span></div>
    <Tabs value={tab} onChange={setTab} items={['overview', 'branches', 'services', 'hours', 'facilities', 'partners', 'compliance', 'performance', 'history'].map((v) => ({ value: v, label: humanize(v) }))} />
    {tab === 'overview' && <div className="stack">
      <dl className="kv"><dt>Address</dt><dd>{[d.address.addressLine1, d.address.addressLine2, d.landmark, d.area, d.city, d.district, d.state, d.address.postalCode].filter(Boolean).join(', ')}</dd>
        <dt>Coordinates</dt><dd>{d.latitude ? `${d.latitude}, ${d.longitude}` : 'Not set'} · {d.timezone}</dd><dt>Geographic area</dt><dd>{d.geoArea ?? '—'}</dd>
        <dt>Organization</dt><dd>{d.orgUnit ?? '—'}{d.businessUnit ? ` · BU ${d.businessUnit}` : ''}</dd><dt>Owner</dt><dd>{d.owner ?? '—'}</dd>
        <dt>Managers</dt><dd>{d.managers.filter((m: any) => m.current).map((m: any) => `${m.roleLabel}: ${m.user}${m.kind !== 'primary' ? ` (${m.kind})` : ''}`).join(' · ') || 'None'}</dd>
        <dt>Contact</dt><dd>{d.phone} {d.email}</dd><dt>Capabilities</dt><dd>{d.capabilities.map(humanize).join(', ') || '—'}</dd>
        <dt>Coverage</dt><dd>{d.coverage.radiusKm ? `${d.coverage.radiusKm} km` : ''} {d.coverage.cities.join(', ')} {d.coverage.postcodes.join(', ')}{!d.coverage.radiusKm && !d.coverage.cities.length && !d.coverage.postcodes.length ? 'Not set' : ''}</dd>
        <dt>Finance references</dt><dd>{d.costCenter ?? '—'} {d.profitCenter}</dd>
        {d.inventoryLink && <><dt>Inventory</dt><dd>{d.inventoryLink.warehouse} — {d.inventoryLink.note}</dd></>}
        {d.safety && <><dt>Safety (restricted)</dt><dd className="xs">{JSON.stringify(d.safety)}</dd></>}</dl>
      <div className="row row--wrap"><Button size="sm" variant="outline" onClick={() => setDlg('change')}>Request change (address / ownership / coverage / status)</Button>
        <Button size="sm" variant="outline" onClick={() => setDlg('manager')}>Assign manager</Button><Button size="sm" variant="ghost" onClick={() => setDlg('impact')}>Closure impact</Button></div></div>}
    {tab === 'branches' && <Card flush><DataTable rows={d.branchesFull} empty="No branch here — a location can exist without being a branch" columns={[
      { key: 'n', label: 'Branch', render: (b: any) => <a href={`/locations/branches?open=${b.id}`}><strong>{b.name}</strong></a> }, { key: 'c', label: 'Code', render: (b: any) => <span className="mono xs">{b.code}</span> },
      { key: 's', label: 'Status', render: (b: any) => <Status value={tone(b.status)} label={b.statusLabel} /> }]} /></Card>}
    {tab === 'services' && <div className="stack">
      <Card title="Services at this location" actions={<Button size="sm" onClick={() => setDlg('service')}>Add service</Button>} flush><DataTable rows={d.services} empty="No services — nothing is exposed just because the place exists" columns={[
        { key: 's', label: 'Service', render: (s: any) => <><strong>{s.label}</strong>{s.branch && <div className="xs muted">{s.branch}</div>}</> },
        { key: 'a', label: 'Active', render: (s: any) => <Status value={s.active ? 'approved' : 'pending'} label={s.active ? 'Enabled' : 'Disabled'} /> },
        { key: 'p', label: 'Period', render: (s: any) => <span className="xs">{fmtDate(s.startsOn)} – {fmtDate(s.endsOn)}</span> },
        { key: 'x', label: '', render: (s: any) => <span className="row" style={{ gap: 4 }}><Button size="sm" variant="ghost" onClick={() => toggle.mutate({ service: s.service, isActive: !s.active })}>{s.active ? 'Disable' : 'Enable'}</Button>
          <Button size="sm" variant="ghost" onClick={() => void check(s.service)}>Can it serve now?</Button></span> }]} /></Card>
      {svc && <Alert tone={svc.available ? 'success' : 'warning'}>{humanize(svc.service)}: {svc.available ? 'available now' : 'not available now'} — {svc.checks.map((c: any) => `${c.ok ? '✓' : '✕'} ${c.detail}`).join(' · ')}</Alert>}
      {d.blackouts.length > 0 && <Card title="Blackouts" flush><DataTable rows={d.blackouts} columns={[{ key: 'k', label: 'Kind', render: (b: any) => `${humanize(b.kind)}${b.service ? ` · ${humanize(b.service)}` : ' · whole location'}` },
        { key: 'r', label: 'Reason', render: (b: any) => b.reason }, { key: 'p', label: 'Period', render: (b: any) => <span className="xs">{fmtDateTime(b.from)} – {b.to ? fmtDateTime(b.to) : 'open'}</span> }]} /></Card>}
      <Button size="sm" variant="outline" onClick={() => setDlg('blackout')}>Add blackout / suspension</Button></div>}
    {tab === 'hours' && <div className="stack">
      <p className="small">Today: {d.todayHours === null ? 'no hours set' : d.todayHours.length ? d.todayHours.map((s: any) => s.join('–')).join(', ') : 'closed'}</p>
      <Card title="Schedules" actions={<Button size="sm" onClick={() => setDlg('hours')}>Set hours</Button>} flush><DataTable rows={d.schedules} empty="No schedules" columns={[
        { key: 'p', label: 'For', render: (s: any) => `${humanize(s.purpose)} · ${s.kind}${s.branch ? ` · ${s.branch}` : ''}` }, { key: 'w', label: 'Hours', render: (s: any) => <span className="xs">{hours(s.weekly)}</span> },
        { key: 'v', label: 'Valid', render: (s: any) => <span className="xs">{fmtDate(s.validFrom)} – {fmtDate(s.validTo)}</span> }]} /></Card>
      <Card title="Upcoming holidays" actions={<Button size="sm" variant="ghost" onClick={() => setDlg('holiday')}>Add closure</Button>} flush><DataTable rows={d.holidays.map((h: any, i: number) => ({ ...h, id: String(i) }))} empty="None"
        columns={[{ key: 'd', label: 'Date', render: (h: any) => fmtDate(h.date) }, { key: 'n', label: 'Holiday', render: (h: any) => h.name }, { key: 's', label: 'Scope', render: (h: any) => h.scope }]} /></Card></div>}
    {tab === 'facilities' && <div className="stack">
      <Card title="Buildings, floors, rooms & areas" actions={<Button size="sm" onClick={() => setDlg('facility')}>Add</Button>} flush><DataTable rows={d.facilities} empty="None recorded" columns={[
        { key: 'n', label: 'Facility', render: (f: any) => <><strong>{f.name}</strong><div className="xs muted">{humanize(f.kind)}{f.parent ? ` in ${f.parent}` : ''}</div></> }, { key: 'c', label: 'Capacity', render: (f: any) => f.capacity }]} /></Card>
      {d.assets && <Card title="Assets located here (Asset Management is the source)" flush><DataTable rows={d.assets.map((a: any, i: number) => ({ ...a, id: String(i) }))} empty="None" columns={[
        { key: 'l', label: 'Asset', render: (a: any) => a.label }, { key: 'f', label: 'Fixed asset', render: (a: any) => a.fixedAsset ?? '—' }]} /></Card>}</div>}
    {tab === 'partners' && <Card title="Relationships" actions={<Button size="sm" onClick={() => setDlg('link')}>Add relationship</Button>} flush><DataTable rows={d.links} empty="No relationships recorded" columns={[
      { key: 'k', label: 'Relationship', render: (l: any) => <><strong>{l.kind}</strong> {l.party}<div className="xs muted">{humanize(l.partyType)}</div></> },
      { key: 'p', label: 'Purpose', render: (l: any) => <span className="xs">{l.purpose}</span> }, { key: 'd', label: 'Period', render: (l: any) => <span className="xs">{fmtDate(l.from)} – {fmtDate(l.to)}</span> }]} /></Card>}
    {tab === 'compliance' && (d.compliance === null ? <Alert tone="info">Compliance needs location-compliance access.</Alert> :
      <Card title="Licences, permits, inspections & leases" actions={<Button size="sm" onClick={() => setDlg('compliance')}>Record</Button>} flush><DataTable rows={d.compliance} empty="Nothing recorded" columns={[
        { key: 'k', label: 'Item', render: (c: any) => <><strong>{c.label}</strong><div className="xs muted mono">{c.reference}{c.restricted ? ' · restricted' : ''}</div></> },
        { key: 'e', label: 'Expires / due', render: (c: any) => <span className="xs">{fmtDate(c.expiresOn)} {c.nextDueOn ? ` · due ${fmtDate(c.nextDueOn)}` : ''}</span> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={humanize(c.status)} /> }, { key: 'r', label: 'Reviewed by', render: (c: any) => <span className="xs">{c.reviewedBy ?? '—'}</span> }]} /></Card>)}
    {tab === 'performance' && <Card><dl className="kv">{Object.entries(d.performance).filter(([k]) => k !== 'capacity').map(([k, v]) => <Fragment key={k}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></Fragment>)}
      <dt>Configured capacity</dt><dd className="xs">{Object.keys(d.performance.capacity || {}).length ? JSON.stringify(d.performance.capacity) : 'Not set'}</dd></dl>
      <p className="xs muted">Operational indicators from Orders, Inventory and Operations. Financial results come from Finance.</p></Card>}
    {tab === 'history' && <Card flush><DataTable rows={d.timeline.map((e: any, i: number) => ({ ...e, id: String(i) }))} empty="No history" columns={[
      { key: 'a', label: 'When', render: (e: any) => <span className="xs">{fmtDateTime(e.at)}</span> }, { key: 'k', label: 'Event', render: (e: any) => <><span className="chip">{e.kind}</span> {e.summary}</> },
      { key: 'b', label: 'By', render: (e: any) => <span className="xs">{e.by}</span> }]} /></Card>}
    {dlg === 'service' && <FormDialog title="Add service" onClose={() => setDlg('')} initial={{ is_active: true }} fields={[
      { name: 'service', label: 'Service', type: 'select', required: true, options: lk.data?.services ?? [] }, { name: 'branch_id', label: 'Branch', type: 'select', options: lk.data?.branches ?? [] },
      { name: 'starts_on', label: 'From', type: 'date', half: true }, { name: 'ends_on', label: 'To', type: 'date', half: true }, { name: 'restrictions', label: 'Restrictions' },
      { name: 'is_active', label: 'Enable now', type: 'checkbox' }]} onSubmit={(v) => api.post(`locations/${id}/services`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'hours' && <HoursForm id={id} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'holiday' && <FormDialog title="Location closure / holiday" onClose={() => setDlg('')} initial={{ closed: true }} fields={[{ name: 'date', label: 'Date', type: 'date', required: true },
      { name: 'name', label: 'Name', required: true }, { name: 'closed', label: 'Closed all day', type: 'checkbox' }]} onSubmit={(v) => api.post(`locations/${id}/holidays`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'blackout' && <FormDialog title="Blackout / suspension" onClose={() => setDlg('')} initial={{ kind: 'maintenance' }} fields={[
      { name: 'kind', label: 'Kind', type: 'select', options: ['suspension', 'maintenance', 'holiday', 'emergency', 'capacity', 'restricted'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'service', label: 'Service (blank = whole location)', type: 'select', options: lk.data?.services ?? [] }, { name: 'starts_at', label: 'From', type: 'datetime-local', required: true, half: true },
      { name: 'ends_at', label: 'To', type: 'datetime-local', half: true }, { name: 'reason', label: 'Reason', required: true }]} onSubmit={(v) => api.post(`locations/${id}/blackouts`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'facility' && <FormDialog title="Add facility" onClose={() => setDlg('')} initial={{ kind: 'building' }} fields={[
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: ['building', 'floor', 'area', 'room', 'counter', 'loading_bay', 'parking', 'storage', 'customer', 'staff', 'kitchen', 'service_desk', 'security', 'ops_area'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'name', label: 'Name', required: true, half: true }, { name: 'parent_id', label: 'Inside', type: 'select', options: d.facilities.map((f: any) => ({ value: f.id, label: f.name })) },
      { name: 'capacity', label: 'Capacity', half: true }, { name: 'restricted', label: 'Restricted (security detail)', type: 'checkbox' }]} onSubmit={(v) => api.post(`locations/${id}/facilities`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'link' && <FormDialog title="Add relationship" onClose={() => setDlg('')} initial={{ kind: 'used_by', party_type: 'business_unit' }} fields={[
      { name: 'kind', label: 'Relationship', type: 'select', half: true, options: ['owned_by', 'operated_by', 'managed_by', 'leased_by', 'used_by', 'serves', 'supports', 'near', 'supplies', 'receives_from', 'connected_to', 'shared_with'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'party_type', label: 'Party', type: 'select', half: true, options: ['click', 'business_unit', 'partner', 'supplier', 'third_party', 'location'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'business_unit_id', label: 'Business unit', type: 'select', options: lk.data?.units ?? [] }, { name: 'other_location_id', label: 'Other location', type: 'select', options: lk.data?.locations ?? [] },
      { name: 'party_name', label: 'Name (third party)', half: true }, { name: 'purpose', label: 'Purpose', half: true }, { name: 'responsibility', label: 'Responsibility' },
      { name: 'starts_on', label: 'From', type: 'date', half: true }, { name: 'ends_on', label: 'To', type: 'date', half: true }]} onSubmit={(v) => api.post(`locations/${id}/links`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'compliance' && <FormDialog title="Record licence / inspection" onClose={() => setDlg('')} initial={{ kind: 'licence' }}
      intro={<p className="small muted">Someone other than you reviews it. Lease and property documents are restricted. This is a record, not legal advice.</p>} fields={[
        { name: 'kind', label: 'Kind', type: 'select', half: true, options: ['lease', 'property', 'licence', 'permit', 'certification', 'inspection', 'insurance', 'fire_noc', 'trade_licence', 'fssai', 'other'].map((v) => ({ value: v, label: humanize(v) })) },
        { name: 'reference', label: 'Reference', half: true }, { name: 'issued_on', label: 'Issued', type: 'date', half: true }, { name: 'expires_on', label: 'Expires', type: 'date', half: true },
        { name: 'next_due_on', label: 'Next inspection / renewal', type: 'date', half: true }, { name: 'note', label: 'Note' }]}
      onSubmit={(v) => api.post(`locations/${id}/compliance`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'manager' && <ManagerForm path={`locations/${id}/managers`} people={lk.data?.people ?? []} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'change' && <ChangeForm id={id} d={d} lk={lk.data} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'impact' && <Impact path={`locations/${id}/impact`} onClose={() => setDlg('')} />}
  </div>}</Load></Dialog>;
}

function HoursForm({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const [purpose, setPurpose] = useState('general');
  const [kind, setKind] = useState('standard');
  const [rows, setRows] = useState<Record<string, string>>(Object.fromEntries(DAYS.map((d) => [d, d === 'sun' ? '' : '09:00-18:00'])));
  const [err, setErr] = useState('');
  const save = async () => {
    const weekly = Object.fromEntries(DAYS.map((d) => [d, (rows[d] ?? '').trim() ? (rows[d] ?? '').split(',').map((s) => s.trim().split('-').map((x) => x.trim())) : []]));
    try { await api.post(`locations/${id}/schedules`, { purpose, kind, weekly }); onDone(); onClose(); } catch (e: any) { setErr(e.message ?? String(e)); }
  };
  return <Dialog title="Operating hours" onClose={onClose}><div className="stack">
    <div className="row"><select className="field__input" aria-label="Purpose" value={purpose} onChange={(e) => setPurpose(e.target.value)}>
      {['general', 'customer_service', 'pickup', 'delivery', 'warehouse', 'administration', 'support', 'food_prep', 'returns'].map((p) => <option key={p} value={p}>{humanize(p)}</option>)}</select>
      <select className="field__input" aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)}>{['standard', 'seasonal', 'special', 'holiday'].map((k) => <option key={k} value={k}>{humanize(k)}</option>)}</select></div>
    {DAYS.map((d) => <label key={d} className="row small"><span style={{ width: 40 }}>{d}</span><input className="field__input" aria-label={d} value={rows[d]} placeholder="closed"
      onChange={(e) => setRows({ ...rows, [d]: e.target.value })} /></label>)}
    <p className="xs muted">Use HH:MM-HH:MM, separate ranges with commas; leave blank for closed.</p>
    {err && <Alert tone="error">{err}</Alert>}<Button onClick={() => void save()}>Save</Button></div></Dialog>;
}

function ManagerForm({ path, people, onClose, onDone }: { path: string; people: any[]; onClose: () => void; onDone: () => void }) {
  return <FormDialog title="Assign manager" onClose={onClose} initial={{ role: 'branch_manager', kind: 'primary' }}
    intro={<p className="small muted">A role assignment, not an employee record (HR stays the source). Acting assignments end automatically; history is kept.</p>} fields={[
      { name: 'user_id', label: 'Person', type: 'select', required: true, options: people.map((p: any) => ({ value: p.id, label: p.name })) },
      { name: 'role', label: 'Role', type: 'select', half: true, options: ['branch_manager', 'assistant', 'operations', 'facility', 'regional', 'location_manager'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: ['primary', 'acting', 'backup'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'starts_on', label: 'From', type: 'date', half: true }, { name: 'ends_on', label: 'To (required for acting)', type: 'date', half: true }, { name: 'reason', label: 'Reason' }]}
    onSubmit={(v) => api.post(path, v)} onDone={onDone} />;
}

function ChangeForm({ id, d, lk, onClose, onDone }: { id: string; d: any; lk: any; onClose: () => void; onDone: () => void }) {
  const [kind, setKind] = useState('address_change');
  const fields: any = {
    address_change: [{ name: 'address_line1', label: 'Address line 1' }, { name: 'area', label: 'Area', half: true }, { name: 'city', label: 'City', half: true },
      { name: 'state', label: 'State', half: true }, { name: 'postal_code', label: 'PIN code', half: true }, { name: 'latitude', label: 'Latitude', half: true }, { name: 'longitude', label: 'Longitude', half: true }],
    ownership_change: [{ name: 'ownership', label: 'New ownership', type: 'select', options: lk?.ownership ?? [] }, { name: 'operator_partner_id', label: 'Partner', type: 'select', options: (lk?.partners ?? []).map((p: any) => ({ value: p.id, label: p.name })) }],
    coverage_change: [{ name: 'service_radius_km', label: 'Radius (km)', type: 'number' }, { name: 'service_cities', label: 'Cities (comma-separated)' }, { name: 'service_postcodes', label: 'PIN codes (comma-separated)' }],
    status_change: [{ name: 'status', label: 'New status', type: 'select', options: ['active', 'restricted', 'unavailable', 'maintenance', 'renovation', 'closed', 'decommissioned'].map((v) => ({ value: v, label: humanize(v) })) }],
  };
  return <FormDialog title="Request a change" wide onClose={onClose} submitLabel="Submit for approval" initial={{}}
    intro={<><Tabs value={kind} onChange={setKind} items={Object.keys(fields).map((k) => ({ value: k, label: humanize(k) }))} />
      <p className="small muted">Validated, impact-checked and approved by someone else; the previous value is kept in history. Current: {d.address.addressLine1}, {d.city} {d.address.postalCode} · {d.ownershipLabel} · {d.statusLabel}</p></>}
    fields={[...fields[kind], { name: 'reason', label: 'Reason', required: true }, { name: 'effective_on', label: 'Effective', type: 'date', half: true }]}
    onSubmit={(v: any) => {
      const { reason, effective_on, ...rest } = v;
      const proposed: any = { ...rest };
      ['service_cities', 'service_postcodes'].forEach((k) => { if (typeof proposed[k] === 'string') proposed[k] = proposed[k].split(',').map((s: string) => s.trim()).filter(Boolean); });
      return api.post(`locations/${id}/change`, { kind, reason, effective_on, proposed });
    }} onDone={onDone} />;
}

function Impact({ path, onClose }: { path: string; onClose: () => void }) {
  const q = useL(path);
  return <Dialog title="Closure / change impact" onClose={onClose}><Load q={q}>{() => <div className="stack">
    <dl className="kv">{Object.entries(q.data).filter(([k]) => k !== 'alternatives').map(([k, v]) => <Fragment key={k}><dt>{humanize(k)}</dt><dd>{Array.isArray(v) ? (v.join(', ') || 'None') : String(v)}</dd></Fragment>)}</dl>
    <p className="small">Alternatives nearby: {q.data.alternatives.map((a: any) => `${a.name} (${a.code})`).join(', ') || 'none'}</p>
    <p className="xs muted">Read from the owning modules. Nothing is closed automatically.</p></div>}</Load></Dialog>;
}

export function Branches() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', status: o.params.get('status') ?? '', page: 1 });
  const q = useL('branches', { q: f.q || undefined, status: f.status || undefined, page: f.page });
  const lk = useL('lookups');
  return <>{T('Branches', 'A branch is a business unit operating at a location. New branches start as proposals and open only after readiness and approval.',
    <><DownloadButton api={api} path="branches" filename="branches.csv" /><Button onClick={() => o.set({ new: '1' })}><Icon name="plus" size={16} />Propose branch</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Code, name, city, manager" aria-label="Search branches" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">Any status</option>
        {['planned', 'under_setup', 'ready', 'active', 'temporarily_closed', 'suspended', 'renovation', 'relocating', 'consolidating', 'decommissioning', 'closed', 'archived'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(b: any) => o.show(b.id)} empty="No branches" columns={[
        { key: 'n', label: 'Branch', render: (b: any) => <><strong>{b.name}</strong><div className="xs muted mono">{b.code} · {humanize(b.type)}</div></> },
        { key: 'l', label: 'Location', render: (b: any) => <>{b.locationName}<div className="xs muted">{b.city}</div></> },
        { key: 'c', label: 'Customer / ops', render: (b: any) => <span className="xs">{humanize(b.customerStatus)} · {humanize(b.operationalStatus)}</span> },
        { key: 's', label: 'Status', render: (b: any) => <Status value={tone(b.status)} label={b.statusLabel} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <Branch360 id={o.open} onClose={o.close} />}
    {o.params.get('new') === '1' && <FormDialog title="Branch proposal" wide onClose={o.close} submitLabel="Submit proposal" initial={{ branch_type: 'retail' }}
      intro={<p className="small muted">Business, location, financial, operational and compliance review follow. Finance owns the accounting; Operations owns readiness.</p>} fields={[
        { name: 'name', label: 'Proposed name', required: true }, { name: 'location_id', label: 'Location', type: 'select', required: true, half: true, options: lk.data?.locations ?? [] },
        { name: 'branch_type', label: 'Type', type: 'select', half: true, options: ['retail', 'service', 'office', 'hub', 'pickup', 'popup', 'regional'].map((v) => ({ value: v, label: humanize(v) })) },
        { name: 'purpose', label: 'Business purpose' }, { name: 'target_area', label: 'Target area', half: true }, { name: 'expected_demand', label: 'Expected demand', half: true },
        { name: 'required_services', label: 'Required services', half: true }, { name: 'required_capacity', label: 'Required capacity', half: true },
        { name: 'staff_reference', label: 'Staff reference (HR)', half: true }, { name: 'investment_reference', label: 'Investment reference (Finance)', half: true },
        { name: 'operating_model', label: 'Operating model', half: true }, { name: 'partner_involvement', label: 'Partner involvement', half: true }, { name: 'risks', label: 'Risks' },
        { name: 'expected_launch', label: 'Expected launch', type: 'date', half: true }, { name: 'temporary_until', label: 'Pop-up end date', type: 'date', half: true },
        { name: 'justification', label: 'Business justification', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post('branches', v)} onDone={(r: any) => o.show(r.id)} />}</>;
}

function Branch360({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useL(`branches/${id}`);
  const lk = useL('lookups');
  const [tab, setTab] = useState('overview');
  const [dlg, setDlg] = useState('');
  const [item, setItem] = useState<any>(null);
  const launch = useAction(() => api.post(`branches/${id}/launch`), [K], 'Launch sent for approval');
  const d = q.data;
  return <Dialog title={d ? `${d.name} · ${d.code}` : 'Branch'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} /><span className="chip">{humanize(d.type)}</span>
      <span className="small muted">{d.locationDetail.name} ({d.locationDetail.code}) · customers {humanize(d.customerStatus)} · ops {humanize(d.operationalStatus)} · {humanize(d.commercialStatus)}</span>
      {d.relocatedFrom && <span className="chip">Moved from {d.relocatedFrom}</span>}{d.consolidatedInto && <span className="chip">Consolidated into {d.consolidatedInto}</span>}</div>
    <Tabs value={tab} onChange={setTab} items={['overview', 'readiness', 'sites', 'managers', 'services', 'requests', 'history'].map((v) => ({ value: v, label: humanize(v) }))} />
    {tab === 'overview' && <div className="stack">
      <Kpis items={[{ label: 'Readiness', value: `${d.readiness.overall}%`, hint: humanize(d.readiness.level) }, { label: 'Opened', value: fmtDate(d.openedAt) },
        { label: 'Employees (HR)', value: d.employees ?? '—' }, { label: 'Expected launch', value: fmtDate(d.expectedLaunch) }]} />
      {d.statusReason && <Alert tone="warning">{d.statusReason}{d.reopenPlannedOn ? ` — reopening planned ${fmtDate(d.reopenPlannedOn)}` : ''}</Alert>}
      {Object.keys(d.proposal).length > 0 && <Card title="Proposal"><dl className="kv">{Object.entries(d.proposal).map(([k, v]) => <Fragment key={k}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></Fragment>)}</dl></Card>}
      <div className="row row--wrap">
        {['under_setup', 'ready'].includes(d.status) && <Button loading={launch.isPending} onClick={() => launch.mutate(undefined)}>Request launch</Button>}
        {d.status === 'active' && <><Button variant="outline" onClick={() => setDlg('temporary_closure')}>Temporary closure</Button><Button variant="outline" onClick={() => setDlg('relocation')}>Relocate</Button>
          <Button variant="outline" onClick={() => setDlg('consolidation')}>Consolidate</Button></>}
        {['temporarily_closed', 'suspended', 'renovation'].includes(d.status) && <Button onClick={() => setDlg('reopen')}>Reopen</Button>}
        {['active', 'temporarily_closed', 'suspended'].includes(d.status) && <Button variant="ghost" onClick={() => setDlg('permanent_closure')}>Permanent closure</Button>}
        {d.status === 'decommissioning' && <Button variant="outline" onClick={() => void api.post(`branches/${id}/complete_closure`).then(() => q.refetch())}>Mark closed</Button>}
        <Button variant="ghost" onClick={() => setDlg('impact')}>Impact analysis</Button></div></div>}
    {tab === 'readiness' && <div className="stack">
      <Kpis items={Object.entries(d.readiness.categories).map(([k, v]) => ({ label: k, value: `${v}%` }))} />
      {d.readiness.blockers.length > 0 && <Alert tone="warning">Blockers: {d.readiness.blockers.join('; ')}</Alert>}
      {Object.entries(d.checklists).map(([kind, c]: any) => <Card key={kind} title={`${humanize(kind)} checklist · ${c.status}`} flush><DataTable rows={c.items.map((i: any) => ({ ...i, id: i.key }))} columns={[
        { key: 'l', label: 'Item', render: (i: any) => <><strong>{i.label}</strong>{i.required && <span className="xs muted"> · required</span>}<div className="xs muted">{i.category} · owned by {humanize(i.ownerModule)}</div></> },
        { key: 's', label: 'Status', render: (i: any) => <Status value={tone(i.status)} label={humanize(i.status)} /> }, { key: 'e', label: 'Evidence', render: (i: any) => <span className="xs">{i.evidence}{i.by ? ` · ${i.by}` : ''}</span> },
        { key: 'a', label: '', render: (i: any) => <Button size="sm" variant="ghost" onClick={() => setItem({ ...i, checklistId: c.id })}>Update</Button> }]} /></Card>)}</div>}
    {tab === 'sites' && <Card title="Candidate sites (weighted score 0–100)" actions={<Button size="sm" onClick={() => setDlg('candidate')}>Add candidate</Button>} flush><DataTable rows={d.candidates} empty="No candidates" columns={[
      { key: 'n', label: 'Site', render: (c: any) => <><strong>{c.name}</strong><div className="xs muted">{c.city}</div></> }, { key: 'w', label: 'Score', num: true, render: (c: any) => c.weighted },
      { key: 'u', label: 'Expected use', num: true, render: (c: any) => (c.expectedUtilizationPct ? `${c.expectedUtilizationPct}%` : '—') }, { key: 'c', label: 'Cost reference', render: (c: any) => <span className="xs">{c.costReference}</span> },
      { key: 'r', label: 'Risks', render: (c: any) => <span className="xs">{c.risks}</span> }]} /></Card>}
    {tab === 'managers' && <Card title="Managers (history kept)" actions={<Button size="sm" onClick={() => setDlg('manager')}>Assign</Button>} flush><DataTable rows={d.managers} empty="No manager" columns={[
      { key: 'u', label: 'Person', render: (m: any) => <><strong>{m.user}</strong><div className="xs muted">{m.roleLabel} · {m.kind}</div></> },
      { key: 'p', label: 'Period', render: (m: any) => <span className="xs">{fmtDate(m.startsOn)} – {m.endsOn ? fmtDate(m.endsOn) : 'now'}</span> },
      { key: 'c', label: '', render: (m: any) => m.current && <Status value="approved" label="Current" /> }]} /></Card>}
    {tab === 'services' && <Card flush><DataTable rows={d.services} empty="No services linked to this branch" columns={[{ key: 's', label: 'Service', render: (s: any) => s.label },
      { key: 'a', label: 'Active', render: (s: any) => (s.active ? 'Enabled' : 'Disabled') }]} /></Card>}
    {tab === 'requests' && <Card flush><DataTable rows={d.requests} empty="No requests" columns={[{ key: 'n', label: 'Request', render: (r: any) => <><span className="mono">{r.number}</span> {r.kind}</> },
      { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={humanize(r.status)} /> }, { key: 'r', label: 'Reason', render: (r: any) => <span className="xs">{r.reason}</span> }]} /></Card>}
    {tab === 'history' && <Card flush><DataTable rows={d.timeline.map((e: any, i: number) => ({ ...e, id: String(i) }))} empty="No history" columns={[
      { key: 'a', label: 'When', render: (e: any) => <span className="xs">{fmtDateTime(e.at)}</span> }, { key: 'k', label: 'Event', render: (e: any) => <><span className="chip">{e.kind}</span> {e.summary}</> },
      { key: 'b', label: 'By', render: (e: any) => <span className="xs">{e.by}</span> }]} /></Card>}
    {item && <FormDialog title={item.label} onClose={() => setItem(null)} initial={{ status: 'done', evidence: item.evidence }} fields={[
      { name: 'status', label: 'Status', type: 'select', options: ['done', 'na', 'failed', 'pending'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'evidence', label: 'Evidence (note, photo or document reference)', type: 'textarea' }]}
      onSubmit={(v) => api.post(`branches/${id}/checklist`, { ...v, checklist_id: item.checklistId, key: item.key })} onDone={() => void q.refetch()} />}
    {dlg === 'manager' && <ManagerForm path={`branches/${id}/managers`} people={lk.data?.people ?? []} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'candidate' && <FormDialog title="Candidate site" wide onClose={() => setDlg('')} fields={[{ name: 'name', label: 'Name', required: true }, { name: 'address', label: 'Address' },
      { name: 'city', label: 'City', half: true }, { name: 'expected_utilization_pct', label: 'Expected utilization %', type: 'number', half: true },
      ...['coverage', 'accessibility', 'demand', 'competition', 'transport', 'partner_availability', 'infrastructure', 'connectivity', 'safety', 'regulatory', 'parking_loading', 'expansion']
        .map((k) => ({ name: `score_${k}`, label: `${humanize(k)} (0–5)`, type: 'number' as const, half: true })),
      { name: 'cost_reference', label: 'Cost reference', half: true }, { name: 'risks', label: 'Risks' }]}
      onSubmit={(v: any) => { const scores: any = {}; const rest: any = {}; Object.entries(v).forEach(([k, x]) => (k.startsWith('score_') ? (x !== '' && x != null ? (scores[k.slice(6)] = Number(x)) : null) : (rest[k] = x)));
        return api.post(`branches/${id}/candidates`, { ...rest, scores }); }} onDone={() => void q.refetch()} />}
    {['temporary_closure', 'reopen', 'permanent_closure', 'relocation', 'consolidation'].includes(dlg) && <FormDialog title={humanize(dlg)} onClose={() => setDlg('')} submitLabel="Submit for approval"
      intro={<p className="small muted">{dlg === 'permanent_closure' ? 'An impact review is attached; on approval a closing checklist starts — each module handles its own step. Nothing is deleted.' : 'Approved by someone other than you.'}</p>}
      fields={[...(dlg === 'temporary_closure' ? [{ name: 'reopen_on', label: 'Planned reopening', type: 'date' as const }] : []),
        ...(dlg === 'relocation' ? [{ name: 'location_id', label: 'New site', type: 'select' as const, required: true, options: lk.data?.locations ?? [] }] : []),
        ...(dlg === 'consolidation' ? [{ name: 'into_branch_id', label: 'Into branch', type: 'select' as const, required: true, options: (lk.data?.branches ?? []).filter((b: any) => !b.name.startsWith(d.code)) }] : []),
        { name: 'effective_on', label: 'Effective', type: 'date', half: true }, { name: 'reason', label: 'Reason', required: true }]}
      onSubmit={(v) => api.post(`branches/${id}/${dlg}`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'impact' && <Impact path={`branches/${id}/impact`} onClose={() => setDlg('')} />}
  </div>}</Load></Dialog>;
}

export function Network() {
  const t = useL('network');
  const m = useL('locations', { map: 1 });
  const [cat, setCat] = useState('');
  const pts = (m.data?.results ?? []).filter((p: any) => !cat || p.category === cat);
  const lat = pts.map((p: any) => Number(p.lat)); const lng = pts.map((p: any) => Number(p.lng));
  const [a, b, c, e] = [Math.min(...lat), Math.max(...lat), Math.min(...lng), Math.max(...lng)];
  const W = 640, H = 360, pad = 24;
  const x = (v: number) => pad + ((v - c) / ((e - c) || 1)) * (W - 2 * pad);
  const y = (v: number) => H - pad - ((v - a) / ((b - a) || 1)) * (H - 2 * pad);
  return <>{T('Network & map', 'Country → state → city → location → branch → services. The map plots recorded coordinates (no external map tiles).')}
    <Card title="Map" actions={<select className="field__input" aria-label="Category" value={cat} onChange={(ev) => setCat(ev.target.value)}><option value="">All</option>
      {['corporate', 'commerce', 'logistics', 'services', 'operations', 'partner', 'other'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>}>
      <Load q={m}>{() => pts.length ? <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', maxHeight: 380, background: 'var(--c-surface-2, #f5f5f5)', borderRadius: 8 }} role="img" aria-label="Location map">
        {pts.map((p: any) => <g key={p.id}><circle cx={x(Number(p.lng))} cy={y(Number(p.lat))} r={p.partner ? 5 : 6} fill={p.status === 'active' ? 'var(--c-success, #2e7d32)' : 'var(--c-warning, #ed6c02)'}
          stroke={p.partner ? 'var(--c-text, #222)' : 'none'}><title>{`${p.name} (${p.code}) · ${p.type} · ${p.status}${p.partner ? ' · partner' : ''}`}</title></circle></g>)}</svg>
        : <p className="small muted">No locations with coordinates.</p>}</Load>
      {m.data?.withoutCoordinates > 0 && <p className="xs muted">{m.data.withoutCoordinates} locations have no coordinates yet.</p>}</Card>
    <Load q={t}>{() => <div className="stack">{t.data.tree.map((co: any) => <Card key={co.country} title={co.country}>{co.states.map((st: any) => <div key={st.state} className="stack" style={{ gap: 4 }}>
      <strong className="small">{st.state}</strong>{st.cities.map((ci: any) => <details key={ci.city}><summary className="small">{ci.city} · {ci.locations.length} locations</summary>
        <DataTable rows={ci.locations} columns={[{ key: 'n', label: 'Location', render: (l: any) => <a href={`/locations/list?open=${l.id}`}>{l.name}</a> },
          { key: 't', label: 'Type', render: (l: any) => <span className="xs">{l.type} · {humanize(l.ownership)}</span> }, { key: 's', label: 'Status', render: (l: any) => <Status value={tone(l.status)} label={humanize(l.status)} /> },
          { key: 'b', label: 'Branches', render: (l: any) => <span className="xs">{l.branches.map((br: any) => `${br.name} (${humanize(br.status)})`).join(', ') || '—'}</span> },
          { key: 'v', label: 'Services', render: (l: any) => <span className="xs">{l.services.map(humanize).join(', ') || '—'}</span> }]} /></details>)}</div>)}</Card>)}</div>}</Load></>;
}

export function Coverage() {
  const q = useL('coverage');
  return <>{T('Services & coverage', 'Which services run where. A gap is a city with locations but a core service nowhere active — an expansion signal, not a decision.')}
    <Load q={q}>{() => { const d = q.data; const used = d.services.filter((s: string) => d.matrix.some((r: any) => r.services[s])); return <div className="stack">
      <Card title="Service × city" flush><div style={{ overflowX: 'auto' }}><table className="table"><thead><tr><th>City</th>{used.map((s: string) => <th key={s} className="xs">{humanize(s)}</th>)}</tr></thead>
        <tbody>{d.matrix.map((r: any) => <tr key={r.city}><td>{r.city}</td>{used.map((s: string) => <td key={s} className="num">{r.services[s] ?? '—'}</td>)}</tr>)}</tbody></table></div></Card>
      <div className="grid grid--2"><Card title="Coverage gaps" flush><DataTable rows={d.gaps.map((g: any) => ({ ...g, id: g.city }))} empty="No gaps in core services" columns={[
        { key: 'c', label: 'City', render: (g: any) => g.city }, { key: 'm', label: 'Missing', render: (g: any) => <span className="xs">{g.missing.map(humanize).join(', ')}</span> }]} /></Card>
        <Card title="Concentration" flush><DataTable rows={d.concentration.map((r: any) => ({ ...r, id: r.city }))} empty="—" columns={[{ key: 'c', label: 'City', render: (r: any) => r.city },
          { key: 'n', label: 'Locations', num: true, render: (r: any) => r.locations }, { key: 's', label: 'Share', num: true, render: (r: any) => `${r.sharePct}%` }]} /></Card></div></div>; }}</Load></>;
}

export function Requests() {
  const [st, setSt] = useState('pending');
  const [page, setPage] = useState(1);
  const q = useL('requests', { status: st || undefined, page });
  return <>{T('Requests & approvals', 'New locations, branch proposals and launches, closures, reopenings, relocations, consolidations and controlled changes. Approved in Approvals by someone other than the requester.')}
    <div className="toolbar"><Tabs value={st} onChange={(v) => { setSt(v); setPage(1); }} items={['pending', 'applied', 'rejected'].map((v) => ({ value: v, label: humanize(v) }))} /></div>
    <Card flush><Load q={q}>{() => <><DataTable rows={q.data.results} empty="Nothing here" columns={[
      { key: 'n', label: 'Request', render: (r: any) => <><strong>{r.kindLabel}</strong><div className="xs muted mono">{r.number} · {r.branch ?? r.location}</div></> },
      { key: 'r', label: 'Reason', render: (r: any) => <span className="xs">{r.reason}</span> }, { key: 'p', label: 'Proposed', render: (r: any) => <span className="xs">{Object.keys(r.proposed).join(', ')}</span> },
      { key: 'b', label: 'Requested', render: (r: any) => <span className="xs">{r.requestedBy} · {fmtDate(r.at)}{r.decidedBy ? ` · decided by ${r.decidedBy}` : ''}</span> },
      { key: 'a', label: '', render: (r: any) => r.status === 'pending' && r.approvalId && <a className="small" href={`/approvals?open=${r.approvalId}`}>Open approval</a> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card></>;
}

export function Compliance() {
  const q = useL('compliance', { days: 90 });
  const act = useAction((v: any) => api.post(`compliance/${v.id}/${v.a}`), [K], 'Reviewed');
  return <>{T('Compliance & expiry', 'Licences, permits, certifications, inspections, insurance and leases. Recorded by one person, reviewed by another. Not legal advice.')}
    <Load q={q}>{() => <div className="stack">
      <Card title="To review" flush><DataTable rows={q.data.toReview} empty="Nothing to review" columns={[{ key: 'l', label: 'Location', render: (c: any) => c.location },
        { key: 'k', label: 'Item', render: (c: any) => <>{c.label}<div className="xs muted mono">{c.reference}</div></> }, { key: 'b', label: 'Recorded by', render: (c: any) => c.recordedBy },
        { key: 'a', label: '', render: (c: any) => <span className="row" style={{ gap: 4 }}><Button size="sm" onClick={() => act.mutate({ id: c.id, a: 'verify' })}>Verify</Button>
          <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: c.id, a: 'reject' })}>Reject</Button></span> }]} /></Card>
      <Card title="Expiring or due within 90 days" flush><DataTable rows={q.data.expiring} empty="Nothing due" columns={[{ key: 'l', label: 'Location', render: (r: any) => <a href={`/locations/list?open=${r.locationId}`}>{r.name}</a> },
        { key: 'k', label: 'Item', render: (r: any) => `${r.label} ${r.what}` },
        { key: 'd', label: 'Date', render: (r: any) => <span style={{ color: r.daysLeft < 0 ? 'var(--c-danger)' : r.daysLeft <= 30 ? 'var(--c-warning)' : undefined }}>{fmtDate(r.date)} ({r.daysLeft} d)</span> }]} /></Card></div>}</Load></>;
}

export function Quality() {
  const q = useL('quality');
  const run = useAction((v: any) => api.post('quality', v), [K], 'Checks run');
  const act = useAction((v: any) => api.post(`quality/${v.id}/${v.a}`, { keep_id: v.keep }), [K], 'Done');
  return <>{T('Duplicates & data quality', 'Possible duplicate places are reviewed by a person. A merge archives the duplicate and points it at the kept record — IDs and history are preserved.',
    <><Button variant="outline" loading={run.isPending} onClick={() => run.mutate({})}>Find duplicates</Button><Button variant="ghost" onClick={() => run.mutate({ link_existing: true })}>Link existing warehouses & branches</Button></>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Data quality" flush><DataTable rows={q.data.rows.map((r: any) => ({ ...r, id: r.key }))} columns={[{ key: 'l', label: 'Check', render: (r: any) => r.label },
        { key: 'n', label: 'Count', num: true, render: (r: any) => r.count }]} /></Card>
      <Card title="Possible duplicates" flush><DataTable rows={q.data.duplicates} empty="None" columns={[
        { key: 'a', label: 'Record A', render: (x: any) => <><strong>{x.keep.name}</strong><div className="xs muted mono">{x.keep.code} · {x.keep.city}</div></> },
        { key: 'b', label: 'Record B', render: (x: any) => <><strong>{x.duplicate.name}</strong><div className="xs muted mono">{x.duplicate.code} · {x.duplicate.city}</div></> },
        { key: 'w', label: 'Why', render: (x: any) => <span className="xs">{x.reasons.join(', ')}</span> },
        { key: 'x', label: '', render: (x: any) => <span className="row" style={{ gap: 4 }}><Button size="sm" variant="outline" onClick={() => act.mutate({ id: x.id, a: 'merge', keep: x.keep.id })}>Merge into A</Button>
          <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: x.id, a: 'not-duplicate' })}>Different places</Button></span> }]} /></Card></div>}</Load></>;
}

export function Analytics() {
  const q = useL('analytics');
  return <>{T('Location analytics', 'Network size, growth, openings, closures, relocations, coverage and data quality. Financial results per location come from Finance.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Openings (12 m)', value: d.openings12m }, { label: 'Closures (12 m)', value: d.closures12m }, { label: 'Relocations (12 m)', value: d.relocations12m },
        { label: 'Services enabled', value: d.servicesEnabled }, { label: 'Blackouts (30 d)', value: d.blackouts30d }]} />
      <div className="grid grid--2">
        <Card title="Locations by type" flush><DataTable rows={d.locationsByType.map((r: any, i: number) => ({ ...r, id: String(i) }))} columns={[{ key: 't', label: 'Type', render: (r: any) => r.locationTypeName },
          { key: 'n', label: 'Count', num: true, render: (r: any) => r.n }]} /></Card>
        <Card title="Branches by city" flush><DataTable rows={d.branchesByCity.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No branches" columns={[{ key: 'c', label: 'City', render: (r: any) => r.locationCity },
          { key: 'n', label: 'Branches', num: true, render: (r: any) => r.n }]} /></Card></div>
      <p className="xs muted">{d.note}</p></div>; }}</Load></>;
}

export function Settings() {
  const q = useL('settings');
  const [dlg, setDlg] = useState('');
  return <>{T('Types, areas & holidays', 'Location types, the geographic hierarchy (separate from the organization chart), company and state holidays, and evaluation weights.',
    <><Button variant="outline" onClick={() => setDlg('type')}>Add type</Button><Button variant="outline" onClick={() => setDlg('geo')}>Add area</Button><Button onClick={() => setDlg('holiday')}>Add holiday</Button></>)}
    <Load q={q}>{() => <div className="stack">
      <div className="grid grid--2">
        <Card title="Geographic hierarchy" flush><DataTable rows={q.data.geoAreas} empty="None" columns={[{ key: 'n', label: 'Area', render: (g: any) => <><strong>{g.name}</strong><div className="xs muted mono">{g.code}</div></> },
          { key: 'l', label: 'Level', render: (g: any) => humanize(g.level) }, { key: 'p', label: 'In', render: (g: any) => g.parent ?? '—' }, { key: 'x', label: 'PIN prefixes', render: (g: any) => <span className="xs">{g.postalPrefixes.join(', ')}</span> }]} /></Card>
        <Card title="Location types" flush><DataTable rows={q.data.types} columns={[{ key: 'n', label: 'Type', render: (t: any) => t.name }, { key: 'c', label: 'Category', render: (t: any) => humanize(t.category) }]} /></Card></div>
      <Card title="Upcoming company / state holidays" flush><DataTable rows={q.data.holidays} empty="None" columns={[{ key: 'd', label: 'Date', render: (h: any) => fmtDate(h.date) }, { key: 'n', label: 'Holiday', render: (h: any) => h.name },
        { key: 's', label: 'Scope', render: (h: any) => `${h.scope}${h.state ? ` · ${h.state}` : ''}` }]} /></Card>
      <Card title="Site evaluation weights"><p className="small">{Object.entries(q.data.evaluationWeights).map(([k, v]) => `${humanize(k)} ${v}`).join(' · ')}</p>
        <p className="xs muted">Duplicate radius {q.data.duplicateRadiusM} m · expiry alerts at {q.data.expiryAlertDays.join(' / ')} days.</p></Card></div>}</Load>
    {dlg === 'type' && <FormDialog title="Location type" onClose={() => setDlg('')} initial={{ category: 'other' }} fields={[{ name: 'key', label: 'Key', required: true, half: true }, { name: 'name', label: 'Name', required: true, half: true },
      { name: 'category', label: 'Category', type: 'select', options: ['corporate', 'commerce', 'logistics', 'services', 'operations', 'partner', 'other'].map((v) => ({ value: v, label: humanize(v) })) }]}
      onSubmit={(v) => api.post('settings', { ...v, what: 'type' })} onDone={() => void q.refetch()} />}
    {dlg === 'geo' && <FormDialog title="Geographic area" onClose={() => setDlg('')} initial={{ level: 'city' }} fields={[
      { name: 'level', label: 'Level', type: 'select', half: true, options: ['country', 'state', 'region', 'district', 'city', 'area'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'code', label: 'Code', required: true, half: true }, { name: 'name', label: 'Name', required: true },
      { name: 'parent_id', label: 'Inside', type: 'select', options: (q.data?.geoAreas ?? []).map((g: any) => ({ value: g.id, label: g.name })) }]}
      onSubmit={(v) => api.post('settings', { ...v, what: 'geo' })} onDone={() => void q.refetch()} />}
    {dlg === 'holiday' && <FormDialog title="Holiday" onClose={() => setDlg('')} initial={{ scope: 'company' }} fields={[{ name: 'date', label: 'Date', type: 'date', required: true, half: true },
      { name: 'name', label: 'Name', required: true, half: true }, { name: 'scope', label: 'Scope', type: 'select', half: true, options: ['country', 'state', 'company'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'state', label: 'State (for state holidays)', half: true }]} onSubmit={(v) => api.post('settings', { ...v, what: 'holiday' })} onDone={() => void q.refetch()} />}</>;
}
