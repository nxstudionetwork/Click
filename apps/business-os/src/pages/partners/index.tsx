/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 8 — Partners & Suppliers: command center, organizations, relationships (Partner / Supplier 360), supplier portal. */
import { useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { apiMessage, partnersOs } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status, Tabs } from '../../components/ui';

export const RK = ['os', 'partners'];
export const RT = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Partners & Suppliers" root="/partners" title={title} desc={desc} actions={actions} />;
export function useR<T = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<T>({ queryKey: [...RK, path, query], queryFn: () => partnersOs.get<T>(path, query), enabled });
}
export function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
export const tone = (s: string) => (['active', 'completed', 'verified', 'passed', 'resolved', 'closed', 'applied'].includes(s) ? 'approved'
  : ['terminated', 'temporarily_suspended', 'rejected', 'failed', 'expired', 'under_investigation', 'critical', 'high', 'offboarded'].includes(s) ? 'rejected' : 'pending');
export const Risk = ({ level }: { level: string }) => <span className="row" style={{ gap: 4 }}><span className={`sev sev--${level === 'critical' ? 'high' : level}`} /><span className="xs">{level}</span></span>;

export function PartnersLayout() { return <ModuleShell api={partnersOs} label="Partners & Suppliers" root="/partners" icon="store" />; }

