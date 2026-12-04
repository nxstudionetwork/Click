/* eslint-disable @typescript-eslint/no-explicit-any */
/** Operations: incidents, exceptions, inspections & corrective actions, processes & SOPs, capacity, plans, improvement, analytics, settings. */
import { Fragment, useState } from 'react';
import { Button } from '@click/ui';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, Pager, Status, Tabs } from '../../components/ui';
import { K, Load, T, api, tone, useO, useOpen } from './shared';

export function Incidents() {
  const o = useOpen();
  const [f, setF] = useState({ open: '1', severity: '', page: 1 });
  const q = useO('incidents', { open: f.open || undefined, severity: f.severity || undefined, page: f.page });
  const lk = useO('lookups');
  return <>{T('Incidents', 'Unexpected events that disrupt operations. Critical and high incidents are verified and closed by an independent reviewer, with a root cause and corrective action. An incident is not automatically a support case.',
    <Button onClick={() => o.set({ new: '1' })}>Log incident</Button>)}
    <div className="toolbar"><Tabs value={f.open ? 'open' : 'all'} onChange={(v) => setF({ ...f, open: v === 'open' ? '1' : '', page: 1 })} items={[{ value: 'open', label: 'Open' }, { value: 'all', label: 'All' }]} />
      <select className="field__input" aria-label="Severity" value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value, page: 1 })}><option value="">Any severity</option>
        {['critical', 'high', 'medium', 'low'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
    <Card flush><Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(i: any) => o.show(i.id)} empty="No incidents" columns={[
      { key: 'n', label: 'Incident', render: (i: any) => <><strong>{i.title}</strong><div className="xs muted mono">{i.number} · {i.categoryLabel}{i.location ? ` · ${i.location}` : ''}</div></> },
      { key: 's', label: 'Severity', render: (i: any) => <Status value={tone(i.severity)} label={i.severity} /> }, { key: 'o', label: 'Owner', render: (i: any) => i.owner ?? '—' },
      { key: 'i', label: 'Impact', render: (i: any) => <span className="xs">{[i.customerImpact && 'customers', i.partnerImpact && 'partners'].filter(Boolean).join(', ') || '—'}</span> },
      { key: 'd', label: 'Detected', render: (i: any) => <span className="xs">{fmtDateTime(i.detectedAt)}</span> }, { key: 'st', label: 'Status', render: (i: any) => <Status value={tone(i.status)} label={humanize(i.status)} /> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <IncidentDrawer id={o.open} onClose={o.close} people={lk.data?.people ?? []} />}
    {o.params.get('new') === '1' && <FormDialog title="Log incident" wide onClose={o.close} initial={{ severity: 'high', category: 'failure' }} fields={[
      { name: 'title', label: 'What happened', required: true },
      { name: 'category', label: 'Category', type: 'select', half: true, options: [['outage', 'Outage'], ['failure', 'Operational failure'], ['equipment', 'Equipment'], ['delay', 'Major delay'], ['safety', 'Safety'], ['partner', 'Partner failure'], ['system', 'System dependency'], ['facility', 'Facility'], ['customer', 'Large customer impact']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'severity', label: 'Severity', type: 'select', half: true, options: ['critical', 'high', 'medium', 'low'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'location_id', label: 'Location', type: 'select', half: true, options: lk.data?.locations ?? [] }, { name: 'service', label: 'Service', half: true },
      { name: 'description', label: 'Description', type: 'textarea' }, { name: 'impact', label: 'Impact' },
      { name: 'customer_impact', label: 'Customers affected', type: 'checkbox' }, { name: 'partner_impact', label: 'Partners affected', type: 'checkbox' }]}
      onSubmit={(v) => api.post('incidents', v)} onDone={(r: any) => o.show(r.id)} />}</>;
}

function IncidentDrawer({ id, onClose, people }: { id: string; onClose: () => void; people: any[] }) {
  const q = useO(`incidents/${id}`);
  const [dlg, setDlg] = useState('');
  const step = useAction((v: any) => api.post(`incidents/${id}/step`, v), [K], 'Updated');
  const d = q.data;
  return <Dialog title={d ? `${d.number} · ${d.title}` : 'Incident'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.severity)} label={d.severity} /><Status value={tone(d.status)} label={humanize(d.status)} />
      <span className="small muted">{d.categoryLabel} · owner {d.owner ?? '—'} · commander {d.commander ?? '—'}{d.reviewer ? ` · reviewed by ${d.reviewer}` : ''}</span></div>
    {d.impact && <Alert tone="warning">{d.impact}</Alert>}
    <div className="row row--wrap">{d.next.map((s: string) => <Button key={s} size="sm" variant="outline" onClick={() => (['assigned', 'resolved'].includes(s) ? setDlg(s) : step.mutate({ to: s }))}>{humanize(s)}</Button>)}
      <Button size="sm" variant="ghost" onClick={() => setDlg('note')}>Add update</Button><Button size="sm" variant="ghost" onClick={() => setDlg('rca')}>Root cause</Button>
      <Button size="sm" variant="ghost" onClick={() => setDlg('capa')}>Corrective / preventive action</Button></div>
    {d.resolution && <p className="small"><strong>Resolution:</strong> {d.resolution}</p>}
    {d.rootCause?.root && <Card title={`Root cause (${humanize(d.rootCause.method)})`}><dl className="kv">{Object.entries(d.rootCause).map(([k, v]) => <Fragment key={k}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></Fragment>)}</dl></Card>}
    <Card title="Actions" flush><DataTable rows={d.actions} empty="No corrective actions" columns={[{ key: 'a', label: 'Action', render: (c: any) => <><strong>{humanize(c.kind)}</strong> {c.action}</> },
      { key: 'o', label: 'Owner', render: (c: any) => c.owner }, { key: 'd', label: 'Due', render: (c: any) => fmtDate(c.dueOn) }, { key: 's', label: 'Status', render: (c: any) => humanize(c.status) }]} /></Card>
    <Card title="Timeline" flush><DataTable rows={d.timeline.map((t: any, i: number) => ({ ...t, id: String(i) }))} columns={[{ key: 'a', label: 'When', render: (t: any) => <span className="xs">{fmtDateTime(t.at)}</span> },
      { key: 'e', label: 'Entry', render: (t: any) => t.entry }, { key: 'b', label: 'By', render: (t: any) => <span className="xs">{t.by}</span> }]} /></Card>
    {dlg === 'assigned' && <FormDialog title="Assign" onClose={() => setDlg('')} fields={[{ name: 'owner_id', label: 'Owner', type: 'select', options: people.map((p) => ({ value: p.id, label: p.name })) },
      { name: 'commander_id', label: 'Incident commander', type: 'select', options: people.map((p) => ({ value: p.id, label: p.name })) }]}
      onSubmit={(v) => api.post(`incidents/${id}/step`, { ...v, to: 'assigned' })} onDone={() => void q.refetch()} />}
    {dlg === 'resolved' && <FormDialog title="Resolve" onClose={() => setDlg('')} fields={[{ name: 'resolution', label: 'Resolution', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`incidents/${id}/step`, { ...v, to: 'resolved' })} onDone={() => void q.refetch()} />}
    {dlg === 'note' && <FormDialog title="Timeline update" onClose={() => setDlg('')} fields={[{ name: 'entry', label: 'Update', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`incidents/${id}/note`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'rca' && <FormDialog title="Root cause analysis" wide onClose={() => setDlg('')} initial={{ method: '5_whys', ...d.rootCause }} fields={[
      { name: 'method', label: 'Method', type: 'select', options: [['5_whys', '5 Whys'], ['fishbone', 'Fishbone / Ishikawa'], ['pareto', 'Pareto'], ['other', 'Other']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'problem', label: 'Problem statement' }, { name: 'immediate', label: 'Immediate cause' }, { name: 'contributing', label: 'Contributing factors', type: 'textarea' },
      { name: 'root', label: 'Root cause', required: true }, { name: 'evidence', label: 'Evidence' }]} onSubmit={(v) => api.post(`incidents/${id}/root_cause`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'capa' && <CapaForm path={`incidents/${id}/capa`} people={people} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

function CapaForm({ path, people, onClose, onDone, extra }: { path: string; people: any[]; onClose: () => void; onDone: () => void; extra?: any }) {
  return <FormDialog title="Corrective / preventive action" onClose={onClose} initial={{ kind: 'corrective', ...extra }} fields={[
    { name: 'kind', label: 'Kind', type: 'select', half: true, options: [{ value: 'corrective', label: 'Corrective (fix it)' }, { value: 'preventive', label: 'Preventive (stop recurrence)' }] },
    { name: 'due_on', label: 'Due', type: 'date', required: true, half: true }, { name: 'action', label: 'Action', type: 'textarea', required: true },
    { name: 'owner_id', label: 'Owner', type: 'select', options: people.map((p) => ({ value: p.id, label: p.name })) }]} onSubmit={(v) => api.post(path, { ...extra, ...v })} onDone={onDone} />;
}

export function Exceptions() {
  const [st, setSt] = useState('open');
  const [page, setPage] = useState(1);
  const q = useO('exceptions', { status: st || undefined, page });
  const [dlg, setDlg] = useState<any>(null);
  return <>{T('Exceptions', 'Operational problems that are not (yet) incidents: late work, missing resources, failed checklists, quality failures, SLA breaches. Critical and high exceptions are approved by someone other than the resolver.',
    <Button onClick={() => setDlg({ kind: 'new' })}>Raise exception</Button>)}
    <div className="toolbar"><Tabs value={st} onChange={(v) => { setSt(v); setPage(1); }} items={['open', 'actioned', 'pending_approval', 'resolved'].map((v) => ({ value: v, label: humanize(v) }))} /></div>
    <Card flush><Load q={q}>{() => <><DataTable rows={q.data.results} empty="Nothing here" columns={[
      { key: 'n', label: 'Exception', render: (e: any) => <><strong>{e.title}</strong><div className="xs muted mono">{e.number} · {e.kindLabel}{e.work ? ` · ${e.work}` : ''}</div></> },
      { key: 'p', label: 'Priority', render: (e: any) => <Status value={tone(e.priority)} label={e.priority} /> }, { key: 'o', label: 'Owner', render: (e: any) => e.owner ?? '—' },
      { key: 'd', label: 'Deadline', render: (e: any) => <span className="xs">{fmtDateTime(e.deadline)}</span> }, { key: 'c', label: 'Cause / action', render: (e: any) => <span className="xs">{e.cause} {e.action && `→ ${e.action}`}</span> },
      { key: 'a', label: '', render: (e: any) => ['open', 'actioned'].includes(e.status) && <span className="row" style={{ gap: 4 }}><Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'action', e })}>Action</Button>
        <Button size="sm" variant="outline" onClick={() => setDlg({ kind: 'resolve', e })}>Resolve</Button></span> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {dlg?.kind === 'new' && <FormDialog title="Raise exception" onClose={() => setDlg(null)} initial={{ kind: 'missing_resource', priority: 'medium' }} fields={[
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: [['late', 'Late task'], ['missing_resource', 'Missing resource'], ['capacity', 'Capacity shortage'], ['failed_checklist', 'Failed checklist'], ['missing_document', 'Missing document'], ['partner_unavailable', 'Partner not available'], ['deviation', 'Process deviation'], ['quality', 'Quality failure'], ['demand', 'Unexpected demand']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'priority', label: 'Priority', type: 'select', half: true, options: ['critical', 'high', 'medium', 'low'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'title', label: 'Title', required: true }, { name: 'cause', label: 'Cause', type: 'textarea' }]} onSubmit={(v) => api.post('exceptions', v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'action' && <FormDialog title="Action" onClose={() => setDlg(null)} fields={[{ name: 'action', label: 'Action being taken', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`exceptions/${dlg.e.id}/action`, v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'resolve' && <FormDialog title="Resolve" onClose={() => setDlg(null)} intro={['critical', 'high'].includes(dlg.e.priority) && <Alert tone="info">This goes to someone else for approval.</Alert>}
      fields={[{ name: 'resolution', label: 'Resolution', type: 'textarea', required: true }]} onSubmit={(v) => api.post(`exceptions/${dlg.e.id}/resolve`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Inspections() {
  const [st, setSt] = useState('');
  const [page, setPage] = useState(1);
  const q = useO('capa', { status: st || undefined, page });
  const lk = useO('lookups');
  const [dlg, setDlg] = useState<any>(null);
  return <>{T('Inspections & corrective actions', 'Inspections are work items with a checklist and a review. Corrective and preventive actions need evidence and are verified by someone other than their owner.',
    <Button onClick={() => setDlg({ kind: 'new' })}>New action</Button>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Inspections" flush><DataTable rows={q.data.inspections} empty="No inspections — create one as an Inspection in the work queue" columns={[
        { key: 'n', label: 'Inspection', render: (w: any) => <a href={`/operations/queue?open=${w.id}`}>{w.number} · {w.title}</a> }, { key: 'l', label: 'Location', render: (w: any) => w.location ?? '—' },
        { key: 'i', label: 'Inspector', render: (w: any) => w.inspector ?? '—' }, { key: 'q', label: 'Result', render: (w: any) => (w.quality ? <Status value={tone(w.quality)} label={w.quality} /> : '—') },
        { key: 's', label: 'Status', render: (w: any) => humanize(w.status) }]} /></Card>
      <div className="toolbar"><Tabs value={st} onChange={(v) => { setSt(v); setPage(1); }} items={[{ value: '', label: 'All' }, ...['open', 'in_progress', 'done', 'verified'].map((v) => ({ value: v, label: humanize(v) }))]} /></div>
      <Card title="Corrective & preventive actions" flush><DataTable rows={q.data.results} empty="None" columns={[
        { key: 'a', label: 'Action', render: (c: any) => <><strong>{humanize(c.kind)}</strong> {c.action}<div className="xs muted mono">{c.number} · {c.source}</div></> },
        { key: 'o', label: 'Owner', render: (c: any) => c.owner }, { key: 'd', label: 'Due', render: (c: any) => <span style={{ color: c.overdue ? 'var(--c-danger)' : undefined }}>{fmtDate(c.dueOn)}</span> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={humanize(c.status)} /> },
        { key: 'x', label: '', render: (c: any) => <span className="row" style={{ gap: 4 }}>{['open', 'in_progress'].includes(c.status) && <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'done', c })}>Mark done</Button>}
          {c.status === 'done' && <Button size="sm" variant="outline" onClick={() => void api.post(`capa/${c.id}/verified`).then(() => q.refetch())}>Verify</Button>}</span> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card></div>}</Load>
    {dlg?.kind === 'new' && <CapaForm path="capa" people={lk.data?.people ?? []} extra={{ source_type: 'audit', source_id: 'manual', source_label: 'Manual' }} onClose={() => setDlg(null)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'done' && <FormDialog title="Mark done" onClose={() => setDlg(null)} fields={[{ name: 'evidence', label: 'Evidence (what was done, reference)', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`capa/${dlg.c.id}/done`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Processes() {
  const q = useO('processes');
  const [tab, setTab] = useState('processes');
  const [dlg, setDlg] = useState('');
  return <>{T('Processes & SOPs', 'Versioned process definitions and SOPs. A new version takes effect only after approval by someone else; work keeps the version it ran under.',
    <><Button variant="outline" onClick={() => setDlg('sop')}>New SOP version</Button><Button onClick={() => setDlg('process')}>New process version</Button></>)}
    <Tabs value={tab} onChange={setTab} items={[{ value: 'processes', label: 'Processes' }, { value: 'sops', label: 'SOPs' }, { value: 'checklists', label: 'Checklist templates' }]} />
    <Load q={q}>{() => <>
      {tab === 'processes' && <Card flush><DataTable rows={q.data.processes} empty="No processes" columns={[
        { key: 'n', label: 'Process', render: (p: any) => <><strong>{p.name}</strong><div className="xs muted mono">{p.code} v{p.version}{p.changeReason ? ` · ${p.changeReason}` : ''}</div></> },
        { key: 's', label: 'Steps', render: (p: any) => <span className="xs">{p.steps.map((s: any) => s.name).join(' → ')}</span> }, { key: 'm', label: 'Maturity', render: (p: any) => humanize(p.maturity) },
        { key: 'c', label: 'Runs / late / failed', num: true, render: (p: any) => `${p.executions} / ${p.late} / ${p.failed}` },
        { key: 'st', label: 'Status', render: (p: any) => <Status value={tone(p.status)} label={humanize(p.status)} /> }]} /></Card>}
      {tab === 'sops' && <Card flush><DataTable rows={q.data.sops} empty="No SOPs" columns={[{ key: 'n', label: 'SOP', render: (s: any) => <><strong>{s.name}</strong><div className="xs muted mono">{s.code} v{s.version}</div></> },
        { key: 'r', label: 'Review', render: (s: any) => <span style={{ color: s.overdueReview ? 'var(--c-danger)' : undefined }}>{fmtDate(s.reviewOn)}{s.overdueReview ? ' (overdue — not usable)' : ''}</span> },
        { key: 'st', label: 'Status', render: (s: any) => <Status value={tone(s.status)} label={humanize(s.status)} /> }]} /></Card>}
      {tab === 'checklists' && <Card flush><DataTable rows={q.data.checklists} columns={[{ key: 'n', label: 'Template', render: (c: any) => <><strong>{c.name}</strong><div className="xs muted mono">{c.code} · {c.kind}</div></> },
        { key: 'i', label: 'Items', render: (c: any) => <span className="xs">{c.items.map((i: any) => `${i.label}${i.required ? '*' : ''}`).join(', ')}</span> }]} /></Card>}</>}</Load>
    {(dlg === 'process' || dlg === 'sop') && <FormDialog title={dlg === 'process' ? 'Process version' : 'SOP version'} wide onClose={() => setDlg('')} fields={[
      { name: 'code', label: 'Code (existing code = new version)', required: true, half: true }, { name: 'name', label: 'Name', half: true },
      { name: 'steps_text', label: 'Steps (one per line)', type: 'textarea', required: true },
      ...(dlg === 'process' ? [{ name: 'purpose', label: 'Purpose' }, { name: 'trigger', label: 'Trigger', half: true }, { name: 'change_reason', label: 'Change reason (for a new version)', half: true }]
        : [{ name: 'safety_notes', label: 'Safety notes', type: 'textarea' as const }]),
      { name: 'review_on', label: 'Review by', type: 'date', half: true }]}
      onSubmit={(v: any) => { const lines = String(v.steps_text || '').split('\n').map((x) => x.trim()).filter(Boolean);
        return api.post('processes', { ...v, what: dlg, steps: dlg === 'process' ? lines.map((n, i) => ({ key: `s${i + 1}`, name: n, required: true })) : lines }); }}
      onDone={() => void q.refetch()} />}</>;
}

export function Capacity() {
  const q = useO('capacity', { days: 7 });
  const lk = useO('lookups');
  const [dlg, setDlg] = useState(false);
  return <>{T('Capacity', 'Available vs reserved, used and expected demand per location, service and day. Partner capacity is never counted as employee capacity.', <Button onClick={() => setDlg(true)}>Set capacity</Button>)}
    <Load q={q}>{() => <div className="stack">
      <Kpis items={Object.entries(q.data.summary).map(([k, v]) => ({ label: humanize(k), value: String(v), tone: k === 'shortage' && Number(v) ? 'alert' as const : undefined }))} />
      <Card flush><DataTable rows={q.data.results} empty="No capacity recorded" columns={[{ key: 'd', label: 'Day', render: (c: any) => fmtDate(c.date) },
        { key: 'l', label: 'Where', render: (c: any) => <>{c.locationName}<div className="xs muted">{humanize(c.service || 'all')} · {c.resourceType}</div></> },
        { key: 'a', label: 'Available', num: true, render: (c: any) => `${c.available} ${c.unit}` }, { key: 'r', label: 'Reserved / used', num: true, render: (c: any) => `${c.reserved} / ${c.used}` },
        { key: 'e', label: 'Expected demand', num: true, render: (c: any) => c.expectedDemand ?? '—' }, { key: 'u', label: 'Utilization', num: true, render: (c: any) => (c.utilizationPct === null ? '—' : `${c.utilizationPct}%`) },
        { key: 's', label: '', render: (c: any) => <Status value={tone(c.state)} label={humanize(c.state)} /> }]} /></Card>
      <p className="xs muted">{q.data.note}</p></div>}</Load>
    {dlg && <FormDialog title="Set capacity" onClose={() => setDlg(false)} initial={{ resource_type: 'employee', unit: 'orders' }} fields={[
      { name: 'location_id', label: 'Location', type: 'select', required: true, options: lk.data?.locations ?? [] }, { name: 'service', label: 'Service', half: true }, { name: 'date', label: 'Date', type: 'date', half: true },
      { name: 'resource_type', label: 'Resource', type: 'select', half: true, options: ['employee', 'team', 'contractor', 'partner', 'facility', 'slot'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'unit', label: 'Unit', half: true }, { name: 'available', label: 'Available', type: 'number', required: true, half: true }, { name: 'reserved', label: 'Reserved', type: 'number', half: true },
      { name: 'expected_demand', label: 'Expected demand', type: 'number', half: true }]} onSubmit={(v) => api.post('capacity', v)} onDone={() => void q.refetch()} />}</>;
}

export function Plans() {
  const [kind, setKind] = useState('');
  const q = useO('plans', { kind: kind || undefined });
  const [dlg, setDlg] = useState(false);
  const act = useAction((v: any) => api.post(`plans/${v.id}/${v.a}`, v), [K], 'Done');
  return <>{T('Plans, launches & continuity', 'Daily to seasonal plans, launch readiness (go-live needs every area ready) and emergency / continuity plans — approved before execution. Operations coordinates; each area is owned by its module.',
    <Button onClick={() => setDlg(true)}>New plan</Button>)}
    <div className="toolbar"><Tabs value={kind} onChange={setKind} items={[{ value: '', label: 'All' }, ...['daily', 'weekly', 'monthly', 'seasonal', 'launch', 'event', 'emergency'].map((v) => ({ value: v, label: humanize(v) }))]} /></div>
    <Load q={q}>{() => <div className="stack">{q.data.results.map((p: any) => <Card key={p.id} title={`${p.title} · ${humanize(p.kind)}`} actions={<span className="row" style={{ gap: 4 }}>
      <Status value={tone(p.status)} label={humanize(p.status)} />{p.status === 'draft' && <Button size="sm" onClick={() => act.mutate({ id: p.id, a: 'submit' })}>Submit</Button>}
      {p.status === 'approved' && <Button size="sm" onClick={() => act.mutate({ id: p.id, a: 'activate' })}>Go live</Button>}
      {p.status === 'active' && <Button size="sm" variant="outline" onClick={() => act.mutate({ id: p.id, a: 'complete', review: 'Completed' })}>Complete</Button>}</span>}>
      <p className="small">{p.objective} <span className="xs muted">{fmtDate(p.startsOn)} – {fmtDate(p.endsOn)} · {p.locations.join(', ')} · work {p.workDone}/{p.work}</span></p>
      {p.readiness.length > 0 && <DataTable rows={p.readiness.map((r: any) => ({ ...r, id: r.area }))} columns={[{ key: 'a', label: 'Area', render: (r: any) => <>{r.area}<div className="xs muted">{humanize(r.ownerModule)}</div></> },
        { key: 's', label: 'Status', render: (r: any) => <select className="field__input" aria-label={`${r.area} status`} value={r.status} onChange={(e) => act.mutate({ id: p.id, a: 'readiness', area: r.area, status: e.target.value })}>
          {['pending', 'ready', 'at_risk', 'na'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select> }]} />}</Card>)}
      {!q.data.results.length && <Card><p className="small muted">No plans.</p></Card>}</div>}</Load>
    {dlg && <FormDialog title="New plan" wide onClose={() => setDlg(false)} initial={{ kind: 'launch' }} fields={[
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: ['daily', 'weekly', 'monthly', 'seasonal', 'launch', 'event', 'emergency'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'title', label: 'Title', required: true, half: true }, { name: 'objective', label: 'Objective', type: 'textarea' }, { name: 'scope', label: 'Scope' },
      { name: 'starts_on', label: 'From', type: 'date', required: true, half: true }, { name: 'ends_on', label: 'To', type: 'date', required: true, half: true }, { name: 'risks', label: 'Risks' }]}
      onSubmit={(v) => api.post('plans', v)} onDone={() => void q.refetch()} />}</>;
}

export function Improvement() {
  const q = useO('improvement');
  const [dlg, setDlg] = useState<any>(null);
  const act = useAction((v: any) => api.post(`improvement/${v.id}/${v.a}`, v), [K], 'Done');
  return <>{T('Continuous improvement', 'Ideas → approval → implementation → result, with expected and realised benefit. Finance remains the authority on costs.', <Button onClick={() => setDlg({ kind: 'new' })}>New idea</Button>)}
    <Card flush><Load q={q}>{() => <DataTable rows={q.data.results} empty="No ideas yet" columns={[
      { key: 't', label: 'Improvement', render: (i: any) => <><strong>{i.title}</strong><div className="xs muted">{i.problem}</div></> }, { key: 'o', label: 'Owner', render: (i: any) => i.owner },
      { key: 'b', label: 'Benefit (expected → realised)', render: (i: any) => <span className="xs">{JSON.stringify(i.expectedBenefit)} → {Object.keys(i.realizedBenefit).length ? JSON.stringify(i.realizedBenefit) : '—'}</span> },
      { key: 's', label: 'Status', render: (i: any) => <Status value={tone(i.status)} label={humanize(i.status)} /> },
      { key: 'a', label: '', render: (i: any) => <span className="row" style={{ gap: 4 }}>{i.status === 'idea' && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: i.id, a: 'submit' })}>Submit</Button>}
        {i.status === 'approved' && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: i.id, a: 'start' })}>Start</Button>}
        {i.status === 'implementing' && <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'done', i })}>Record result</Button>}</span> }]} />}</Load></Card>
    {dlg?.kind === 'new' && <FormDialog title="Improvement idea" onClose={() => setDlg(null)} fields={[{ name: 'title', label: 'Title', required: true }, { name: 'problem', label: 'Problem', type: 'textarea', required: true },
      { name: 'current_state', label: 'Current state' }, { name: 'proposed_state', label: 'Proposed state' }, { name: 'cost_reference', label: 'Cost reference' }]}
      onSubmit={(v) => api.post('improvement', v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'done' && <FormDialog title="Result" onClose={() => setDlg(null)} fields={[{ name: 'result', label: 'What changed', type: 'textarea', required: true },
      { name: 'hours', label: 'Time saved (hours / month)', type: 'number', half: true }, { name: 'errors', label: 'Error reduction %', type: 'number', half: true }]}
      onSubmit={(v: any) => api.post(`improvement/${dlg.i.id}/done`, { result: v.result, realized_benefit: { time_saved_hours: v.hours, error_reduction_pct: v.errors } })} onDone={() => void q.refetch()} />}</>;
}

export function Analytics() {
  const q = useO('analytics', { days: 30 });
  return <>{T('Operations analytics & KPIs', 'Configured KPIs, bottlenecks, productivity, incidents, exceptions and process maturity — from live records.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="KPIs" flush><DataTable rows={d.kpis.map((k: any) => ({ ...k, id: k.key }))} empty="No KPIs" columns={[{ key: 'n', label: 'KPI', render: (k: any) => <><strong>{k.name}</strong><div className="xs muted">{k.definition}</div></> },
        { key: 'v', label: 'Value', num: true, render: (k: any) => k.value ?? 'no data' }, { key: 't', label: 'Target', num: true, render: (k: any) => k.target ?? '—' },
        { key: 's', label: '', render: (k: any) => k.status && <Status value={tone(k.status)} label={humanize(k.status)} /> }]} /></Card>
      <Card title="Bottlenecks" flush><DataTable rows={d.bottlenecks.map((b: any, i: number) => ({ ...b, id: String(i) }))} empty="No bottlenecks detected" columns={[{ key: 'w', label: 'Where', render: (b: any) => b.where },
        { key: 'y', label: 'Why', render: (b: any) => b.why }, { key: 'n', label: 'Count', num: true, render: (b: any) => b.count }]} /></Card>
      <div className="grid grid--2">
        <Card title="Work by location" flush><DataTable rows={d.byLocation.map((r: any, i: number) => ({ ...r, id: String(i) }))} columns={[{ key: 'l', label: 'Location', render: (r: any) => r.locationCode ?? '—' },
          { key: 'n', label: 'Work', num: true, render: (r: any) => r.n }, { key: 'd', label: 'Done', num: true, render: (r: any) => r.done }, { key: 'b', label: 'SLA breached', num: true, render: (r: any) => r.breached }]} /></Card>
        <Card title="Productivity by person" flush><DataTable rows={d.byAssignee.map((r: any, i: number) => ({ ...r, id: String(i) }))} columns={[{ key: 'w', label: 'Who', render: (r: any) => r.who },
          { key: 'd', label: 'Completed', num: true, render: (r: any) => r.done }, { key: 'o', label: 'Open', num: true, render: (r: any) => r.open }]} /></Card>
        <Card title="Incidents by category" flush><DataTable rows={d.incidentsByCategory.map((r: any) => ({ ...r, id: r.category }))} empty="None" columns={[{ key: 'c', label: 'Category', render: (r: any) => humanize(r.category) },
          { key: 'n', label: 'Count', num: true, render: (r: any) => r.n }]} /></Card>
        <Card title="Process maturity" flush><DataTable rows={d.processMaturity.map((r: any) => ({ ...r, id: r.maturity }))} empty="No approved processes" columns={[{ key: 'm', label: 'Maturity', render: (r: any) => humanize(r.maturity) },
          { key: 'n', label: 'Processes', num: true, render: (r: any) => r.n }]} /></Card></div>
      <p className="xs muted">{d.note}</p></div>; }}</Load></>;
}

export function Settings() {
  const q = useO('settings');
  const [dlg, setDlg] = useState('');
  return <>{T('SLA rules & templates', 'SLA rules, escalation levels, control rules and KPI definitions. KPIs use a fixed list of formulas — never free code.',
    <><Button variant="outline" onClick={() => setDlg('sla')}>Add SLA rule</Button><Button variant="outline" onClick={() => setDlg('kpi')}>Add KPI</Button><Button onClick={() => setDlg('policy')}>Control rules</Button></>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Control rules"><dl className="kv"><dt>SLA at risk after</dt><dd>{q.data.policy.slaWarnPct}% of the time</dd>
        <dt>Escalation</dt><dd>{q.data.policy.escalationLevels.map((l: any, i: number) => `L${i + 1}: ${l.notify} after ${l.afterMinutesOverdue} min`).join(' · ')}</dd>
        <dt>Checklist required to complete</dt><dd>{q.data.policy.requireChecklistToComplete ? 'Yes' : 'No'}</dd><dt>Independent review for critical incidents</dt><dd>{q.data.policy.requireReviewToCloseCritical ? 'Yes' : 'No'}</dd>
        <dt>Capacity warning / low</dt><dd>{q.data.policy.capacityWarnPct}% / {q.data.policy.capacityLowPct}%</dd></dl></Card>
      <Card title="SLA rules" flush><DataTable rows={q.data.slas} columns={[{ key: 'n', label: 'Rule', render: (s: any) => <><strong>{s.name}</strong><div className="xs muted">{s.workType || 'any work'} · {s.priority || 'any priority'}</div></> },
        { key: 'r', label: 'Respond', num: true, render: (s: any) => (s.responseMinutes ? `${s.responseMinutes} min` : '—') }, { key: 'c', label: 'Complete', num: true, render: (s: any) => `${s.completionMinutes} min` }]} /></Card>
      <Card title="KPIs" flush><DataTable rows={q.data.kpis} columns={[{ key: 'n', label: 'KPI', render: (k: any) => k.name }, { key: 'f', label: 'Formula', render: (k: any) => <span className="mono xs">{k.formula}</span> },
        { key: 't', label: 'Target / threshold', render: (k: any) => `${k.target ?? '—'} / ${k.threshold ?? '—'}` }]} /></Card></div>}</Load>
    {dlg === 'sla' && <FormDialog title="SLA rule" onClose={() => setDlg('')} fields={[{ name: 'key', label: 'Key', required: true, half: true }, { name: 'name', label: 'Name', half: true },
      { name: 'work_type', label: 'Work type (blank = any)', half: true }, { name: 'priority', label: 'Priority', type: 'select', half: true, options: ['critical', 'high', 'medium', 'low'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'response_minutes', label: 'Respond within (min)', type: 'number', half: true }, { name: 'completion_minutes', label: 'Complete within (min)', type: 'number', required: true, half: true }]}
      onSubmit={(v) => api.post('settings', { ...v, what: 'sla' })} onDone={() => void q.refetch()} />}
    {dlg === 'kpi' && <FormDialog title="KPI" onClose={() => setDlg('')} fields={[{ name: 'key', label: 'Key', required: true, half: true }, { name: 'name', label: 'Name', half: true },
      { name: 'formula', label: 'Formula', type: 'select', required: true, options: (q.data?.formulas ?? []).map((f: any) => ({ value: f.key, label: f.label })) },
      { name: 'definition', label: 'Definition' }, { name: 'target', label: 'Target', type: 'number', half: true }, { name: 'threshold', label: 'Threshold', type: 'number', half: true },
      { name: 'higher_is_better', label: 'Higher is better', type: 'checkbox' }]} onSubmit={(v) => api.post('settings', { ...v, what: 'kpi' })} onDone={() => void q.refetch()} />}
    {dlg === 'policy' && q.data && <FormDialog title="Control rules" onClose={() => setDlg('')} initial={{ sla_warn_pct: q.data.policy.slaWarnPct, capacity_warn_pct: q.data.policy.capacityWarnPct,
      capacity_low_pct: q.data.policy.capacityLowPct, require_checklist_to_complete: q.data.policy.requireChecklistToComplete, require_review_to_close_critical: q.data.policy.requireReviewToCloseCritical }} fields={[
      { name: 'sla_warn_pct', label: 'SLA at risk after (%)', type: 'number', half: true }, { name: 'capacity_warn_pct', label: 'Capacity warning (%)', type: 'number', half: true },
      { name: 'capacity_low_pct', label: 'Under-utilized below (%)', type: 'number', half: true }, { name: 'require_checklist_to_complete', label: 'Require checklist to complete', type: 'checkbox' },
      { name: 'require_review_to_close_critical', label: 'Independent review for critical incidents', type: 'checkbox' }]} onSubmit={(v) => api.post('settings', { ...v, what: 'policy' })} onDone={() => void q.refetch()} />}</>;
}
