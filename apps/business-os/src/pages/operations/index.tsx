/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 12 — Operations: control center, daily operations, work queue, work orders, field work, control tower. */
import { Fragment, useState } from 'react';
import { Button, Icon } from '@click/ui';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, Pager, Status } from '../../components/ui';
import { K, Load, T, api, tone, useO, useOpen } from './shared';

export { Analytics, Capacity, Exceptions, Improvement, Incidents, Inspections, Plans, Processes, Settings } from './more';

export function OpsLayout() { return <ModuleShell api={api} label="Operations" root="/operations" icon="wrench" />; }

export function OpsHome() {
  const q = useO('home');
  return <>{T('Operations control center', 'What is happening now, what is delayed or blocked, which SLAs are at risk and what needs escalation. Figures come from live records — never estimated.')}
    <Load q={q}>{() => { const d = q.data; const t = d.today; return <div className="stack">
      <Kpis items={[{ label: 'Active', value: t.active }, { label: 'Planned today', value: t.planned }, { label: 'Completed today', value: t.completed },
        { label: 'Delayed', value: t.delayed, tone: t.delayed ? 'alert' : undefined }, { label: 'Blocked', value: t.blocked, tone: t.blocked ? 'alert' : undefined },
        { label: 'Open incidents', value: d.incidentsOpen }, { label: 'Open exceptions', value: d.exceptionsOpen }]} />
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone}><a href={a.link}>{a.label}</a></Alert>)}</Card>}
      <div className="grid grid--2">
        {d.kpis && <Card title="KPIs (30 days)" flush><DataTable rows={d.kpis.map((k: any) => ({ ...k, id: k.key }))} empty="No KPIs configured" columns={[
          { key: 'n', label: 'KPI', render: (k: any) => <><strong>{k.name}</strong><div className="xs muted">{k.definition}</div></> },
          { key: 'v', label: 'Value', num: true, render: (k: any) => k.value ?? 'no data' }, { key: 't', label: 'Target', num: true, render: (k: any) => k.target ?? '—' },
          { key: 's', label: '', render: (k: any) => k.status && <Status value={tone(k.status)} label={humanize(k.status)} /> }]} /></Card>}
        {d.capacityRisks && <Card title="Capacity risks (3 days)" flush><DataTable rows={d.capacityRisks} empty="No capacity risks" columns={[
          { key: 'l', label: 'Where', render: (c: any) => <>{c.locationName}<div className="xs muted">{humanize(c.service)} · {fmtDate(c.date)}</div></> },
          { key: 'd', label: 'Demand / available', num: true, render: (c: any) => `${c.expectedDemand ?? c.reserved} / ${c.available}` },
          { key: 's', label: '', render: (c: any) => <Status value={tone(c.state)} label={humanize(c.state)} /> }]} /></Card>}</div>
      <p className="xs muted">{d.freshness}</p></div>; }}</Load></>;
}

export function Daily() {
  const q = useO('daily');
  return <>{T('Daily operations', 'Today and tomorrow: planned, active, completed, delayed and critical work, incidents, exceptions and capacity gaps.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="Today"><Kpis items={Object.entries(d.today).map(([k, v]) => ({ label: humanize(k), value: String(v) }))} /></Card>
      <Card title="Tomorrow"><p className="small">{d.tomorrow.planned} pieces of work planned.</p>
        {d.tomorrow.capacity.length ? <DataTable rows={d.tomorrow.capacity} columns={[{ key: 'l', label: 'Where', render: (c: any) => `${c.locationName} · ${humanize(c.service)}` },
          { key: 'd', label: 'Demand vs available', num: true, render: (c: any) => `${c.expectedDemand ?? '—'} / ${c.available}` },
          { key: 's', label: '', render: (c: any) => <Status value={tone(c.state)} label={humanize(c.state)} /> }]} /> : <p className="small muted">No capacity gaps recorded.</p>}</Card>
      <p className="xs muted">As of {fmtDateTime(d.asOf)}. {d.freshness}</p></div>; }}</Load></>;
}

