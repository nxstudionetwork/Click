/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 15 — Legal & Contracts: command center, legal requests, the contract repository and contract workspace (versions,
 * checklist, risk, negotiation, sign-offs, signature, execution, amendments, renewal and termination), obligations, renewals,
 * matters, deadlines, holds, counsel, the legal library, entities and signatories, IP, analytics and settings.
 * Every list and form comes from the API's registers; the API decides who sees and does what. Nothing here is legal advice. */
import { useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button } from '@click/ui';
import { legalApi } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Register, regTone } from '../../components/Register';
import { Alert, Card, LoadingRows, QueryError, Status, Tabs } from '../../components/ui';

const api = legalApi;
const K = ['os', 'legal'];
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Legal" root="/legal" title={title} desc={desc} actions={actions} />;
function useL<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} onRetry={() => void q.refetch()} />;
  return <>{children()}</>;
}
function TabBar<V extends string>({ items, initial }: { items: { value: V; label: string }[]; initial: V }) {
  const [p, setP] = useSearchParams();
  const v = (p.get('tab') as V) || initial;
  return { v, bar: <Tabs value={v} onChange={(x) => setP({ tab: x })} items={items} /> };
}
const risk = (r?: string | null) => (r ? <Status value={r === 'low' ? 'approved' : ['high', 'critical'].includes(r) ? 'rejected' : 'pending'} label={humanize(r)} /> : '—');
const errMsg = (e: any) => e?.message ?? 'That didn’t work.';
const NOT_ADVICE = 'Summaries and scores here organise records and dates — they are not legal advice.';

export function LegalLayout() { return <ModuleShell api={api} label="Legal" root="/legal" icon="scale" />; }

function ContractTable({ rows, empty = 'No contracts' }: { rows: any[]; empty?: string }) {
  return <DataTable rows={rows} empty={empty} columns={[
    { key: 'c', label: 'Contract', render: (c: any) => <><Link to={`/legal/contracts/${c.id}`}><strong>{c.title}</strong></Link><div className="xs muted mono">{c.number} · {c.type}</div></> },
    { key: 'p', label: 'Counterparty', render: (c: any) => c.party ?? '—' },
    { key: 'e', label: 'Expires', render: (c: any) => (c.endsOn ? fmtDate(c.endsOn) : '—') },
    { key: 'n', label: 'Notice by', render: (c: any) => (c.noticeDeadline ? <>{fmtDate(c.noticeDeadline)}{c.renewalType === 'automatic' && <div className="xs muted">auto-renews</div>}</> : '—') },
    { key: 'r', label: 'Risk', render: (c: any) => risk(c.risk) },
    { key: 's', label: 'Status', render: (c: any) => <Status value={regTone(c.status)} label={c.statusLabel} /> }]} />;
}