export function PartnersHome() {
  const q = useR('home');
  return <>{RT('Partners & Suppliers', 'Every external organization and every relationship with it. A partner is not a supplier, an employee or a Click business — unless that relationship is explicit.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Card title="Relationship pulse"><Kpis items={d.pulse.map((p: any) => ({ label: p.label, value: p.value, to: p.path,
        tone: ['docs_expired', 'high_risk', 'flags', 'sla', 'suspended'].includes(p.key) && p.value > 0 ? 'alert' as const : undefined }))} /></Card>
      <div className="grid grid--2">
        <Card title="Relationships by type" flush><DataTable rows={d.byKind.map((k: any) => ({ ...k, id: k.kind }))} columns={[{ key: 'k', label: 'Type', render: (k: any) => humanize(k.kind) },
          { key: 'n', label: 'Count', num: true, render: (k: any) => k.n }]} /></Card>
        <Card title="Dependency (concentration)" flush>{d.concentration.length ? <DataTable rows={d.concentration.map((c: any, i: number) => ({ ...c, id: String(i) }))} columns={[
          { key: 'a', label: 'Area', render: (c: any) => c.area }, { key: 't', label: 'Largest', render: (c: any) => c.top },
          { key: 's', label: 'Share', num: true, render: (c: any) => <span style={{ color: c.sharePct >= 60 ? 'var(--c-danger)' : undefined }}>{c.sharePct}%</span> }]} />
          : <p className="small muted" style={{ padding: 16 }}>No spend or shipment data yet.</p>}</Card>
      </div></div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Organizations() {
  const [params, setParams] = useSearchParams();
  const [f, setF] = useState({ q: '', page: 1 });
  const q = useR('organizations', { q: f.q || undefined, page: f.page });
  const [dups, setDups] = useState<any[] | null>(null);
  const open = params.get('open');
  return <>{RT('Organizations', 'One record per legal entity, holding all of its relationships with Click. Possible duplicates are shown for review — never merged automatically.',
    <><DownloadButton api={partnersOs} path="organizations" filename="organizations.csv" /><Button variant="outline" onClick={() => setParams({ import: '1' })}>Import CSV</Button><Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New organization</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ q: e.target.value, page: 1 })} placeholder="Name, ORG- code, GSTIN or PAN" aria-label="Search organizations" /></div></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(o: any) => setParams({ open: o.id })} empty="No organizations" columns={[
        { key: 'n', label: 'Organization', render: (o: any) => <><strong>{o.name}</strong><div className="xs muted mono">{o.code} · {o.type}{o.city ? ` · ${o.city}` : ''}</div></> },
        { key: 'r', label: 'Relationships', render: (o: any) => <span className="row row--wrap" style={{ gap: 4 }}>{o.relationships.map((r: any) => <span key={r.id} className="chip" title={r.status}>{r.kindLabel}</span>)}
          {!o.relationships.length && <span className="xs muted">none yet</span>}</span> },
        { key: 'k', label: 'Risk', render: (o: any) => <Risk level={o.riskLevel} /> }, { key: 's', label: 'Status', render: (o: any) => <Status value={tone(o.status)} label={humanize(o.status)} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {open && <OrgDrawer id={open} onClose={() => setParams({})} />}
    {params.get('import') === '1' && <ImportOrgs onClose={() => { setParams({}); void q.refetch(); }} />}
    {params.get('new') === '1' && <FormDialog title="New organization" wide onClose={() => { setParams({}); setDups(null); }} submitLabel="Create" initial={{ org_type: 'company', country: 'IN' }}
      intro={dups && <Alert tone="warning">Possible matches: {dups.map((x) => `${x.name} (${x.code}: ${x.why.join(', ')})`).join('; ')}. If this is the same business, add a relationship to it instead.</Alert>}
      fields={[{ name: 'legal_name', label: 'Legal name', required: true }, { name: 'trading_name', label: 'Trading name', half: true },
        { name: 'org_type', label: 'Type', type: 'select', half: true, options: [['company', 'Company'], ['llp', 'LLP'], ['partnership', 'Partnership'], ['proprietorship', 'Proprietorship'], ['trust', 'Trust / NGO'],
          ['government', 'Government'], ['foreign', 'Foreign entity'], ['other', 'Other']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'tax_id', label: 'GSTIN / tax registration', half: true }, { name: 'pan', label: 'PAN', half: true }, { name: 'registration_number', label: 'CIN / registration', half: true },
        { name: 'industry', label: 'Industry', half: true }, { name: 'phone', label: 'Phone', half: true }, { name: 'email', label: 'Email', type: 'email', half: true },
        { name: 'domain', label: 'Website domain', half: true }, { name: 'city', label: 'City', half: true }, { name: 'address', label: 'Address' },
        { name: 'confirm_not_duplicate', label: 'I reviewed the possible matches — this is a different business', type: 'checkbox' }]}
      onSubmit={async (v) => { try { return await partnersOs.post('organizations', v); } catch (e: any) { if (e.code === 'possible_duplicate') setDups(e.details?.duplicates ?? []); throw e; } }}
      onDone={(r: any) => setParams({ open: r.id })} />}</>;
}

/** Controlled import: check the file first (nothing is written), then import. Possible duplicates are skipped, never merged. */
function ImportOrgs({ onClose }: { onClose: () => void }) {
  const file = useRef<HTMLInputElement>(null);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (dry: boolean) => {
    const f = file.current?.files?.[0];
    if (!f) { setErr('Choose a CSV file.'); return; }
    const fd = new FormData();
    fd.append('file', f);
    fd.append('dry_run', dry ? 'true' : 'false');
    setBusy(true); setErr('');
    try { setRes(await partnersOs.post('organizations', fd)); } catch (e) { setErr(apiMessage(e)); } finally { setBusy(false); }
  };
  return <Dialog title="Import organizations" onClose={onClose}><div className="stack">
    <p className="small muted">CSV columns: legal_name (required), trading_name, org_type, industry, business_category, registration_number, tax_id, pan, country, state, city, address,
      postal_code, website, domain, phone, email. Check the file first — nothing is saved until you import. Possible duplicates are listed and skipped.</p>
    <input ref={file} type="file" accept=".csv,text/csv" aria-label="CSV file" onChange={() => setRes(null)} />
    {err && <Alert tone="error">{err}</Alert>}
    {res && <Alert tone={res.errors.length || res.duplicates.length ? 'warning' : 'success'}>
      {res.dryRun ? `${res.valid} of ${res.rows} rows can be imported.` : `${res.created} organizations created from ${res.rows} rows.`}
      {res.duplicates.length > 0 && <div className="xs">Possible duplicates skipped: {res.duplicates.map((d: any) => `row ${d.row} ${d.name} (${d.matches.join(', ')})`).join('; ')}</div>}
      {res.errors.length > 0 && <div className="xs">Errors: {res.errors.map((e: any) => `row ${e.row}: ${e.error}`).join('; ')}</div>}
      {res.ignoredColumns.length > 0 && <div className="xs">Ignored columns: {res.ignoredColumns.join(', ')}</div>}</Alert>}
    <div className="row"><Button variant="outline" loading={busy} onClick={() => void run(true)}>Check file</Button>
      <Button disabled={!res?.dryRun || !res.valid} loading={busy} onClick={() => void run(false)}>Import {res?.dryRun ? res.valid : ''} rows</Button></div>
  </div></Dialog>;
}

function OrgGraph({ id }: { id: string }) {
  const q = useR(`organizations/${id}/graph`);
  return <Card title="Linked records" flush><Load q={q}>{() => <DataTable rows={q.data.relationships} empty="No relationships yet" columns={[
    { key: 'r', label: 'Relationship', render: (r: any) => <><strong>{humanize(r.kind)}</strong><div className="xs muted mono">{r.relationship} · {humanize(r.status)}</div></> },
    { key: 'l', label: 'Records in other modules', render: (r: any) => <span className="xs">{r.links.map((l: any) => l.count !== undefined ? `${l.label}: ${l.count}${Number(l.value) ? ` (${money(l.value)})` : ''}` : `${humanize(l.type)}: ${l.label}`).join(' · ') || '—'}</span> },
    { key: 'd', label: 'Documents', num: true, render: (r: any) => r.documents }, { key: 'c', label: 'Open cases', num: true, render: (r: any) => r.openCases }]} />}</Load></Card>;
}

function OrgDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useR(`organizations/${id}`);
  const lk = useR('lookups');
  const [dlg, setDlg] = useState('');
  const d = q.data;
  return <Dialog title={d ? `${d.name} · ${d.code}` : 'Organization'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={humanize(d.status)} /><Risk level={d.riskLevel} /><span className="small muted">{d.type} · {d.industry || '—'}</span></div>
    <dl className="kv"><dt>Legal name</dt><dd>{d.legalName}</dd><dt>GSTIN / PAN</dt><dd className="mono">{d.taxId || '—'} / {d.pan || '—'}</dd><dt>Registration</dt><dd>{d.registrationNumber || '—'}</dd>
      <dt>Contact</dt><dd>{d.phone} {d.email} {d.website}</dd><dt>Address</dt><dd>{d.address} {d.city} {d.state}</dd>
      {d.ownership !== null && <><dt>Beneficial owners</dt><dd>{d.ownership.length ? d.ownership.map((o: any) => `${o.name} (${o.share ?? '—'}%)`).join(', ') : 'Not recorded'}</dd></>}</dl>
    <Card title="Relationships with Click" actions={<Button size="sm" onClick={() => setDlg('rel')}>Add relationship</Button>} flush><DataTable rows={d.relationshipsFull} empty="No relationship yet" columns={[
      { key: 'k', label: 'Relationship', render: (r: any) => <Link to={`/partners/relationships?open=${r.id}`}>{r.kindLabel}</Link> }, { key: 'n', label: 'Number', render: (r: any) => <span className="mono xs">{r.number}</span> },
      { key: 'l', label: 'Linked record', render: (r: any) => <span className="mono xs">{r.linked ?? '—'}</span> }, { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={r.statusLabel} /> }]} /></Card>
    <OrgGraph id={id} />
    <div className="grid grid--2">
      <Card title="Contacts" actions={<Button size="sm" variant="ghost" onClick={() => setDlg('contact')}>Add</Button>} flush><DataTable rows={d.contacts} empty="No contacts" columns={[
        { key: 'n', label: 'Name', render: (c: any) => <>{c.name}<div className="xs muted">{c.designation}</div></> }, { key: 'r', label: 'Responsible for', render: (c: any) => <span className="xs">{c.responsibilities.join(', ')}</span> },
        { key: 'c', label: 'Contact', render: (c: any) => <span className="xs">{c.phone} {c.email}</span> }]} /></Card>
      <Card title="Locations" actions={<Button size="sm" variant="ghost" onClick={() => setDlg('location')}>Add</Button>} flush><DataTable rows={d.locations} empty="No locations" columns={[
        { key: 'n', label: 'Location', render: (x: any) => <>{x.name}<div className="xs muted">{humanize(x.kind)}</div></> }, { key: 'c', label: 'City', render: (x: any) => x.city },
        { key: 'a', label: 'Serves', render: (x: any) => <span className="xs">{x.serviceArea.join(', ') || '—'}</span> }]} /></Card>
    </div>
    {dlg === 'rel' && <FormDialog title="Add relationship" onClose={() => setDlg('')} intro={<p className="small muted">Each relationship links to the record that runs it: a partner (partner app), a supplier (Procurement) or a carrier (Supply Chain).</p>}
      fields={[{ name: 'kind', label: 'Relationship type', type: 'select', required: true, options: lk.data?.kinds ?? [] },
        { name: 'partner_id', label: 'Partner record', type: 'select', options: (lk.data?.unlinkedPartners ?? []).map((p: any) => ({ value: p.id, label: `${p.name} (${p.status})` })) },
        { name: 'supplier_id', label: 'Supplier record', type: 'select', options: (lk.data?.unlinkedSuppliers ?? []).map((s: any) => ({ value: s.id, label: s.name })) },
        { name: 'carrier_id', label: 'Carrier record', type: 'select', options: (lk.data?.unlinkedCarriers ?? []).map((c: any) => ({ value: c.id, label: c.name })) },
        { name: 'category', label: 'Category', half: true }, { name: 'commercial_model', label: 'Commercial model', type: 'select', half: true,
          options: ['marketplace', 'commission_partner', 'agency', 'click_operated', 'click_owned_inventory', 'third_party_fulfillment', 'other_approved'].map((x) => ({ value: x, label: humanize(x) })) }]}
      onSubmit={(v) => partnersOs.post(`organizations/${id}/relationships`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'contact' && <FormDialog title="Add contact" onClose={() => setDlg('')} initial={{ preferred_channel: 'email' }}
      fields={[{ name: 'name', label: 'Name', required: true, half: true }, { name: 'designation', label: 'Designation', half: true }, { name: 'phone', label: 'Phone', half: true },
        { name: 'email', label: 'Email', type: 'email', half: true }, { name: 'responsibilities', label: 'Responsible for', type: 'multiselect',
          options: ['owner', 'authorized_rep', 'sales', 'operations', 'finance', 'ap', 'technical', 'support', 'compliance', 'emergency'].map((x) => ({ value: x, label: humanize(x) })) }]}
      onSubmit={(v) => partnersOs.post(`organizations/${id}/contacts`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'location' && <FormDialog title="Add location" onClose={() => setDlg('')} initial={{ kind: 'branch' }}
      fields={[{ name: 'name', label: 'Name', required: true, half: true }, { name: 'kind', label: 'Kind', type: 'select', half: true, options: ['head_office', 'branch', 'outlet', 'warehouse', 'site'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'city', label: 'City', half: true }, { name: 'postal_code', label: 'PIN', half: true }, { name: 'address', label: 'Address' }]}
      onSubmit={(v) => partnersOs.post(`organizations/${id}/locations`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Relationships() {
  const [params, setParams] = useSearchParams();
  const side = params.get('side') ?? '';
  const [f, setF] = useState({ q: '', status: '', page: 1 });
  const lk = useR('lookups');
  const q = useR('relationships', { side: side || undefined, q: f.q || undefined, status: f.status || undefined, page: f.page });
  const open = params.get('open');
  const title = side === 'partner' ? 'Partners' : side === 'supplier' ? 'Suppliers' : side === 'carrier' ? 'Carriers & 3PL' : 'Relationships';
  return <>{RT(title, side === 'partner' ? 'Businesses that serve Click customers through the platform. Click is the marketplace, not their supplier.'
    : side === 'supplier' ? 'Organizations Click buys from. Purchasing itself stays in Procurement.' : 'Every relationship with every external organization.',
  <DownloadButton api={partnersOs} path="relationships" query={{ side: side || undefined }} filename={`${title.toLowerCase().replace(/\W+/g, '-')}.csv`} />)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Organization, REL- or category" aria-label="Search relationships" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">All statuses</option>
        {(lk.data?.statuses ?? []).map((s: any) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(r: any) => setParams({ ...(side ? { side } : {}), open: r.id })} empty="Nothing here" columns={[
        { key: 'o', label: 'Organization', render: (r: any) => <><strong>{r.organization}</strong><div className="xs muted mono">{r.number} · {r.kindLabel}{r.category ? ` · ${r.category}` : ''}</div></> },
        { key: 'l', label: 'Linked record', render: (r: any) => <span className="mono xs">{r.linked ?? '—'}</span> }, { key: 'k', label: 'Risk', render: (r: any) => <Risk level={r.riskLevel} /> },
        { key: 'w', label: 'Owner', render: (r: any) => <span className="xs">{r.owner ?? '—'}</span> },
        { key: 's', label: 'Status', render: (r: any) => <><Status value={tone(r.status)} label={r.statusLabel} />{Object.keys(r.restrictions || {}).length > 0 && <span className="flag" style={{ marginLeft: 4 }}>restricted</span>}</> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {open && <Relationship360 id={open} onClose={() => setParams(side ? { side } : {})} />}</>;
}

export function Relationship360({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useR(`relationships/${id}`);
  const lk = useR('lookups');
  const [tab, setTab] = useState('overview');
  const [dlg, setDlg] = useState('');
  const act = useAction((b: any) => partnersOs.post(`relationships/${id}/${b.action}`, b), [RK], 'Done');
  const d = q.data;
  const tabs = d ? [['overview', 'Overview'], ...(d.onboarding !== undefined ? [['onboarding', 'Onboarding']] : []), ...(d.checks ? [['compliance', 'Compliance']] : []),
    ...(d.measured ? [['performance', 'Performance']] : []), ...(d.correctiveActions ? [['cases', d.side === 'partner' ? 'Complaints & cases' : 'Cases']] : []),
    ...(d.terms || d.agreements ? [['commercial', 'Commercial']] : []), ['history', 'Lifecycle & history']] : [];
  return <Dialog title={d ? `${d.organization} · ${d.kindLabel}` : 'Relationship'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} /><Risk level={d.riskLevel} /><span className="small muted mono">{d.number} · linked {d.linked ?? '—'}</span>
      <span className="grow" /><Button size="sm" variant="outline" onClick={() => setDlg('lifecycle')}>Request change</Button></div>
    <Tabs value={tab} onChange={setTab} items={tabs.map(([v, l]) => ({ value: v!, label: l! }))} />
    {tab === 'overview' && <div className="grid grid--2"><Card title="Relationship"><dl className="kv"><dt>Type</dt><dd>{d.kindLabel} ({d.side})</dd><dt>Category</dt><dd>{d.category || '—'}</dd>
      <dt>Commercial model</dt><dd>{d.commercialModel ? humanize(d.commercialModel) : '—'}</dd><dt>Territory</dt><dd>{d.territory.join(', ') || '—'}</dd>
      <dt>Capabilities</dt><dd>{d.capabilities.join(', ') || '—'}</dd><dt>Restrictions</dt><dd>{Object.keys(d.restrictions || {}).length ? JSON.stringify(d.restrictions) : 'None'}</dd>
      <dt>Active since</dt><dd>{fmtDate(d.since)}</dd></dl></Card>
      <Card title="Readiness to activate">{d.readiness.ready ? <p className="small">Onboarding complete.</p> : <ul className="small">{[...d.readiness.openItems, ...d.readiness.checks.map((c: string) => `Check: ${humanize(c)}`),
        ...d.readiness.documents.map((x: string) => `Document: ${humanize(x)}`)].map((x: string) => <li key={x}>{x}</li>)}{!d.readiness.case && <li>Onboarding not started</li>}</ul>}
        {d.users.length > 0 && <p className="xs muted">Portal users: {d.users.map((u: any) => `${u.user} (${u.role})`).join(', ')}</p>}
        {d.partnerAppUsers && <p className="xs muted">Partner app users: {d.partnerAppUsers.map((u: any) => `${u.user} (${u.role})`).join(', ') || '—'}</p>}</Card></div>}
    {tab === 'onboarding' && <Card title={d.onboarding ? `${d.onboarding.number} · ${humanize(d.onboarding.status)}` : 'Onboarding'} actions={!d.onboarding ? <Button size="sm" onClick={() => act.mutate({ action: 'onboarding' })}>Start onboarding</Button>
      : ['open', 'rejected'].includes(d.onboarding.status) ? <Button size="sm" disabled={!d.readiness.ready} onClick={() => act.mutate({ action: 'activate' })}>Submit for activation</Button> : null} flush>
      {d.onboarding && <DataTable rows={d.onboarding.items.map((i: any) => ({ ...i, id: i.key }))} columns={[{ key: 's', label: 'Section', render: (i: any) => <span className="xs">{i.section}</span> },
        { key: 'l', label: 'Item', render: (i: any) => <>{i.label}{i.required && <span className="xs muted"> · required</span>}</> }, { key: 'st', label: 'Status', render: (i: any) => humanize(i.status) },
        { key: 'a', label: '', render: (i: any) => ['open', 'rejected'].includes(d.onboarding.status) && <span className="row" style={{ gap: 4 }}>
          <Button size="sm" variant="ghost" onClick={() => act.mutate({ action: 'item', caseId: d.onboarding.id, key: i.key, status: 'done' })}>Done</Button>
          {!i.required && <Button size="sm" variant="ghost" onClick={() => act.mutate({ action: 'item', caseId: d.onboarding.id, key: i.key, status: 'na' })}>N/A</Button>}</span> }]} />}</Card>}
    {tab === 'compliance' && <div className="stack">
      <Card title="Verification" actions={<Button size="sm" variant="outline" onClick={() => setDlg('check')}>Record check</Button>} flush><DataTable rows={d.checks.map((c: any) => ({ ...c, id: c.check }))} empty="No checks yet" columns={[
        { key: 'c', label: 'Check', render: (c: any) => <>{humanize(c.check)}{d.requiredChecks.includes(c.check) && <span className="xs muted"> · required</span>}</> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={humanize(c.status)} /> }, { key: 'e', label: 'Evidence', render: (c: any) => <span className="xs">{c.evidence}{c.provider ? ` · via ${c.provider}` : ''}</span> },
        { key: 'b', label: 'By', render: (c: any) => <span className="xs">{c.by ?? '—'} {c.at ? fmtDate(c.at) : ''}</span> }]} /></Card>
      <Card title="Documents (central store)" actions={<Button size="sm" variant="outline" onClick={() => setDlg('doc')}>Add document</Button>} flush><DataTable rows={d.documents} empty="No documents" columns={[
        { key: 't', label: 'Document', render: (x: any) => <>{humanize(x.type)}<div className="xs muted mono">{x.number}</div></> }, { key: 'e', label: 'Expires', render: (x: any) => (x.expires ? fmtDate(x.expires) : 'No expiry') },
        { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> },
        { key: 'a', label: '', render: (x: any) => x.status === 'pending' && <Button size="sm" variant="ghost" onClick={() => partnersOs.post(`records/documents/${x.id}`, { status: 'verified' }).then(() => q.refetch())}>Verify</Button> }]} /></Card>
      {d.risk !== undefined && <Card title={`Risk assessment${d.risk ? ` — ${d.risk.level} (${d.risk.score})` : ''}`} actions={<Button size="sm" variant="outline" onClick={() => act.mutate({ action: 'risk' })}>Reassess</Button>}>
        {d.risk ? <ul className="small">{d.risk.factors.map((f: any, i: number) => <li key={i}><strong>{humanize(f.factor)}</strong> ({f.level}): {f.reason} <span className="xs muted">— {f.source}</span></li>)}
          {!d.risk.factors.length && <li>No risk factors found in the recorded data.</li>}</ul> : <p className="small muted">Not assessed yet.</p>}
        <p className="xs muted">Explainable and rule-based. High risk triggers a review, never automatic punishment.</p></Card>}
    </div>}
    {tab === 'performance' && <div className="stack">
      <Card title={`Scorecard${d.scorecard?.overall != null ? ` — ${d.scorecard.overall}/100` : ''}`} actions={<Button size="sm" variant="outline" onClick={() => act.mutate({ action: 'scorecard' })}>Recalculate</Button>}>
        {d.scorecard ? <dl className="kv">{Object.entries(d.scorecard.scores).map(([k, v]: any) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{v ?? '— (no data)'} <span className="xs muted">{d.scorecard.basis[k]}</span></dd></div>)}</dl>
          : <p className="small muted">No scorecard yet.</p>}</Card>
      <Card title="Measured (90 days)"><dl className="kv">{Object.entries(d.measured).filter(([k]) => !['supplierScores', 'periodDays'].includes(k)).map(([k, v]: any) =>
        <div key={k} style={{ display: 'contents' }}><dt>{humanize(k.replace(/([A-Z])/g, '_$1').toLowerCase())}</dt><dd>{v === null || v === undefined ? '—' : typeof v === 'string' && /^\d+\.\d{2}$/.test(v) ? money(v) : String(v)}</dd></div>)}</dl></Card>
      <Card title="SLAs" actions={<Button size="sm" variant="outline" onClick={() => setDlg('sla')}>Add SLA</Button>} flush><DataTable rows={d.slas} empty="No SLAs" columns={[
        { key: 'm', label: 'Metric', render: (s: any) => humanize(s.metric) }, { key: 't', label: 'Target', render: (s: any) => `${s.direction === 'max' ? '≤' : '≥'} ${s.target} ${s.unit}` },
        { key: 'b', label: 'Breaches (30 d)', num: true, render: (s: any) => s.breaches30d }, { key: 's', label: 'Status', render: (s: any) => humanize(s.status) }]} /></Card>
    </div>}
    {tab === 'cases' && <div className="stack">
      <Card title="Corrective actions" actions={<Button size="sm" variant="outline" onClick={() => setDlg('capa')}>Open CAPA</Button>} flush><DataTable rows={d.correctiveActions} empty="None" columns={[
        { key: 'n', label: 'CAPA', render: (c: any) => <span className="mono xs">{c.number}</span> }, { key: 'i', label: 'Issue', render: (c: any) => <span className="small">{c.issue}</span> },
        { key: 'o', label: 'Owner / due', render: (c: any) => <span className="xs">{c.owner} {fmtDate(c.due)}</span> }, { key: 's', label: 'Status', render: (c: any) => humanize(c.status) }]} /></Card>
      <Card title="Disputes" actions={<Button size="sm" variant="outline" onClick={() => setDlg('dispute')}>Open dispute</Button>} flush><DataTable rows={d.disputes} empty="None" columns={[
        { key: 'n', label: 'Dispute', render: (x: any) => <span className="mono xs">{x.number}</span> }, { key: 'i', label: 'Issue', render: (x: any) => <span className="small">{x.issue}</span> },
        { key: 'a', label: 'Amount', num: true, render: (x: any) => money(x.amount) }, { key: 's', label: 'Status', render: (x: any) => humanize(x.status) }]} /></Card>
      {d.complaints.length > 0 && <Card title="Customer complaints (from Customer Support)" flush><DataTable rows={d.complaints} columns={[{ key: 'c', label: 'Category', render: (c: any) => c.category },
        { key: 'o', label: 'Order', render: (c: any) => c.order ?? '—' }, { key: 's', label: 'Status', render: (c: any) => c.status }, { key: 'a', label: 'Raised', render: (c: any) => fmtDate(c.at) }]} /></Card>}
    </div>}
    {tab === 'commercial' && <div className="stack">
      {d.terms && <Card title="Supplier terms" actions={<Button size="sm" variant="outline" onClick={() => setDlg('terms')}>Propose terms</Button>} flush><DataTable rows={d.terms} empty="No terms recorded" columns={[
        { key: 'p', label: 'Payment', render: (t: any) => `${t.paymentTermsDays} days` }, { key: 'l', label: 'Lead time', render: (t: any) => (t.leadTimeDays ? `${t.leadTimeDays} d` : '—') },
        { key: 'm', label: 'MOQ / delivery', render: (t: any) => <span className="xs">{t.moq} {t.deliveryTerms}</span> }, { key: 's', label: 'Status', render: (t: any) => humanize(t.status) }]} /></Card>}
      {d.purchaseOrders?.length > 0 && <Card title="Recent purchase orders (Procurement)" flush><DataTable rows={d.purchaseOrders.map((p: any) => ({ ...p, id: p.number }))} columns={[
        { key: 'n', label: 'PO', render: (p: any) => p.number }, { key: 's', label: 'Status', render: (p: any) => p.status }, { key: 't', label: 'Total', num: true, render: (p: any) => money(p.total) }]} /></Card>}
      {d.agreements && <Card title="Commission & fees (owned by Finance)" actions={<Link to="/finance/agreements">Manage in Finance</Link>} flush><DataTable rows={d.agreements.map((a: any, i: number) => ({ ...a, id: String(i) }))}
        empty="No agreement" columns={[{ key: 'm', label: 'Model', render: (a: any) => a.model }, { key: 'c', label: 'Commission', num: true, render: (a: any) => `${a.commissionPct}%` },
          { key: 'f', label: 'Platform fee', num: true, render: (a: any) => `${a.platformFeePct}%` }, { key: 's', label: 'Status', render: (a: any) => humanize(a.status) }]} /></Card>}
    </div>}
    {tab === 'history' && <Card title="Lifecycle actions (kept permanently)" flush><DataTable rows={d.actions} empty="No changes" columns={[{ key: 'a', label: 'Action', render: (a: any) => a.action },
      { key: 'r', label: 'Reason', render: (a: any) => <span className="small">{a.reason}</span> }, { key: 'b', label: 'Requested', render: (a: any) => <span className="xs">{a.by} · {fmtDateTime(a.at)}</span> },
      { key: 's', label: 'Status', render: (a: any) => <Status value={tone(a.status)} label={humanize(a.status)} /> }]} />
      {d.offboarding && <div style={{ padding: 12 }}><strong className="small">Offboarding — {humanize(d.offboarding.status)}</strong><ul className="small">{d.offboarding.checklist.map((c: any, i: number) =>
        <li key={i}><label><input type="checkbox" checked={c.done} onChange={(e) => partnersOs.post(`records/offboarding/${d.offboarding.id}`, { index: i, done: e.target.checked }).then(() => q.refetch())} /> {c.label}</label></li>)}</ul></div>}</Card>}
    {dlg === 'lifecycle' && <FormDialog title="Request a lifecycle change" onClose={() => setDlg('')} submitLabel="Send for approval" initial={{ action: 'suspend' }}
      intro={<p className="small muted">Someone else approves. The change is applied to the partner / supplier / carrier record itself, with reason and effective date, and kept in history. Nothing is deleted.</p>}
      fields={[{ name: 'action', label: 'Change', type: 'select', options: [['suspend', 'Suspend temporarily'], ['restrict', 'Restrict'], ['investigate', 'Place under investigation'], ['reinstate', 'Reinstate'],
        ['terminate', 'Terminate (starts offboarding)'], ['expand', 'Expand scope']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'effective_date', label: 'Effective date', type: 'date', half: true }, { name: 'no_new_orders', label: 'Restrict: no new orders / POs', type: 'checkbox' },
        { name: 'cities', label: 'Cities (blocked for restrict, added for expand) — comma separated' }, { name: 'reason', label: 'Reason & evidence', type: 'textarea', required: true }]}
      onSubmit={(v: any) => { const cities = String(v.cities || '').split(',').map((x: string) => x.trim()).filter(Boolean);
        return partnersOs.post(`relationships/${id}/lifecycle`, { action: v.action, reason: v.reason, effectiveDate: v.effectiveDate || null,
          details: v.action === 'restrict' ? { noNewOrders: Boolean(v.noNewOrders), noNewPos: Boolean(v.noNewOrders), blockedCities: cities } : v.action === 'expand' ? { cities } : {} }); }}
      onDone={() => void q.refetch()} />}
    {dlg === 'check' && <FormDialog title="Record a verification check" onClose={() => setDlg('')} initial={{ method: 'document', status: 'passed' }}
      intro={<p className="small muted">Record what you actually checked. Provider results appear only when a real verification provider is connected.</p>}
      fields={[{ name: 'check', label: 'Check', type: 'select', required: true, options: lk.data?.checks ?? [] },
        { name: 'method', label: 'Method', type: 'select', half: true, options: [{ value: 'document', label: 'Document review' }, { value: 'callback', label: 'Independent call-back' }] },
        { name: 'status', label: 'Result', type: 'select', half: true, options: ['passed', 'failed', 'pending'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'evidence', label: 'Evidence checked', required: true }, { name: 'note', label: 'Note' }]} onSubmit={(v) => partnersOs.post(`relationships/${id}/check`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'doc' && <FormDialog title="Add compliance document" onClose={() => setDlg('')} intro={<p className="small muted">Upload the file to Documents and paste its id; someone other than you verifies it.</p>}
      fields={[{ name: 'doc_type', label: 'Type', required: true, half: true }, { name: 'number', label: 'Number', half: true }, { name: 'issued_on', label: 'Issued', type: 'date', half: true },
        { name: 'expires_on', label: 'Expires (blank if never)', type: 'date', half: true }, { name: 'document_id', label: 'Document id (central store)' }]}
      onSubmit={(v) => partnersOs.post(`relationships/${id}/document`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'sla' && <FormDialog title="Add SLA" onClose={() => setDlg('')} initial={{ unit: 'minutes', direction: 'max' }} intro={<p className="small muted">Goes for commercial approval before it applies.</p>}
      fields={[{ name: 'metric', label: 'Metric', required: true, half: true }, { name: 'target', label: 'Target', type: 'number', required: true, half: true },
        { name: 'unit', label: 'Unit', type: 'select', half: true, options: ['minutes', 'hours', 'percent', 'days'].map((x) => ({ value: x, label: humanize(x) })) },
        { name: 'direction', label: 'Must be', type: 'select', half: true, options: [{ value: 'max', label: 'At most' }, { value: 'min', label: 'At least' }] }]}
      onSubmit={(v) => partnersOs.post(`relationships/${id}/sla`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'capa' && <FormDialog title="Open corrective action" onClose={() => setDlg('')} fields={[{ name: 'issue', label: 'Issue', type: 'textarea', required: true },
      { name: 'source', label: 'Source', type: 'select', options: ['sla_breach', 'complaint', 'quality', 'audit', 'risk', 'other'].map((x) => ({ value: x, label: humanize(x) })) }, { name: 'due_date', label: 'Due', type: 'date' }]}
      onSubmit={(v) => partnersOs.post(`relationships/${id}/capa`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'dispute' && <FormDialog title="Open dispute" onClose={() => setDlg('')} intro={<p className="small muted">Finance owns any accounting or payment effect.</p>}
      fields={[{ name: 'issue', label: 'Issue', type: 'textarea', required: true }, { name: 'amount', label: 'Amount in dispute', type: 'number', half: true },
        { name: 'parties', label: 'Between', type: 'select', half: true, options: [['click_partner', 'Click ↔ partner'], ['click_supplier', 'Click ↔ supplier'], ['partner_customer', 'Partner ↔ customer'],
          ['partner_carrier', 'Partner ↔ carrier'], ['supplier_procurement', 'Supplier ↔ procurement']].map(([v, l]) => ({ value: v!, label: l! })) }]}
      onSubmit={(v) => partnersOs.post(`relationships/${id}/dispute`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'terms' && <FormDialog title="Propose supplier terms" onClose={() => setDlg('')} intro={<p className="small muted">Approved by commercial and Finance; then Procurement uses them on new orders.</p>}
      fields={[{ name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', required: true, half: true }, { name: 'lead_time_days', label: 'Lead time (days)', type: 'number', half: true },
        { name: 'credit_limit', label: 'Credit limit', type: 'number', half: true }, { name: 'moq', label: 'Minimum order', half: true }, { name: 'delivery_terms', label: 'Delivery terms', half: true },
        { name: 'discounts', label: 'Discounts', half: true }, { name: 'rebates', label: 'Rebates' }]} onSubmit={(v) => partnersOs.post(`relationships/${id}/terms`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
/** Supplier portal: an external user sees only their own organization's orders, documents and performance. */
export function Portal() {
  const q = useR('portal');
  const [conf, setConf] = useState<any>(null);
  return <>{RT('Supplier portal', 'Your orders from Click, your documents and your performance. Nothing about other suppliers is visible here.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card><dl className="kv"><dt>Organization</dt><dd>{d.organization}</dd><dt>Relationship</dt><dd>{d.relationship}</dd><dt>Your role</dt><dd>{humanize(d.role)}</dd>
        <dt>Performance</dt><dd>{d.performance?.overall != null ? `${d.performance.overall}/100` : 'Not scored yet'}</dd></dl></Card>
      <Card title="Purchase orders" flush><DataTable rows={d.orders} empty="No orders" columns={[{ key: 'n', label: 'PO', render: (o: any) => <span className="mono">{o.number}</span> },
        { key: 'l', label: 'Items', render: (o: any) => <span className="xs">{o.lines.map((l: any) => `${l.description} × ${l.quantity}`).join(', ')}</span> },
        { key: 'e', label: 'Expected', render: (o: any) => fmtDate(o.expected) }, { key: 't', label: 'Total', num: true, render: (o: any) => money(o.total) },
        { key: 's', label: 'Status', render: (o: any) => <>{o.status}{o.confirmation ? <div className="xs muted">{humanize(o.confirmation)}</div> : null}</> },
        { key: 'a', label: '', render: (o: any) => ['Sent to supplier', 'Approved', 'Sent'].includes(o.status) && !o.confirmation && <Button size="sm" onClick={() => setConf(o)}>Respond</Button> }]} /></Card>
      <Card title="Documents" flush><DataTable rows={d.documents.map((x: any, i: number) => ({ ...x, id: String(i) }))} empty="No documents" columns={[{ key: 't', label: 'Type', render: (x: any) => humanize(x.type) },
        { key: 's', label: 'Status', render: (x: any) => humanize(x.status) }, { key: 'e', label: 'Expires', render: (x: any) => fmtDate(x.expires) }]} /></Card></div>; }}</Load>
    {conf && <FormDialog title={`Respond to ${conf.number}`} onClose={() => setConf(null)} initial={{ result: 'accepted' }}
      fields={[{ name: 'result', label: 'Response', type: 'select', options: [['accepted', 'Accept'], ['accepted_with_changes', 'Accept with changes'], ['partially_accepted', 'Partially accept'], ['rejected', 'Reject']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'confirmed_delivery', label: 'Delivery date', type: 'date' }, { name: 'note', label: 'Note to Click procurement', type: 'textarea' }]}
      onSubmit={(v) => partnersOs.post(`portal/orders/${conf.id}/confirm`, v)} onDone={() => void q.refetch()} />}</>;
}