function NewWork({ onClose, onDone, kind }: { onClose: () => void; onDone: (r: any) => void; kind?: string }) {
  const lk = useO('lookups');
  return <FormDialog title={kind === 'work_order' ? 'New work order' : kind === 'field' ? 'New field assignment' : 'New work'} wide onClose={onClose} initial={{ kind: kind ?? 'task', priority: 'medium', operation_type: kind === 'field' ? 'field' : 'branch' }}
    intro={<p className="small muted">Assign an employee, a team or a partner. A partner is not an employee and gets no Business OS permissions from an assignment.</p>}
    fields={[{ name: 'title', label: 'Title', required: true },
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: [['task', 'Task'], ['work_order', 'Work order'], ['service', 'Service operation'], ['field', 'Field assignment'], ['site_visit', 'Site visit'], ['inspection', 'Inspection']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'operation_type', label: 'Operation type', type: 'select', half: true, options: lk.data?.operationTypes ?? [] },
      { name: 'priority', label: 'Priority', type: 'select', half: true, options: ['critical', 'high', 'medium', 'low'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'location_id', label: 'Location', type: 'select', half: true, options: lk.data?.locations ?? [] },
      { name: 'process_id', label: 'Process (approved versions)', type: 'select', half: true, options: lk.data?.processes ?? [] },
      { name: 'sop_id', label: 'SOP (approved versions)', type: 'select', half: true, options: lk.data?.sops ?? [] },
      { name: 'checklist_template_id', label: 'Checklist', type: 'select', half: true, options: lk.data?.checklists ?? [] },
      { name: 'assignee_id', label: 'Assign to person', type: 'select', half: true, options: lk.data?.people ?? [] },
      { name: 'partner_id', label: 'or partner', type: 'select', half: true, options: lk.data?.partners ?? [] },
      { name: 'planned_start', label: 'Planned start', type: 'datetime-local', half: true }, { name: 'planned_end', label: 'Planned end', type: 'datetime-local', half: true },
      { name: 'due_at', label: 'Due', type: 'datetime-local', half: true }, { name: 'related_label', label: 'Related record (order / ticket / shipment no.)', half: true },
      { name: 'instructions', label: 'Instructions', type: 'textarea' }, { name: 'materials_reference', label: 'Materials (Inventory request ref.)', half: true },
      { name: 'cost_reference', label: 'Cost reference (Finance)', half: true }, { name: 'customer_impact', label: 'Customer-impacting', type: 'checkbox' },
      { name: 'override_conflict', label: 'Book even if the person is already scheduled', type: 'checkbox' }]}
    onSubmit={(v) => api.post('work', v)} onDone={onDone} />;
}

function Queue({ kind, title, desc }: { kind?: string; title: string; desc: string }) {
  const o = useOpen();
  const [f, setF] = useState({ q: '', status: o.params.get('status') ?? '', sla: o.params.get('sla') ?? '', mine: kind === 'field' ? '1' : '', open: '1', page: 1 });
  const q = useO('work', { q: f.q || undefined, status: f.status || undefined, sla: f.sla || undefined, mine: f.mine || undefined, open: f.status ? undefined : f.open || undefined,
    kind, overdue: o.params.get('overdue') || undefined, page: f.page });
  return <>{T(title, desc, <><DownloadButton api={api} path="work" query={{ kind }} filename="operations-work.csv" /><Button onClick={() => o.set({ new: '1' })}><Icon name="plus" size={16} />New</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="OPS- number, title, related record" aria-label="Search work" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">Open work</option>
        {['ready', 'assigned', 'accepted', 'in_progress', 'blocked', 'pending_review', 'completed', 'failed', 'cancelled'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      <select className="field__input" aria-label="SLA" value={f.sla} onChange={(e) => setF({ ...f, sla: e.target.value, page: 1 })}><option value="">Any SLA</option>
        {['ok', 'at_risk', 'breached'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      <label className="row small"><input type="checkbox" checked={!!f.mine} onChange={(e) => setF({ ...f, mine: e.target.checked ? '1' : '', page: 1 })} /> Mine</label></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(w: any) => o.show(w.id)} empty="No work here" columns={[
        { key: 'n', label: 'Work', render: (w: any) => <><strong>{w.title}</strong><div className="xs muted mono">{w.number} · {w.kindLabel}{w.related ? ` · ${w.related}` : ''}</div></> },
        { key: 'l', label: 'Where', render: (w: any) => w.locationName ?? '—' }, { key: 'a', label: 'Assigned', render: (w: any) => <>{w.assignee ?? '—'}{w.resourceType === 'partner' && <div className="xs muted">partner</div>}</> },
        { key: 'p', label: 'Priority', render: (w: any) => <Status value={tone(w.priority)} label={w.priority} /> },
        { key: 's', label: 'SLA', render: (w: any) => w.slaState === 'none' ? '—' : <><Status value={tone(w.slaState)} label={humanize(w.slaState)} /><div className="xs muted">{fmtDateTime(w.slaDue)}</div></> },
        { key: 'st', label: 'Status', render: (w: any) => <Status value={tone(w.status)} label={w.statusLabel} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <WorkDrawer id={o.open} onClose={o.close} />}
    {o.params.get('new') === '1' && <NewWork kind={kind} onClose={o.close} onDone={(r: any) => o.show(r.id)} />}</>;
}

export const WorkQueue = () => <Queue title="Work queue" desc="All operational work in one queue: filter by status, SLA and owner. Statuses follow controlled transitions." />;
export const WorkOrders = () => <Queue kind="work_order" title="Work orders" desc="Structured work (maintenance, installation, repairs) with assignment, checklist, evidence and a review before completion." />;
export const Field = () => <Queue kind="field" title="Field operations" desc="Field assignments with checklists, photo / signature evidence and location notes. Works on mobile." />;

function WorkDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useO(`work/${id}`);
  const lk = useO('lookups');
  const [dlg, setDlg] = useState<any>(null);
  const act = useAction((v: any) => api.post(`work/${id}/status`, v), [K], 'Updated');
  const d = q.data;
  return <Dialog title={d ? `${d.number} · ${d.title}` : 'Work'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} /><Status value={tone(d.priority)} label={d.priority} />
      {d.slaState !== 'none' && <Status value={tone(d.slaState)} label={`SLA ${humanize(d.slaState)} · ${fmtDateTime(d.slaDue)}`} />}
      <span className="small muted">{d.kindLabel} · {humanize(d.operationType)} · {d.locationName ?? 'no location'} · {d.assignee ?? 'unassigned'}{d.escalationLevel ? ` · escalated L${d.escalationLevel}` : ''}</span></div>
    {d.blockedReason && d.status === 'blocked' && <Alert tone="warning">Blocked: {d.blockedReason}</Alert>}
    {d.instructions && <p className="small">{d.instructions}</p>}
    <dl className="kv"><dt>Process / SOP</dt><dd>{d.process ?? '—'} / {d.sop ?? '—'}</dd><dt>Related</dt><dd>{d.related ?? '—'}</dd><dt>Planned</dt><dd>{fmtDateTime(d.plannedStart)} – {fmtDateTime(d.plannedEnd)}</dd>
      <dt>References</dt><dd className="xs">{[d.materialsReference && `materials ${d.materialsReference}`, d.costReference && `cost ${d.costReference}`, d.assetReference && `asset ${d.assetReference}`].filter(Boolean).join(' · ') || '—'}</dd>
      {d.dependsOn.length > 0 && <><dt>Depends on</dt><dd>{d.dependsOn.map((x: any) => `${x.number} (${x.status})`).join(', ')}</dd></>}</dl>
    {d.sopSteps && <Card title="SOP steps"><ol className="small">{d.sopSteps.map((s: any, i: number) => <li key={i}>{typeof s === 'string' ? s : s.name}</li>)}</ol></Card>}
    <div className="row row--wrap">{d.next.map((s: string) => <Button key={s} size="sm" variant={s === 'completed' ? 'primary' : 'outline'} loading={act.isPending}
      onClick={() => (['blocked', 'failed', 'completed'].includes(s) ? setDlg({ kind: 'status', to: s }) : act.mutate({ to: s }))}>{humanize(s)}</Button>)}
      {['ready', 'assigned', 'blocked', 'accepted'].includes(d.status) && <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'assign' })}>Assign</Button>}
      <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'evidence' })}>Add evidence</Button></div>
    {d.checklist.length > 0 && <Card title="Checklist" flush><DataTable rows={d.checklist.map((i: any) => ({ ...i, id: i.key }))} columns={[
      { key: 'l', label: 'Step', render: (i: any) => <><strong>{i.label}</strong>{i.required && <span className="xs muted"> · required</span>}{i.evidence && i.evidence !== 'none' && <span className="xs muted"> · {i.evidence}</span>}</> },
      { key: 's', label: 'Status', render: (i: any) => <Status value={tone(i.status)} label={humanize(i.status)} /> }, { key: 'n', label: 'Note', render: (i: any) => <span className="xs">{i.note} {i.evidenceRef}</span> },
      { key: 'a', label: '', render: (i: any) => <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'check', item: i })}>Update</Button> }]} /></Card>}
    <Card title={`Evidence ${d.evidence.length ? (d.evidenceIntact ? '· intact' : '· CHANGED — chain broken') : ''}`} flush><DataTable rows={d.evidence.map((e: any, i: number) => ({ ...e, id: String(i) }))} empty="No evidence yet" columns={[
      { key: 'k', label: 'Kind', render: (e: any) => humanize(e.kind) }, { key: 'r', label: 'Reference', render: (e: any) => <span className="xs">{e.ref} {e.note}</span> },
      { key: 'b', label: 'By', render: (e: any) => <span className="xs">{e.by} · {fmtDateTime(e.at)}</span> }]} /></Card>
    <Card title="History" flush><DataTable rows={d.events.map((e: any, i: number) => ({ ...e, id: String(i) }))} columns={[{ key: 'a', label: 'When', render: (e: any) => <span className="xs">{fmtDateTime(e.at)}</span> },
      { key: 's', label: 'What', render: (e: any) => e.summary }, { key: 'b', label: 'By', render: (e: any) => <span className="xs">{e.by}</span> }]} /></Card>
    {dlg?.kind === 'status' && <FormDialog title={humanize(dlg.to)} onClose={() => setDlg(null)} fields={[{ name: 'note', label: dlg.to === 'blocked' ? 'What is blocking it' : 'Result / note', type: 'textarea', required: dlg.to !== 'completed' }]}
      onSubmit={(v) => api.post(`work/${id}/status`, { ...v, to: dlg.to })} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'assign' && <FormDialog title="Assign" onClose={() => setDlg(null)} fields={[{ name: 'assignee_id', label: 'Person', type: 'select', options: lk.data?.people ?? [] },
      { name: 'partner_id', label: 'or partner', type: 'select', options: lk.data?.partners ?? [] }, { name: 'planned_start', label: 'Start', type: 'datetime-local', half: true },
      { name: 'planned_end', label: 'End', type: 'datetime-local', half: true }, { name: 'override_conflict', label: 'Book despite a schedule conflict', type: 'checkbox' }]}
      onSubmit={(v) => api.post(`work/${id}/assign`, v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'check' && <FormDialog title={dlg.item.label} onClose={() => setDlg(null)} initial={{ status: 'done' }} fields={[
      { name: 'status', label: 'Status', type: 'select', options: ['done', 'failed', 'na', 'pending'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'note', label: 'Note' }, { name: 'evidence_ref', label: 'Evidence reference (photo / signature / document id)' }]}
      onSubmit={(v) => api.post(`work/${id}/checklist`, { ...v, key: dlg.item.key })} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'evidence' && <FormDialog title="Add evidence" onClose={() => setDlg(null)} initial={{ kind: 'photo' }} fields={[
      { name: 'kind', label: 'Kind', type: 'select', options: ['photo', 'video', 'signature', 'document', 'note', 'location'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'ref', label: 'Reference (document id / file name)' }, { name: 'note', label: 'Note' }, { name: 'lat', label: 'Latitude', half: true }, { name: 'lng', label: 'Longitude', half: true }]}
      onSubmit={(v) => api.post(`work/${id}/evidence`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

export function ControlTower() {
  const q = useO('control-tower');
  return <>{T('Control tower', 'Operations, inventory, shipments, support, orders and locations in one view — each block from its own module and shown only with access to it.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Active work', value: d.operations.active }, { label: 'Delayed', value: d.operations.delayed, tone: d.operations.delayed ? 'alert' : undefined },
        { label: 'SLA at risk', value: d.sla.atRisk }, { label: 'SLA breached', value: d.sla.breached, tone: d.sla.breached ? 'alert' : undefined }]} />
      <div className="grid grid--2">{d.blocks.map((b: any) => <Card key={b.key} title={b.label}><dl className="kv">{Object.entries(b.items).map(([k, v]) => <Fragment key={k}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></Fragment>)}</dl></Card>)}</div>
      <Card title="By location" flush><DataTable rows={d.byLocation.map((r: any) => ({ ...r, id: r.location }))} empty="No open work" columns={[
        { key: 'l', label: 'Location', render: (r: any) => <>{r.name}<div className="xs muted mono">{r.location}</div></> }, { key: 'o', label: 'Open', num: true, render: (r: any) => r.open },
        { key: 'b', label: 'SLA breached', num: true, render: (r: any) => r.breached }, { key: 'c', label: 'Critical', num: true, render: (r: any) => r.critical }]} /></Card>
      <Card title="Open incidents" flush><DataTable rows={d.incidents} empty="None" columns={[{ key: 'n', label: 'Incident', render: (i: any) => <a href={`/operations/incidents?open=${i.id}`}>{i.number} · {i.title}</a> },
        { key: 's', label: 'Severity', render: (i: any) => <Status value={tone(i.severity)} label={i.severity} /> }, { key: 'st', label: 'Status', render: (i: any) => humanize(i.status) }]} /></Card>
      <p className="xs muted">As of {fmtDateTime(d.asOf)}. Not real-time: each source module may lag.</p></div>; }}</Load></>;
}