export function LegalHome() {
  const q = useL('home');
  return <>{T('Legal command center', 'Contracts in flight, renewals and notice deadlines, obligations, matters and legal deadlines — limited to what you are allowed to see.',
    <Link className="btn btn--outline" to="/legal/requests">Ask Legal</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.contracts && <Kpis items={[{ label: 'Active contracts', value: d.contracts.active, to: '/legal/contracts' }, { label: 'Drafting / negotiating', value: d.contracts.drafting },
        { label: 'Awaiting sign-off', value: d.contracts.pendingApproval }, { label: 'Awaiting signature', value: d.contracts.pendingSignature },
        { label: 'Expiring in 90 days', value: d.contracts.expiring90, to: '/legal/renewals', tone: d.contracts.expiring90 ? 'alert' : undefined },
        { label: 'High-risk live', value: d.contracts.highRisk }]} />}
      {d.obligations && <Kpis items={[{ label: 'Obligations due in 7 days', value: d.obligations.due7, to: '/legal/obligations' },
        { label: 'Overdue', value: d.obligations.overdue, tone: d.obligations.overdue ? 'alert' : undefined }, { label: 'Breached', value: d.obligations.breached, tone: d.obligations.breached ? 'alert' : undefined },
        { label: 'Evidence to review', value: d.obligations.toReview }]} />}
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone === 'danger' ? 'error' : a.tone}><Link to={a.link}>{a.label}</Link></Alert>)}</Card>}
      {d.expiring && <Card title="Expiring in the next 90 days" flush><ContractTable rows={d.expiring} empty="Nothing expiring soon" /></Card>}
      <div className="grid grid--2">
        {d.matters && <Card title="Matters"><dl className="kv"><dt>Open</dt><dd>{d.matters.open}</dd><dt>Disputes & litigation</dt><dd>{d.matters.litigation}</dd>
          <dt>High risk</dt><dd>{d.matters.highRisk}</dd></dl><Link className="small" to="/legal/matters">Open matters →</Link></Card>}
        {d.requests && <Card title="Legal requests"><dl className="kv"><dt>New / triage</dt><dd>{d.requests.new}</dd><dt>Assigned to me</dt><dd>{d.requests.mine}</dd>
          <dt>Waiting for information</dt><dd>{d.requests.waiting}</dd></dl><Link className="small" to="/legal/requests">Open requests →</Link></Card>}
        <Card title="My requests" flush><DataTable rows={d.myRequests} empty="You haven’t asked Legal anything yet" columns={[
          { key: 't', label: 'Request', render: (r: any) => <><Link to={`/legal/requests?open=${r.id}`}><strong>{r.title}</strong></Link><div className="xs muted mono">{r.number}</div></> },
          { key: 's', label: 'Status', render: (r: any) => <Status value={regTone(r.status)} label={r.statusLabel} /> }]} /></Card></div>
      {d.deadlines && <Card title="Legal deadlines (next 14 days)" flush><DataTable rows={d.deadlines} empty="No deadlines in the next two weeks" columns={[
        { key: 't', label: 'Deadline', render: (x: any) => <><strong>{x.title}</strong><div className="xs muted">{x.kind}{x.of ? ` · ${x.of}` : ''}</div></> },
        { key: 'd', label: 'Due', render: (x: any) => <span className={x.overdue ? 'text-danger' : ''}>{fmtDate(x.dueOn)}</span> }, { key: 'o', label: 'Owner', render: (x: any) => x.owner ?? '—' }]} /></Card>}
    </div>; }}</Load></>;
}

export function Requests() {
  return <>{T('Legal requests', 'One front door to Legal — contracts, NDAs, reviews, advice, disputes, privacy, employment and regulatory questions. You see your own requests; Legal triages them.')}
    <Register api={api} kind="requests" title="" qk={K} /></>;
}

export function Contracts() {
  return <>{T('Contracts', 'Every agreement with its parties, dates, renewal and notice terms, risk and confidentiality. Values are shown only to people who manage contracts.')}
    <Register api={api} kind="contracts" title="" qk={K} renderExtra={(c) => <Link className="btn btn--outline btn--sm" to={`/legal/contracts/${c.id}`}>Open contract workspace</Link>} /></>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function ContractWorkspace() {
  const { id } = useParams();
  const nav = useNavigate();
  const q = useL(`contracts/${id}`);
  const tabs = TabBar({ initial: 'overview', items: [{ value: 'overview', label: 'Overview' }, { value: 'versions', label: 'Versions' }, { value: 'review', label: 'Review & risk' },
    { value: 'negotiation', label: 'Negotiation' }, { value: 'approval', label: 'Sign-off & signature' }, { value: 'obligations', label: 'Obligations' },
    { value: 'deadlines', label: 'Deadlines' }] as const });
  const act = useAction((v: { action: string; body?: any }) => api.post(`contracts/${id}/${v.action}`, v.body ?? {}), [K], 'Done');
  const [dialog, setDialog] = useState<null | 'terminate' | 'renewal' | 'amendment' | 'addendum' | 'version' | 'counter'>(null);
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data; const c = d.contract; const live = ['executed', 'active', 'expiring'].includes(c.status); const editable = ['draft', 'review', 'negotiation'].includes(c.status);
  const child = (action: string) => api.post(`contracts/${id}/${action}`, {}).then((r: any) => nav(`/legal/contracts/${r.id}`));
  return <>{T(c.title, <>{c.number} · {c.type} · {c.party ?? '—'} · {c.statusLabel}{c.classification !== 'internal' ? ` · ${humanize(c.classification)}` : ''}</>, d.canManage && <div className="row row--wrap">
    {editable && <Button onClick={() => act.mutate({ action: 'submit' })} loading={act.isPending}>Send for sign-off</Button>}
    {c.status === 'pending_signature' && <Button onClick={() => act.mutate({ action: 'execute' })} loading={act.isPending}>Execute</Button>}
    {live && <><Button variant="outline" onClick={() => void child('amendment')}>Amend</Button><Button variant="outline" onClick={() => void child('addendum')}>Addendum</Button>
      <Button variant="outline" onClick={() => setDialog('renewal')}>Renewal decision</Button><Button variant="ghost" onClick={() => setDialog('terminate')}>Request termination</Button></>}
    {c.status === 'expired' && <Button variant="outline" onClick={() => void child('renewal')}>Renew</Button>}</div>)}
    {act.error && <Alert tone="error">{errMsg(act.error)}</Alert>}
    {d.hold && <Alert tone="warning">Under legal hold — this contract and its documents are preserved and can’t be cancelled, archived or deleted.</Alert>}
    {d.gaps?.length > 0 && <Alert tone="warning">Before sign-off: {d.gaps.join('; ')}.</Alert>}
    {d.termination && <Alert tone={d.termination.status === 'approved' ? 'success' : 'info'}>Termination ({humanize(d.termination.type)}) — {humanize(d.termination.status)}; effective {d.termination.effectiveOn ?? '—'}. {d.termination.reason}</Alert>}
    {tabs.bar}
    {tabs.v === 'overview' && <div className="stack">
      <Kpis items={[{ label: 'Starts', value: d.dates.startsOn ? fmtDate(d.dates.startsOn) : '—' }, { label: 'Ends', value: d.dates.endsOn ? fmtDate(d.dates.endsOn) : '—' },
        { label: 'Notice deadline', value: d.dates.noticeDeadline ? fmtDate(d.dates.noticeDeadline) : '—', tone: c.renewalType === 'automatic' ? 'alert' : undefined },
        { label: 'Risk', value: humanize(d.risk.level) }, ...(c.value !== undefined ? [{ label: 'Value (reference)', value: money(c.value) }] : [])]} />
      <div className="grid grid--2">
        <Card title="Terms"><dl className="kv"><dt>Click entity</dt><dd>{d.entity ?? '—'}</dd><dt>Governing law</dt><dd>{d.terms.governingLaw || '—'}</dd>
          <dt>Jurisdiction</dt><dd>{d.terms.jurisdiction || '—'}</dd><dt>Renewal</dt><dd>{d.terms.renewalType} · {d.terms.noticeDays} days’ notice</dd>
          <dt>Payment terms</dt><dd>{d.terms.paymentTerms || '—'}</dd><dt>Liability cap</dt><dd>{d.terms.liabilityCap || '—'}</dd>
          <dt>Personal data</dt><dd>{d.terms.dataProcessing ? 'Processed or shared' : 'No'}</dd><dt>Non-standard clauses</dt><dd>{d.terms.nonStandard ? 'Yes' : 'No'}</dd>
          <dt>Signed / effective</dt><dd>{d.dates.signedOn ? fmtDate(d.dates.signedOn) : '—'} / {d.dates.effectiveOn ? fmtDate(d.dates.effectiveOn) : '—'}</dd></dl></Card>
        <Card title="Related records"><dl className="kv"><dt>Purpose</dt><dd>{d.purpose || '—'}</dd>
          {d.parent && <><dt>{humanize(d.relation)} of</dt><dd><Link to={`/legal/contracts/${d.parent.id}`}>{d.parent.number} · {d.parent.title}</Link></dd></>}
          <dt>Procurement contract</dt><dd>{d.related.procurement ?? '—'}</dd><dt>Customer account</dt><dd>{d.related.account ?? '—'}</dd><dt>Project</dt><dd>{d.related.project ?? '—'}</dd></dl>
          {d.children.length > 0 && <><h4>Amendments, addenda & renewals</h4>{d.children.map((x: any) => <div key={x.id} className="small"><Link to={`/legal/contracts/${x.id}`}>{x.number}</Link> · {humanize(x.relation)} · {x.title} · {x.status}</div>)}</>}</Card></div>
      {d.integrity.executed && <Alert tone={d.integrity.intact ? 'success' : 'error'}>{d.integrity.intact ? 'Executed copy intact — its fingerprint matches the signed version.' : 'The executed copy no longer matches the signed version. Investigate.'}
        <span className="xs mono"> {String(d.integrity.sha256).slice(0, 16)}…</span></Alert>}
    </div>}
    {tabs.v === 'versions' && <Versions d={d} id={id!} onAdd={() => setDialog('version')} />}
    {tabs.v === 'review' && <Review d={d} id={id!} editable={editable && d.canManage} />}
    {tabs.v === 'negotiation' && <Register api={api} kind="negotiation" title="Negotiation points" base={{ contract_id: id }} qk={K} />}
    {tabs.v === 'approval' && <Approval d={d} id={id!} onCounter={() => setDialog('counter')} />}
    {tabs.v === 'obligations' && <Register api={api} kind="obligations" title="Obligations" base={{ contract_id: id }} qk={K} renderExtra={(o) => <Evidence o={o} />} />}
    {tabs.v === 'deadlines' && <Register api={api} kind="deadlines" title="Deadlines & notices" base={{ contract_id: id }} qk={K} />}
    {dialog === 'terminate' && <FormDialog title="Request termination" onClose={() => setDialog(null)} intro={<p className="small muted">Termination goes through approval. Obligations that survive termination stay open.</p>}
      fields={[{ name: 'type', label: 'Termination type', type: 'select', required: true, options: ['expiry', 'mutual', 'convenience', 'cause', 'non_renewal', 'regulatory', 'breach'].map((v) => ({ value: v, label: humanize(v) })) },
        { name: 'effective_on', label: 'Effective date', type: 'date', required: true }, { name: 'reason', label: 'Reason', type: 'textarea', required: true },
        { name: 'data_return', label: 'Data return / deletion', type: 'textarea' }, { name: 'settlement_ref', label: 'Settlement reference' }]}
      onSubmit={(v) => api.post(`contracts/${id}/terminate`, v)} onDone={() => void q.refetch()} />}
    {dialog === 'renewal' && <FormDialog title="Renewal decision" onClose={() => setDialog(null)} intro={<p className="small muted">The system never renews or gives notice by itself. Decide before {d.dates.noticeDeadline ? fmtDate(d.dates.noticeDeadline) : 'the notice deadline'}.</p>}
      fields={[{ name: 'decision', label: 'Decision', type: 'select', required: true, options: [{ value: 'renew', label: 'Renew (creates a renewal contract)' }, { value: 'renegotiate', label: 'Renegotiate' }, { value: 'not_renew', label: 'Do not renew' }] }]}
      onSubmit={(v) => api.post(`contracts/${id}/renewal-decision`, v)} onDone={(r: any) => (r?.number ? nav(`/legal/contracts/${r.id}`) : void q.refetch())} />}
    {dialog === 'version' && <FormDialog title="Add a version" wide onClose={() => setDialog(null)} fields={[
      { name: 'kind', label: 'Kind', type: 'select', required: true, options: [['draft', 'Draft'], ['redline', 'Internal redline'], ['counterparty', 'Counterparty markup'], ['final', 'Final for signature']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'summary', label: 'What changed' }, { name: 'body', label: 'Text', type: 'textarea', required: true }]} initial={{ kind: 'draft' }}
      onSubmit={(v) => api.post(`contracts/${id}/version`, v)} onDone={() => void q.refetch()} />}
    {dialog === 'counter' && <FormDialog title="Record counterparty signature" onClose={() => setDialog(null)} fields={[{ name: 'name', label: 'Signed by', required: true },
      { name: 'method', label: 'Method', type: 'select', options: ['e-signature', 'wet ink', 'digital certificate'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'reference', label: 'Evidence reference (envelope / document no.)', required: true }]} initial={{ method: 'e-signature' }}
      onSubmit={(v) => api.post(`contracts/${id}/sign`, { ...v, party: 'counterparty' })} onDone={() => void q.refetch()} />}
  </>;
}

function Versions({ d, id, onAdd }: { d: any; id: string; onAdd: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const v = useL(`contracts/${id}/versions/${open}`, {}, !!open);
  const canAdd = d.canManage && ['draft', 'review', 'negotiation', 'pending_signature'].includes(d.contract.status);
  return <div className="stack">
    <Card title="Versions" flush actions={canAdd && <Button size="sm" onClick={onAdd}>Add version</Button>}><DataTable rows={d.versions} onRow={(x: any) => setOpen(x.id)} empty="No versions yet" columns={[
      { key: 'v', label: 'Version', render: (x: any) => <strong>v{x.version}</strong> }, { key: 'k', label: 'Kind', render: (x: any) => x.kind },
      { key: 's', label: 'Summary', render: (x: any) => x.summary || '—' }, { key: 'a', label: 'Author', render: (x: any) => x.author ?? '—' },
      { key: 't', label: 'When', render: (x: any) => <span className="xs">{fmtDateTime(x.at)}</span> }, { key: 'h', label: 'Fingerprint', render: (x: any) => <span className="mono xs">{x.sha256}</span> }]} /></Card>
    {open && <Card title="Changes from the previous version">{v.isPending ? <LoadingRows /> : v.error ? <QueryError error={v.error} /> :
      <pre className="xs" style={{ whiteSpace: 'pre-wrap', maxHeight: 360, overflow: 'auto' }}>{(v.data.diff.length ? v.data.diff : [v.data.body]).join('\n')}</pre>}</Card>}
  </div>;
}

function Review({ d, id, editable }: { d: any; id: string; editable: boolean }) {
  const act = useAction((v: { action: string; body: any }) => api.post(`contracts/${id}/${v.action}`, v.body), [K], 'Saved');
  const [confirm, setConfirm] = useState(false);
  return <div className="stack">
    {act.error && <Alert tone="error">{errMsg(act.error)}</Alert>}
    <Card title="Review checklist" flush><DataTable rows={d.checklist.map((x: any) => ({ ...x, id: x.item }))} empty="No checklist for this contract type" columns={[
      { key: 'i', label: 'Item', render: (x: any) => x.item }, { key: 'b', label: 'By', render: (x: any) => x.by ?? '—' },
      { key: 'd', label: 'Done', render: (x: any) => (editable ? <input type="checkbox" checked={!!x.done} aria-label={x.item}
        onChange={(e) => act.mutate({ action: 'checklist', body: { item: x.item, done: e.target.checked } })} /> : x.done ? 'Yes' : 'No') }]} /></Card>
    <Card title="Risk" actions={editable && <div className="row"><Button size="sm" variant="ghost" onClick={() => act.mutate({ action: 'reassess', body: {} })}>Reassess</Button>
      <Button size="sm" variant="outline" onClick={() => setConfirm(true)}>Confirm level</Button></div>}>
      <p className="small">Suggested: <strong>{humanize(d.risk.suggested ?? d.risk.level)}</strong> (score {d.risk.score ?? '—'}) · Current: {risk(d.risk.level)}
        {d.risk.confirmedBy ? <span className="muted"> · confirmed by {d.risk.confirmedBy}</span> : <span className="muted"> · not yet confirmed by Legal</span>}</p>
      <DataTable rows={(d.risk.factors ?? []).map((f: any, i: number) => ({ ...(Array.isArray(f) ? { key: f[0], points: f[1], why: f[2] } : f), id: String(i) }))} empty="No risk factors" columns={[
        { key: 'w', label: 'Why', render: (f: any) => f.why ?? f.reason ?? '—' }, { key: 'p', label: 'Points', num: true, render: (f: any) => f.points ?? '—' }]} />
      <p className="xs muted">{NOT_ADVICE}</p></Card>
    <Card title="Required sign-offs"><div className="row row--wrap">{d.requiredSignoffs.map((s: any) => <span key={s.key} className="badge">{s.label}</span>)}</div></Card>
    {confirm && <FormDialog title="Confirm risk level" onClose={() => setConfirm(false)} fields={[{ name: 'level', label: 'Level', type: 'select', required: true,
      options: ['low', 'medium', 'high', 'critical'].map((v) => ({ value: v, label: humanize(v) })) }]} initial={{ level: d.risk.suggested ?? d.risk.level }}
      onSubmit={(v) => api.post(`contracts/${id}/confirm-risk`, v)} onDone={() => undefined} />}
  </div>;
}

function Approval({ d, id, onCounter }: { d: any; id: string; onCounter: () => void }) {
  const sign = useAction(() => api.post(`contracts/${id}/sign`, { party: 'click', method: 'e-signature' }), [K], 'Signature recorded');
  return <div className="stack">
    <Card title="Sign-offs" flush><DataTable rows={d.approvals.map((a: any) => ({ ...a, id: a.signoff }))} empty="Not sent for sign-off yet" columns={[
      { key: 's', label: 'Sign-off', render: (a: any) => humanize(a.signoff) },
      { key: 'r', label: 'Approval', render: (a: any) => <Link to={`/approvals?open=${a.id}`}>Open request</Link> },
      { key: 't', label: 'Status', render: (a: any) => <Status value={regTone(a.status)} label={humanize(a.status ?? 'pending')} /> }]} /></Card>
    <Card title="Signatures" flush actions={<div className="row">{d.canSign && <Button size="sm" onClick={() => sign.mutate(undefined)} loading={sign.isPending}>Sign for Click</Button>}
      {d.canManage && d.contract.status === 'pending_signature' && <Button size="sm" variant="outline" onClick={onCounter}>Record counterparty signature</Button>}</div>}>
      {sign.error && <Alert tone="error">{errMsg(sign.error)}</Alert>}
      <DataTable rows={d.signatures.map((s: any, i: number) => ({ ...s, id: String(i) }))} empty="No signatures yet" columns={[
        { key: 'p', label: 'Party', render: (s: any) => humanize(s.party) }, { key: 'n', label: 'Name', render: (s: any) => <>{s.name}{s.title && <div className="xs muted">{s.title}</div>}</> },
        { key: 'm', label: 'Method', render: (s: any) => s.method }, { key: 'r', label: 'Reference', render: (s: any) => s.reference || '—' },
        { key: 'v', label: 'On version', render: (s: any) => `v${s.version}` }, { key: 'a', label: 'When', render: (s: any) => <span className="xs">{fmtDateTime(s.at)}</span> }]} />
      <p className="xs muted">Signing happens in an approved e-signature tool or on paper; this records who signed which version. Click signatories need current authority for this entity, value and contract type.</p></Card>
  </div>;
}

function Evidence({ o }: { o: any }) {
  const [add, setAdd] = useState(false);
  return <Card title="Evidence" actions={<Button size="sm" variant="outline" onClick={() => setAdd(true)}>Add evidence</Button>}>
    {(o.values?.evidence ?? []).length ? (o.values.evidence as any[]).map((e: any, i: number) => <div key={i} className="small">{humanize(String(e.kind ?? 'evidence'))} · {e.reference ?? String(e)}{e.by ? ` · ${e.by}` : ''}</div>)
      : <p className="small muted">No evidence yet. The owner attaches it; someone else reviews it and completes the obligation.</p>}
    {add && <FormDialog title="Add evidence" onClose={() => setAdd(false)} fields={[{ name: 'kind', label: 'Type', type: 'select', required: true,
      options: ['document', 'report', 'certificate', 'invoice', 'system', 'approval', 'audit'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'reference', label: 'Reference (document no., report, certificate…)', required: true }, { name: 'note', label: 'Note', type: 'textarea' }]} initial={{ kind: 'document' }}
      onSubmit={(v) => api.post(`obligations/${o.id}/evidence`, v)} onDone={() => undefined} />}
  </Card>;
}

export function Obligations() {
  return <>{T('Obligations', 'Every commitment with an owner, due date and evidence. The owner submits evidence; someone else reviews and completes it. Overdue items escalate automatically.')}
    <Register api={api} kind="obligations" title="" qk={K} renderExtra={(o) => <Evidence o={o} />} /></>;
}

export function Renewals() {
  const [days, setDays] = useState(180);
  const q = useL('renewals', { days });
  return <>{T('Renewals & expiry', 'Contracts ending soon, with their notice deadlines. The system never renews, gives notice or terminates by itself.',
    <select className="field__input" aria-label="Horizon" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[90, 180, 365, 730].map((n) => <option key={n} value={n}>Next {n} days</option>)}</select>)}
    <Load q={q}>{() => <div className="stack"><Kpis items={[{ label: 'Ending in window', value: q.data.rows.length }, { label: 'Auto-renewing', value: q.data.autoRenewing, tone: q.data.autoRenewing ? 'alert' : undefined }]} />
      <Card flush><ContractTable rows={q.data.rows} empty="Nothing ends in this window" /></Card><p className="xs muted">{q.data.note}</p></div>}</Load></>;
}

export function Matters() {
  return <>{T('Legal matters', 'Disputes, litigation, claims, regulatory and advisory matters. Privileged matters are visible only to the matter team and people cleared for privileged material.')}
    <Register api={api} kind="matters" title="" qk={K} renderExtra={(m) => <div className="stack">
      <Register api={api} kind="deadlines" title="Deadlines" base={{ matter_id: m.id }} qk={K} />
      <Register api={api} kind="communications" title="Notices & communications" base={{ matter_id: m.id }} qk={K} /></div>} /></>;
}

export function Deadlines() {
  return <>{T('Deadlines & notices', 'Filing, hearing, response and contractual notice deadlines. A missed deadline needs a reason.')}<Register api={api} kind="deadlines" title="" qk={K} /></>;
}

export function Holds() {
  return <>{T('Legal holds', 'Records under preservation can’t be deleted, archived or cancelled until the hold is released with a reason. Custodians are notified.')}<Register api={api} kind="holds" title="" qk={K} /></>;
}

export function Counsel() {
  const t = TabBar({ initial: 'counsel', items: [{ value: 'counsel', label: 'Firms' }, { value: 'engagements', label: 'Engagements' }] as const });
  return <>{T('External counsel', 'Law firms come from the organization master. Engagements need a conflict check and approval before work starts.')}
    {t.bar}<Register key={t.v} api={api} kind={t.v} title="" qk={K} /></>;
}

export function Library() {
  const t = TabBar({ initial: 'templates', items: [{ value: 'templates', label: 'Templates' }, { value: 'clauses', label: 'Clauses' }, { value: 'types', label: 'Contract types' }] as const });
  return <>{T('Templates & clauses', 'Approved templates and clauses with fallback positions. Only General Counsel approves library content; drafts aren’t used in contracts.')}
    {t.bar}<Register key={t.v} api={api} kind={t.v} title="" qk={K} /></>;
}

export function Entities() {
  const t = TabBar({ initial: 'entities', items: [{ value: 'entities', label: 'Legal entities' }, { value: 'signatories', label: 'Authorized signatories' }] as const });
  return <>{T('Entities & signatories', 'Which Click entity contracts, and who may sign for it — by value, contract type and dates. Signature authority is checked at signing.')}
    {t.bar}<Register key={t.v} api={api} kind={t.v} title="" qk={K} /></>;
}

export function Ip() {
  return <>{T('IP & registrations', 'Trademarks, copyrights, patents, domains and business licences with renewal dates.')}<Register api={api} kind="assets" title="" qk={K} /></>;
}

export function Analytics() {
  const q = useL('analytics');
  return <>{T('Legal analytics', 'Contract volume, cycle time, risk, obligations and renewals — counted from records you can see.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Average cycle (days)', value: d.cycleDaysAvg ?? '—', hint: 'Created → signed' },
        { label: 'Obligations on time', value: d.obligations.completedOnTimePct === null ? '—' : `${d.obligations.completedOnTimePct}%` },
        { label: 'Overdue obligations', value: d.obligations.overdue, tone: d.obligations.overdue ? 'alert' : undefined }, { label: 'Breached', value: d.obligations.breached },
        ...(d.valueLive !== undefined ? [{ label: 'Live contract value', value: money(d.valueLive) }] : []), ...(d.spendReference !== undefined ? [{ label: 'Legal spend (reference)', value: money(d.spendReference) }] : [])]} />
      <div className="grid grid--2">
        <Card title="By status"><dl className="kv">{Object.entries(d.byStatus).map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></div>)}</dl></Card>
        <Card title="Live contracts by risk"><dl className="kv">{Object.entries(d.byRisk).map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></div>)}</dl></Card>
        <Card title="By type" flush><DataTable rows={d.byType.map((x: any) => ({ ...x, id: x.contractTypeName }))} columns={[{ key: 't', label: 'Type', render: (x: any) => x.contractTypeName }, { key: 'n', label: 'Contracts', num: true, render: (x: any) => x.n }]} /></Card>
        <Card title="Contracts ending — next 12 months" flush><DataTable rows={d.renewalsNext12m.map((x: any) => ({ ...x, id: x.month }))} columns={[{ key: 'm', label: 'Month', render: (x: any) => x.month }, { key: 'n', label: 'Ending', num: true, render: (x: any) => x.count }]} /></Card>
        {d.matters && <Card title="Matters by type"><dl className="kv">{Object.entries(d.matters).map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></div>)}</dl></Card>}
      </div><p className="xs muted">{NOT_ADVICE}</p></div>; }}</Load></>;
}

export function Settings() {
  const q = useL('settings');
  const [edit, setEdit] = useState(false);
  return <>{T('Legal settings', 'Sign-off thresholds, strict segregation of duties, renewal reminders and obligation escalation. Changes are audited.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="Settings" actions={d.canConfigure && <Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>}><dl className="kv">
        <dt>Finance sign-off from</dt><dd>{money(d.financeSignoffFrom)}</dd><dt>Executive sign-off from</dt><dd>{money(d.executiveSignoffFrom)}</dd>
        <dt>Strict segregation from risk</dt><dd>{humanize(d.strictSodFromRisk)}</dd><dt>Renewal reminders</dt><dd>{(d.renewalReminderDays ?? []).join(', ')} days before notice deadline</dd>
        <dt>Obligation escalation</dt><dd>{(d.obligationEscalationDays ?? []).join(', ')} days overdue</dd></dl></Card>
      <Card title="Sign-offs" flush><DataTable rows={d.signoffs.map((s: any) => ({ ...s, id: s.key }))} columns={[{ key: 'l', label: 'Sign-off', render: (s: any) => s.label },
        { key: 'p', label: 'Approver permission', render: (s: any) => <span className="mono xs">{s.permission}</span> }]} /></Card>
      {edit && <FormDialog title="Legal settings" onClose={() => setEdit(false)} initial={{ finance_signoff_from: d.financeSignoffFrom, executive_signoff_from: d.executiveSignoffFrom,
        strict_sod_from_risk: d.strictSodFromRisk, renewal_reminder_days: (d.renewalReminderDays ?? []).join(' '), obligation_escalation_days: (d.obligationEscalationDays ?? []).join(' ') }}
        fields={[{ name: 'finance_signoff_from', label: 'Finance sign-off from (₹)', type: 'number', half: true }, { name: 'executive_signoff_from', label: 'Executive sign-off from (₹)', type: 'number', half: true },
          { name: 'strict_sod_from_risk', label: 'Strict segregation from risk', type: 'select', options: ['low', 'medium', 'high', 'critical'].map((v) => ({ value: v, label: humanize(v) })) },
          { name: 'renewal_reminder_days', label: 'Renewal reminders (days, e.g. 90 60 30)' }, { name: 'obligation_escalation_days', label: 'Escalate overdue obligations after (days)' }]}
        onSubmit={(v) => api.patch('settings', v)} onDone={() => void q.refetch()} />}</div>; }}</Load></>;
}
