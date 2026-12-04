/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 17 — Audit & Assurance: the command center, auditor and auditee work queues, the risk-based audit universe and
 * coverage, annual plans and resources, engagements with their workspace (team and independence, scope, program, requests,
 * evidence, working papers, findings, quality review, time, history), findings → management response → corrective action →
 * independent validation → closure, reports with quality review and frozen finals, the audit committee, analytics and settings.
 * Lists and forms come from the API's registers; the API decides who sees and does what (confidential engagements and
 * external auditors included). Audit conclusions are an auditor's judgement; figures here are indicators with their basis. */
import { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button } from '@click/ui';
import { assuranceApi } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle, useAction } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Alert, Card, LoadingRows, QueryError, Status, Tabs } from '../../components/ui';

const api = assuranceApi;
const K = ['os', 'assurance'];
const ROOT = '/assurance';
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Audit" root={ROOT} title={title} desc={desc} actions={actions} />;
function useR<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} onRetry={() => void q.refetch()} />;
  return <>{children()}</>;
}
const SEV_TONE: Record<string, string> = { critical: 'rejected', high: 'rejected', medium: 'pending', low: 'approved', observation: 'approved' };
const sev = (key?: string | null, label?: string | null) => (key ? <Status value={SEV_TONE[key] ?? 'pending'} label={label ?? humanize(key)} /> : '—');
const errMsg = (e: any) => e?.message ?? 'That didn’t work.';
const pct = (v: any) => (v === null || v === undefined ? '—' : `${v}%`);
const opts = (xs: string[]) => xs.map((v) => ({ value: v, label: humanize(v) }));
const Note = ({ children }: { children: React.ReactNode }) => <p className="xs muted">{children}</p>;
function Dict({ data }: { data?: Record<string, any> | null }) {
  const e = Object.entries(data ?? {});
  if (!e.length) return <p className="muted small">Nothing yet.</p>;
  return <dl className="kv">{e.map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k || 'not set')}</dt>
    <dd>{v !== null && typeof v === 'object' ? Object.entries(v).map(([a, b]) => `${humanize(a)} ${b}`).join(' · ') : String(v ?? '—')}</dd></div>)}</dl>;
}
function Counts({ rows, label }: { rows?: any[]; label: string }) {
  if (!rows?.length) return <p className="muted small">Nothing yet.</p>;
  return <dl className="kv">{rows.map((r: any, i: number) => { const [k, n] = [Object.values(r).find((v) => typeof v === 'string') as string, r.n];
    return <div key={i} style={{ display: 'contents' }}><dt>{humanize(k || label)}</dt><dd>{n}</dd></div>; })}</dl>;
}
/** The register puts a record's own detail under `extra`; the renderers here read it alongside the standard fields. */
const flat = (d: any) => ({ ...d, ...(d?.extra ?? {}) });
function Rg(props: React.ComponentProps<typeof Register>) {
  const x = props.renderExtra;
  return <Register {...props} renderExtra={x ? (d, r) => x(flat(d), r) : undefined} />;
}
function Reg({ kind, title, desc, extra, base }: { kind: string; title: string; desc: React.ReactNode; extra?: (d: any, refresh: () => void) => React.ReactNode; base?: Record<string, any> }) {
  return <>{T(title, desc)}<Rg api={api} kind={kind} title="" qk={K} base={base} renderExtra={extra} /></>;
}
function Act({ label, run, onDone, variant = 'outline' }: { label: string; run: () => Promise<unknown>; onDone?: () => void; variant?: 'outline' | 'primary' | 'ghost' }) {
  const go = useAction(run as any, [K], 'Done');
  return <>{go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}
    <Button size="sm" variant={variant} loading={go.isPending} onClick={() => go.mutate(undefined as any, { onSuccess: onDone })}>{label}</Button></>;
}

export function AssuranceLayout() { return <ModuleShell api={api} label="Audit" root={ROOT} icon="scan" />; }

// ---------------------------------------------------------------------------------------------------------------------
// Command center and work queues
// ---------------------------------------------------------------------------------------------------------------------
export function AssuranceHome() {
  const q = useR('home');
  return <>{T('Audit & assurance', 'The audit plan, engagements, findings, remediation and coverage — limited to what you are allowed to see.',
    <Link className="btn btn--outline" to={`${ROOT}/my-work`}>My audit items</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone === 'danger' ? 'error' : a.tone}><Link to={a.link}>{a.label}</Link></Alert>)}</Card>}
      {d.plan && <Kpis items={[{ label: 'Audits this year', value: d.plan.planned, to: `${ROOT}/engagements` }, { label: 'In progress', value: d.plan.inProgress },
        { label: 'Completed', value: d.plan.completed, tone: 'good' as const }, { label: 'Delayed', value: d.plan.delayed, tone: d.plan.delayed ? 'alert' : undefined },
        { label: 'Cancelled', value: d.plan.cancelled }]} />}
      {d.findings && <Kpis items={[{ label: 'Open findings', value: d.findings.open, to: `${ROOT}/findings` },
        { label: 'Critical', value: d.findings.critical, tone: d.findings.critical ? 'alert' : undefined }, { label: 'High', value: d.findings.high },
        { label: 'Past due', value: d.findings.overdue, tone: d.findings.overdue ? 'alert' : undefined }, { label: 'Repeat', value: d.findings.repeat },
        { label: 'Disagreements', value: d.findings.disagreements }]} />}
      {d.actions && <Kpis items={[{ label: 'Actions due in 30 days', value: d.actions.due30 }, { label: 'Actions overdue', value: d.actions.overdue, tone: d.actions.overdue ? 'alert' : undefined, to: `${ROOT}/actions` },
        ...(d.actions.pendingValidation !== null ? [{ label: 'Awaiting validation', value: d.actions.pendingValidation, to: `${ROOT}/follow-up` }] : []),
        { label: 'Validated', value: d.actions.closed, tone: 'good' as const }]} />}
      <div className="grid grid--2">
        {d.active && <Card title="Active audits" flush><DataTable rows={d.active} empty="No audits in progress" columns={[
          { key: 't', label: 'Audit', render: (e: any) => <><Link to={`${ROOT}/engagements/${e.id}`}><strong>{e.title}</strong></Link><div className="xs muted mono">{e.number} · {e.type}</div></> },
          { key: 'l', label: 'Lead', render: (e: any) => e.lead ?? '—' }, { key: 'e', label: 'Planned end', render: (e: any) => <span className={e.late ? 'text-danger' : ''}>{fmtDate(e.end)}</span> },
          { key: 's', label: 'Status', render: (e: any) => e.statusLabel }]} /></Card>}
        {d.highRisk && <Card title="High & critical findings" flush><DataTable rows={d.highRisk} empty="None open" columns={[
          { key: 't', label: 'Finding', render: (f: any) => <><Link to={f.link}><strong>{f.title}</strong></Link><div className="xs muted mono">{f.number}{f.repeat ? ' · repeat' : ''}</div></> },
          { key: 's', label: 'Severity', render: (f: any) => f.severity }, { key: 'o', label: 'Owner', render: (f: any) => f.owner ?? '—' },
          { key: 'd', label: 'Due', render: (f: any) => fmtDate(f.due) }]} /></Card>}
        {d.upcoming && <Card title="Upcoming audits" flush><DataTable rows={d.upcoming} empty="Nothing scheduled" columns={[
          { key: 't', label: 'Audit', render: (e: any) => <Link to={`${ROOT}/engagements/${e.id}`}>{e.number} · {e.title}</Link> }, { key: 's', label: 'Starts', render: (e: any) => fmtDate(e.start) }]} /></Card>}
        {d.coverage && <Card title="Coverage"><CoverageSummary c={d.coverage} /><Link className="small" to={`${ROOT}/coverage`}>Open coverage →</Link></Card>}
        {d.committee && <Card title="For the audit committee" flush><DataTable rows={d.committee} empty="Nothing tabled" columns={[
          { key: 't', label: 'Item', render: (c: any) => <Link to={c.link}>{c.title}</Link> }, { key: 'k', label: 'Kind', render: (c: any) => c.kind }]} /></Card>}
        <Card title="Addressed to me"><dl className="kv"><dt>Evidence requests</dt><dd>{d.my.requests}</dd><dt>Findings to answer</dt><dd>{d.my.findings}</dd>
          <dt>Corrective actions</dt><dd>{d.my.actions}</dd></dl><Link className="small" to={`${ROOT}/my-work`}>Open my audit items →</Link></Card>
      </div><Note>{d.note}</Note></div>; }}</Load></>;
}

function CoverageSummary({ c }: { c: any }) {
  return <><dl className="kv"><dt>Auditable entities</dt><dd>{c.universe}</dd><dt>Audited at least once</dt><dd>{c.audited}</dd>
    <dt>High-priority areas audited</dt><dd>{pct(c.highRiskAuditedPct)}</dd></dl><Note>{c.basis}</Note></>;
}

export function Queue() {
  const q = useR('queue');
  const sec = (title: string, rows: any[], extra: (x: any) => React.ReactNode, link?: (x: any) => string) => <Card title={title} flush><DataTable rows={rows} empty="Nothing here" columns={[
    { key: 't', label: 'Item', render: (x: any) => <><Link to={link ? link(x) : x.link}><strong>{x.title}</strong></Link><div className="xs muted mono">{x.number}</div></> },
    { key: 'e', label: '', render: extra }, { key: 's', label: 'Status', render: (x: any) => x.statusLabel }]} /></Card>;
  return <>{T('My audit work', 'Audits you are on, procedures assigned to you, work waiting for your review, requests you raised and follow-ups to validate.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {sec('My audits', d.audits, (x) => <>{x.role}{x.end ? ` · ends ${fmtDate(x.end)}` : ''}</>, (x) => `${ROOT}/engagements/${x.id}`)}
      <div className="grid grid--2">
        {sec('My procedures', d.procedures, (x) => `${x.engagement} · ${x.type}`)}
        {sec('Waiting for my review', d.toReview, (x) => `${x.engagement} · by ${x.by ?? '—'}`)}
        {sec('Evidence I requested', d.requests, (x) => <span className={x.overdue ? 'text-danger' : ''}>{x.owner} · due {fmtDate(x.due)}</span>)}
        {sec('Findings', d.findings, (x) => `${x.engagement} · ${x.severity}`)}
        {sec('Follow-ups to validate', d.followUps, (x) => `${x.severity} · ${x.owner ?? '—'}`)}
      </div></div>; }}</Load></>;
}

export function MyItems() {
  const q = useR('my-work');
  const [dlg, setDlg] = useState<null | { kind: string; x: any }>(null);
  const done = () => { setDlg(null); void q.refetch(); };
  return <>{T('My audit items', 'Evidence the auditors asked you for, findings you are asked to respond to and the corrective actions you own. You never see auditors’ working papers.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="Evidence requested from me" flush><DataTable rows={d.requests} empty="Nothing requested" columns={[
        { key: 't', label: 'Request', render: (r: any) => <><strong>{r.title}</strong><div className="xs muted">{r.number} · {r.engagement}</div><div className="small">{r.evidenceRequired}</div>
          {r.reviewNote && <Alert tone="warning">Auditor: {r.reviewNote}</Alert>}</> },
        { key: 'd', label: 'Due', render: (r: any) => <span className={r.overdue ? 'text-danger' : ''}>{fmtDate(r.due)}</span> }, { key: 's', label: 'Status', render: (r: any) => r.statusLabel },
        { key: 'a', label: '', render: (r: any) => <div className="row">
          {r.status === 'requested' && <Act label="Acknowledge" run={() => api.post(`requests/${r.id}/acknowledge`, {})} onDone={() => void q.refetch()} />}
          {['requested', 'acknowledged', 'in_progress', 'resubmission'].includes(r.status) && <Button size="sm" onClick={() => setDlg({ kind: 'respond', x: r })}>Provide evidence</Button>}</div> }]} /></Card>
      <Card title="Findings to respond to" flush><DataTable rows={d.findings} empty="No findings addressed to you" columns={[
        { key: 't', label: 'Finding', render: (f: any) => <><strong>{f.title}</strong><div className="xs muted">{f.number} · {f.engagement}</div>
          <div className="small"><strong>Condition:</strong> {f.condition}</div><div className="small"><strong>Recommendation:</strong> {f.recommendation}</div></> },
        { key: 's', label: 'Severity', render: (f: any) => sev(f.severityKey, f.severity) }, { key: 'd', label: 'Due', render: (f: any) => fmtDate(f.due) },
        { key: 'st', label: 'Status', render: (f: any) => <>{f.statusLabel}{f.position && <div className="xs muted">You: {humanize(f.position)}</div>}</> },
        { key: 'a', label: '', render: (f: any) => <div className="row">{f.canRespond && <Button size="sm" onClick={() => setDlg({ kind: 'finding', x: f })}>Respond</Button>}
          {!f.pendingExtension && f.status !== 'open' && <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'extension', x: f })}>Ask for more time</Button>}</div> }]} /></Card>
      <Card title="My corrective actions" flush><DataTable rows={d.actions} empty="No actions" columns={[
        { key: 't', label: 'Action', render: (a: any) => <><strong>{a.title}</strong><div className="xs muted">{a.number} · {a.finding}</div></> },
        { key: 'd', label: 'Due', render: (a: any) => <span className={a.overdue ? 'text-danger' : ''}>{fmtDate(a.due)}</span> },
        { key: 'p', label: 'Progress', num: true, render: (a: any) => `${a.progress}%` }, { key: 's', label: 'Status', render: (a: any) => <>{a.statusLabel}<div className="xs muted">{a.evidence} evidence</div></> },
        { key: 'a', label: '', render: (a: any) => ['planned', 'in_progress', 'overdue', 'not_effective'].includes(a.status) && <div className="row row--wrap">
          <Button size="sm" variant="outline" onClick={() => setDlg({ kind: 'progress', x: a })}>Update</Button>
          <Button size="sm" variant="outline" onClick={() => setDlg({ kind: 'evidence', x: a })}>Add evidence</Button>
          {['in_progress', 'overdue'].includes(a.status) && <Button size="sm" onClick={() => setDlg({ kind: 'complete', x: a })}>Mark implemented</Button>}</div> }]} /></Card>
      <Note>Marking an action implemented sends it to audit for independent validation — it doesn’t close the finding.</Note></div>; }}</Load>
    {dlg?.kind === 'respond' && <FormDialog title={`Provide evidence · ${dlg.x.number}`} onClose={() => setDlg(null)} submitLabel="Submit"
      intro="Point to the document or system record. Upload the file in Documents against this request if needed."
      fields={[{ name: 'reference', label: 'Reference (document, ticket, report)', required: true }, { name: 'note', label: 'Note', type: 'textarea' }]}
      onSubmit={(v) => api.post(`requests/${dlg.x.id}/respond`, v)} onDone={done} />}
    {dlg?.kind === 'finding' && <FormDialog title={`Respond · ${dlg.x.number}`} wide onClose={() => setDlg(null)} submitLabel="Send response"
      intro="Agree, partially agree or disagree. If you agree, give an action plan and a target date. Disagreements go to the audit committee with both positions."
      fields={[{ name: 'position', label: 'Your position', type: 'select', required: true, options: opts(['agree', 'partially_agree', 'disagree', 'accept_risk']) },
        { name: 'explanation', label: 'Explanation', type: 'textarea', required: true }, { name: 'action_plan', label: 'Action plan', type: 'textarea' },
        { name: 'target_date', label: 'Target date', type: 'date' }]}
      onSubmit={(v) => api.post(`findings/${dlg.x.id}/respond`, v)} onDone={done} />}
    {dlg?.kind === 'extension' && <FormDialog title={`Ask for more time · ${dlg.x.number}`} onClose={() => setDlg(null)} submitLabel="Send for approval"
      intro="Audit approves extensions. The original date is kept on record."
      fields={[{ name: 'new_due_on', label: 'New date', type: 'date', required: true }, { name: 'reason', label: 'Reason', type: 'textarea', required: true },
        { name: 'risk', label: 'Risk while it stays open', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`findings/${dlg.x.id}/extension`, v)} onDone={done} />}
    {dlg?.kind === 'progress' && <FormDialog title={`Update · ${dlg.x.number}`} onClose={() => setDlg(null)} initial={{ progress: dlg.x.progress }}
      fields={[{ name: 'progress', label: 'Progress (%)', type: 'number' }, { name: 'note', label: 'What’s been done', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`actions/${dlg.x.id}/progress`, { ...v, progress: Number(v.progress) })} onDone={done} />}
    {dlg?.kind === 'evidence' && <FormDialog title={`Evidence · ${dlg.x.number}`} onClose={() => setDlg(null)}
      fields={[{ name: 'reference', label: 'Reference (change ticket, document, report)', required: true }, { name: 'note', label: 'Note', type: 'textarea' }]}
      onSubmit={(v) => api.post(`actions/${dlg.x.id}/evidence`, v)} onDone={done} />}
    {dlg?.kind === 'complete' && <FormDialog title={`Mark implemented · ${dlg.x.number}`} onClose={() => setDlg(null)} submitLabel="Send for validation"
      intro="Attach evidence first. Audit tests whether the fix works before the finding closes."
      fields={[{ name: 'note', label: 'How it was implemented', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`actions/${dlg.x.id}/complete`, v)} onDone={done} />}</>;
}

export function Calendar() {
  const q = useR('calendar');
  return <>{T('Audit calendar', 'Audit starts and planned ends, evidence due dates, corrective-action deadlines and Risk & Compliance control tests — from 30 days ago to six months ahead.')}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.events.map((x: any, i: number) => ({ ...x, id: i }))} empty="Nothing scheduled" columns={[
      { key: 'd', label: 'Date', render: (x: any) => fmtDate(x.date) }, { key: 'k', label: 'What', render: (x: any) => humanize(x.kind) },
      { key: 't', label: 'Item', render: (x: any) => <Link to={x.link}>{x.label}</Link> }]} /></Card>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Universe, coverage, plans, resources
// ---------------------------------------------------------------------------------------------------------------------
export function Universe() {
  return <Reg kind="universe" title="Audit universe" desc="Everything that could be audited, referencing the authoritative records. Priority is risk-based and every score shows its basis."
    extra={(d) => <><Card title="Why this priority" flush><DataTable rows={(d.priorityBasis ?? []).map((b: any, i: number) => ({ ...b, id: i }))} empty="Not scored yet" columns={[
      { key: 'f', label: 'Factor', render: (b: any) => humanize(b.factor) }, { key: 'v', label: 'Rating', num: true, render: (b: any) => b.value },
      { key: 'w', label: 'Weight', num: true, render: (b: any) => b.weight }, { key: 's', label: 'Source', render: (b: any) => b.source }]} /></Card>
      <Card title="Audit history" flush><DataTable rows={d.history ?? []} empty="Never audited" columns={[
        { key: 't', label: 'Audit', render: (e: any) => <Link to={`${ROOT}/engagements/${e.id}`}>{e.number} · {e.title}</Link> }, { key: 's', label: 'Status', render: (e: any) => e.status },
        { key: 'c', label: 'Conclusion', render: (e: any) => humanize(e.conclusion ?? '') || '—' }, { key: 'e', label: 'Ended', render: (e: any) => fmtDate(e.end) }]} /></Card>
      {d.findings && <Note>{d.findings.open} open finding(s), {d.findings.repeat} repeat, {d.findings.total} in total.</Note>}</>} />;
}

export function Coverage() {
  const q = useR('coverage');
  return <>{T('Audit coverage', 'Universe vs audited vs never audited vs overdue. “Audited” means an audit was completed — not that the area is effective.')}
    <Load q={q}>{() => { const d = q.data; const s = d.summary; return <div className="stack">
      <Kpis items={[{ label: 'Auditable entities', value: s.universe }, { label: 'Audited', value: s.audited }, { label: 'High-priority audited', value: pct(s.highRiskAuditedPct) }]} />
      <Card title="By priority" flush><DataTable rows={Object.entries(s.byPriority ?? {}).map(([k, v]: any) => ({ id: k, k, ...v }))} columns={[
        { key: 'p', label: 'Priority', render: (r: any) => sev(r.k === 'unrated' ? null : r.k) || 'Unrated' }, { key: 'u', label: 'Entities', num: true, render: (r: any) => r.universe },
        { key: 'a', label: 'Audited', num: true, render: (r: any) => r.audited }, { key: 'n', label: 'Never audited', num: true, render: (r: any) => r.never },
        { key: 'o', label: 'Overdue', num: true, render: (r: any) => r.overdue }, { key: 'pl', label: 'In plan', num: true, render: (r: any) => r.planned }]} /></Card>
      <Card title="Entities" flush><DataTable rows={d.rows} empty="No auditable entities" columns={[
        { key: 't', label: 'Entity', render: (r: any) => <><Link to={`${ROOT}/universe?open=${r.id}`}><strong>{r.title}</strong></Link><div className="xs muted">{r.number} · {r.kind}</div></> },
        { key: 'p', label: 'Priority', render: (r: any) => <>{sev(r.priority)}<div className="xs muted">score {r.score}</div></> },
        { key: 'l', label: 'Last audit', render: (r: any) => (r.last ? fmtDate(r.last) : 'Never') },
        { key: 'n', label: 'Next due', render: (r: any) => <span className={r.overdue ? 'text-danger' : ''}>{fmtDate(r.next)}</span> },
        { key: 'i', label: 'In plan', render: (r: any) => (r.inPlan ? 'Yes' : '—') }, { key: 'f', label: 'Open findings', num: true, render: (r: any) => r.openFindings },
        { key: 'c', label: 'Last conclusion', render: (r: any) => humanize(r.lastConclusion ?? '') || '—' }]} /></Card>
      <Note>{s.note}</Note></div>; }}</Load></>;
}

export function Plans() {
  return <Reg kind="plans" title="Annual audit plans" desc="Draft → risk assessment → planning → review → approval by the head of audit and the audit committee. Every change after approval needs a reason and an approver."
    extra={(d, refresh) => <PlanExtra d={d} refresh={refresh} />} />;
}
function PlanExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const [chg, setChg] = useState(false);
  return <div className="stack">
    <div className="row row--wrap">{['planning', 'review'].includes(d.status) && <Act variant="primary" label="Submit for approval" run={() => api.post(`plans/${d.id}/submit`, {})} onDone={refresh} />}
      {!['closed', 'pending_approval'].includes(d.status) && <Button size="sm" variant="outline" onClick={() => setChg(true)}>Change the plan</Button>}</div>
    {d.hours && <p className="small">Planned {d.hours.planned} h of {d.hours.capacity || '—'} h available{d.hours.over ? <span className="text-danger"> — over capacity</span> : ''}.</p>}
    <Card title="Engagements" flush><DataTable rows={d.engagements ?? []} empty="No engagements yet" columns={[
      { key: 't', label: 'Audit', render: (e: any) => <Link to={`${ROOT}/engagements/${e.id}`}>{e.number} · {e.title}</Link> }, { key: 'ty', label: 'Type', render: (e: any) => e.type },
      { key: 'p', label: 'Priority', render: (e: any) => sev(e.priority) }, { key: 'w', label: 'When', render: (e: any) => `${fmtDate(e.start)} – ${fmtDate(e.end)}` },
      { key: 'h', label: 'Hours', num: true, render: (e: any) => e.hours }, { key: 's', label: 'Status', render: (e: any) => e.status }]} /></Card>
    {d.changes?.length > 0 && <Card title="Plan changes" flush><DataTable rows={d.changes.map((c: any, i: number) => ({ ...c, id: i }))} columns={[
      { key: 'k', label: 'Change', render: (c: any) => <>{c.kind}{c.engagement ? ` · ${c.engagement}` : ''}</> }, { key: 'r', label: 'Reason', render: (c: any) => c.reason },
      { key: 'b', label: 'By', render: (c: any) => <>{c.by}<div className="xs muted">{fmtDateTime(c.at)}</div></> }, { key: 's', label: 'Status', render: (c: any) => c.status }]} /></Card>}
    {chg && <FormDialog title="Change the plan" onClose={() => setChg(false)} submitLabel="Submit change" wide
      intro="Before approval, changes apply at once. After approval, each change goes to the head of audit."
      fields={[{ name: 'kind', label: 'Change', type: 'select', required: true, options: opts(['add', 'remove', 'reschedule', 'rescope', 'defer']) },
        { name: 'reason', label: 'Reason', type: 'textarea', required: true }, { name: 'engagement_id', label: 'Existing engagement (for remove / reschedule / defer)', type: 'select',
          options: (d.engagements ?? []).map((e: any) => ({ value: e.id, label: `${e.number} · ${e.title}` })) },
        { name: 'title', label: 'New audit title (for add)' }, { name: 'audit_type', label: 'Audit type (for add)', type: 'select',
          options: opts(['financial', 'operational', 'compliance', 'it', 'security', 'supplier', 'partner', 'branch', 'project', 'process', 'fraud', 'follow_up']) },
        { name: 'planned_start', label: 'Planned start', type: 'date', half: true }, { name: 'planned_end', label: 'Planned end', type: 'date', half: true }]}
      onSubmit={(v) => api.post(`plans/${d.id}/change`, v)} onDone={refresh} />}
  </div>;
}

export function Resources() {
  return <Reg kind="auditors" title="Resource planning" desc="Auditors’ skills, capacity, current load and independence. Staffing suggestions weigh skills, workload and conflicts; the audit manager decides."
    extra={(d) => <><dl className="kv"><dt>Capacity</dt><dd>{d.capacity?.hoursYear ?? '—'} h / year</dd><dt>Planned on open audits</dt><dd>{d.capacity?.plannedOpen} h</dd>
      <dt>Logged this year</dt><dd>{d.capacity?.loggedThisYear} h</dd><dt>Independence conflicts</dt><dd>{d.independenceConflicts}</dd></dl>
      <Card title="Active audits" flush><DataTable rows={(d.active ?? []).map((e: any) => ({ ...e, id: e.number }))} empty="None" columns={[
        { key: 'n', label: 'Audit', render: (e: any) => `${e.number} · ${e.title}` }, { key: 's', label: 'Status', render: (e: any) => e.status }]} /></Card></>} />;
}
export const Auditors = () => <Reg kind="auditors" title="Auditors & independence" desc="Internal and external auditors, certifications and the areas they managed — used for the independence cooling-off rule." />;

// ---------------------------------------------------------------------------------------------------------------------
// Engagements and the workspace
// ---------------------------------------------------------------------------------------------------------------------
export function Engagements() {
  return <Reg kind="engagements" title="Audit engagements" desc="Proposed → approved → planning → fieldwork → review → draft report → management response → final report → follow-up → closed."
    extra={(d) => <Link className="btn btn--outline btn--sm" to={`${ROOT}/engagements/${d.id}`}>Open the audit workspace →</Link>} />;
}

type WTab = 'overview' | 'team' | 'program' | 'requests' | 'evidence' | 'papers' | 'findings' | 'reports' | 'quality' | 'time' | 'history';
export function EngagementWorkspace() {
  const { id = '' } = useParams();
  const [p, setP] = useSearchParams();
  const q = useR(`r/engagements/${id}`);
  const tab = (p.get('tab') as WTab) || 'overview';
  return <Load q={q}>{() => { const d = flat(q.data); const ext = d.me?.external; const items: { value: WTab; label: string }[] = [
    { value: 'overview', label: 'Overview' }, { value: 'team', label: 'Team & independence' },
    ...(!ext ? [{ value: 'program' as WTab, label: 'Program' }, { value: 'requests' as WTab, label: 'Evidence requests' }] : []), { value: 'evidence', label: 'Evidence' },
    ...(!ext ? [{ value: 'papers' as WTab, label: 'Working papers' }] : []), { value: 'findings', label: 'Findings' }, { value: 'reports', label: 'Reports' },
    ...(!ext ? [{ value: 'quality' as WTab, label: 'Quality' }, { value: 'time' as WTab, label: 'Time' }, { value: 'history' as WTab, label: 'History' }] : [])];
    const refresh = () => void q.refetch();
    return <>{T(`${d.number} · ${d.title}`, <>{d.statusLabel} · <Link to={`${ROOT}/engagements?open=${d.id}`}>details & status</Link></>)}
      <Tabs value={tab} onChange={(v) => setP({ tab: v })} items={items} />
      {tab === 'overview' && <WsOverview d={d} />}
      {tab === 'team' && <WsTeam d={d} refresh={refresh} />}
      {tab === 'program' && <><WsTemplate d={d} refresh={refresh} /><Rg api={api} kind="procedures" qk={K} base={{ engagement_id: id }} /></>}
      {tab === 'requests' && <Rg api={api} kind="requests" qk={K} base={{ engagement_id: id }} />}
      {tab === 'evidence' && <Rg api={api} kind="evidence" qk={K} base={{ engagement_id: id }} renderExtra={(x, r) => <EvidenceExtra d={x} refresh={r} />} />}
      {tab === 'papers' && <Rg api={api} kind="papers" qk={K} base={{ engagement_id: id }} renderExtra={(x, r) => <PaperExtra d={x} refresh={r} />} />}
      {tab === 'findings' && <Rg api={api} kind="findings" qk={K} base={{ engagement_id: id }} renderExtra={(x, r) => <FindingExtra d={x} refresh={r} />} />}
      {tab === 'reports' && <Rg api={api} kind="reports" qk={K} base={{ engagement_id: id }} renderExtra={(x, r) => <ReportExtra d={x} refresh={r} />} />}
      {tab === 'quality' && <WsQuality d={d} refresh={refresh} />}
      {tab === 'time' && <WsTime id={id} />}
      {tab === 'history' && <WsHistory id={id} />}</>; }}</Load>;
}

function WsOverview({ d }: { d: any }) {
  const pr = d.progress ?? {};
  const v = Object.fromEntries((d.display ?? []).map((x: any) => [x.label, x.value]));
  return <div className="stack">
    {d.me && !d.me.external && d.me.onTeam && ['pending', 'conflict'].includes(d.me.independence) &&
      <Alert tone="warning">Your independence declaration is {humanize(d.me.independence ?? 'pending')} — declare it on the Team tab before working on this audit.</Alert>}
    <Kpis items={[{ label: 'Procedures', value: pr.procedures }, { label: 'Performed', value: pr.performed }, { label: 'Reviewed', value: pr.reviewed, tone: 'good' as const },
      { label: 'Requests open', value: pr.requestsOpen }, { label: 'Requests overdue', value: pr.requestsOverdue, tone: pr.requestsOverdue ? 'alert' : undefined },
      { label: 'Findings', value: pr.findings }, { label: 'Hours logged', value: pr.hoursLogged }]} />
    <div className="grid grid--2">
      <Card title="Objective & scope"><dl className="kv">{['Objective', 'In scope', 'Out of scope', 'Period from', 'Period to', 'Classification'].filter((k) => k in v).map((k) =>
        <div key={k} style={{ display: 'contents' }}><dt>{k}</dt><dd>{String(v[k] ?? '—')}</dd></div>)}</dl></Card>
      <Card title="Linked records"><dl className="kv"><dt>Risks</dt><dd>{d.links?.risks?.join(', ') || '—'}</dd><dt>Controls</dt><dd>{d.links?.controls?.join(', ') || '—'}</dd>
        <dt>Requirements</dt><dd>{d.links?.requirements?.join(', ') || '—'}</dd><dt>Incidents</dt><dd>{d.links?.incidents?.join(', ') || '—'}</dd>
        <dt>Contract</dt><dd>{d.links?.contract ?? '—'}</dd><dt>Project</dt><dd>{d.links?.project ?? '—'}</dd></dl></Card>
      {d.methodology && <Card title="Methodology"><p className="small">{d.methodology.code} v{d.methodology.version}</p><p className="xs muted">{(d.methodology.phases ?? []).join(' → ')}</p></Card>}
      {d.scopeChanges?.length > 0 && <Card title="Scope changes" flush><DataTable rows={d.scopeChanges.map((c: any, i: number) => ({ ...c, id: i }))} columns={[
        { key: 'f', label: 'Field', render: (c: any) => humanize(c.field) }, { key: 'a', label: 'Now', render: (c: any) => <span className="xs">{c.after}</span> },
        { key: 'r', label: 'Reason', render: (c: any) => c.reason || '—' }, { key: 's', label: 'Status', render: (c: any) => <>{c.status}<div className="xs muted">{c.by} · {fmtDate(c.at)}</div></> }]} /></Card>}
      {d.limitations?.length > 0 && <Card title="Scope limitations" flush><DataTable rows={d.limitations} columns={[
        { key: 'e', label: 'Evidence not available', render: (s: any) => s.evidence }, { key: 'r', label: 'Reason', render: (s: any) => s.reason },
        { key: 'i', label: 'Effect on conclusion', render: (s: any) => <>{s.effect}{s.significant && <div className="xs text-danger">Significant</div>}</> }]} /></Card>}
    </div></div>;
}

function WsTeam({ d, refresh }: { d: any; refresh: () => void }) {
  const [dlg, setDlg] = useState<null | 'add' | 'declare' | 'scope' | { waive: string }>(null);
  const staff = useR(`engagements/${d.id}/staffing`, {}, dlg === 'add');
  const tone = (s: string) => (s === 'clear' ? 'approved' : s === 'conflict' ? 'rejected' : 'pending');
  return <div className="stack">
    <div className="row row--wrap"><Button size="sm" variant="outline" onClick={() => setDlg('add')}>Add team member</Button>
      {d.me?.onTeam && ['pending', 'conflict'].includes(d.me.independence) && <Button size="sm" onClick={() => setDlg('declare')}>Declare my independence</Button>}
      {!d.me?.external && <Button size="sm" variant="ghost" onClick={() => setDlg('scope')}>Request a scope change</Button>}</div>
    <Card title="Team" flush><DataTable rows={d.team ?? []} empty="No team yet" columns={[
      { key: 'n', label: 'Person', render: (m: any) => <><strong>{m.name}</strong><div className="xs muted">{m.role}{m.hours ? ` · ${m.hours} h` : ''}</div></> },
      { key: 'i', label: 'Independence', render: (m: any) => <><Status value={tone(m.independence)} label={m.independenceLabel} />
        {m.systemConflicts?.length > 0 && <div className="xs text-danger">{m.systemConflicts.join('; ')}</div>}{m.waiver && <div className="xs muted">Waived: {m.waiver}</div>}</> },
      { key: 'd', label: 'Declared', render: (m: any) => fmtDate(m.declaredOn) },
      { key: 'a', label: '', render: (m: any) => <div className="row">{m.independence === 'conflict' && <Button size="sm" variant="ghost" onClick={() => setDlg({ waive: m.id })}>Waive…</Button>}
        {m.roleKey !== 'lead' && <Act variant="ghost" label="Remove" run={() => api.post(`engagements/${d.id}/remove-member`, { member_id: m.id, reason: 'Removed from team' })} onDone={refresh} />}</div> }]} /></Card>
    <Note>Nobody audits an area they own, sponsor, or managed within the cooling-off period, and nobody reviews their own work. Conflicts found by the system are shown above.</Note>
    {dlg === 'add' && <FormDialog title="Add team member" wide onClose={() => setDlg(null)}
      intro={staff.data ? `Suggested from skills (${staff.data.needed.join(', ')}), workload and independence: ${staff.data.candidates.slice(0, 4).map((c: any) =>
        `${c.name}${c.conflicts.length ? ' (conflict)' : ''}`).join(', ')}. ${staff.data.note}` : 'Loading suggestions…'}
      fields={[{ name: 'user_id', label: 'Auditor', type: 'select', required: true, options: (staff.data?.candidates ?? []).map((c: any) => ({ value: c.userId,
        label: `${c.name} — ${c.kind}${c.match.length ? `, ${c.match.join('/')}` : ''}${c.conflicts.length ? ' — CONFLICT' : ''} · ${c.active} active` })) },
        { name: 'role', label: 'Role', type: 'select', required: true, options: opts(['auditor', 'senior', 'specialist', 'reviewer', 'external', 'observer']) },
        { name: 'hours_planned', label: 'Planned hours', type: 'number' }]}
      onSubmit={(v) => api.post(`engagements/${d.id}/team`, v)} onDone={() => { setDlg(null); refresh(); }} />}
    {dlg === 'declare' && <FormDialog title="Independence declaration" onClose={() => setDlg(null)} submitLabel="Declare"
      intro="Declare any relationship with the area, its management or its records in the last two years. A conflict is reviewed by the head of audit."
      fields={[{ name: 'conflict', label: 'I have a potential conflict', type: 'checkbox' }, { name: 'details', label: 'Details', type: 'textarea' }]}
      onSubmit={(v) => api.post(`engagements/${d.id}/declare`, v)} onDone={() => { setDlg(null); refresh(); }} />}
    {dlg && typeof dlg === 'object' && <FormDialog title="Waive an independence conflict" onClose={() => setDlg(null)} submitLabel="Waive"
      intro="Only the head of audit can waive, with safeguards. Owners of the audited area can never be waived in."
      fields={[{ name: 'reason', label: 'Reason and safeguards', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`engagements/${d.id}/waive`, { ...v, member_id: dlg.waive })} onDone={() => { setDlg(null); refresh(); }} />}
    {dlg === 'scope' && <FormDialog title="Request a scope change" onClose={() => setDlg(null)} submitLabel="Send for approval"
      intro="Once fieldwork starts, scope, criteria and period change only with the head of audit’s approval. Every change is recorded."
      fields={[{ name: 'field', label: 'What changes', type: 'select', required: true, options: opts(['objective', 'scope_in', 'scope_out', 'period_from', 'period_to']) },
        { name: 'value', label: 'New value', type: 'textarea', required: true }, { name: 'reason', label: 'Reason', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`engagements/${d.id}/scope-change`, v)} onDone={() => { setDlg(null); refresh(); }} />}
  </div>;
}

function WsTemplate({ d, refresh }: { d: any; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  const t = useQuery<any>({ queryKey: [...K, 'templates-list'], queryFn: () => api.get('r/templates', { page_size: 100 }), enabled: open });
  return <div className="row" style={{ marginBottom: 8 }}><Button size="sm" variant="outline" onClick={() => setOpen(true)}>Add procedures from a template</Button>
    {open && <FormDialog title="Build the program from a template" onClose={() => setOpen(false)} intro="Copies procedures only — never results."
      fields={[{ name: 'template_id', label: 'Template', type: 'select', required: true, options: (t.data?.results ?? []).map((x: any) => ({ value: x.id, label: x.title })) }]}
      onSubmit={(v) => api.post(`engagements/${d.id}/from-template`, v)} onDone={() => { setOpen(false); refresh(); }} />}</div>;
}

function WsQuality({ d, refresh }: { d: any; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  return <div className="stack">
    <Card title="Quality checks" actions={<Button size="sm" variant="outline" onClick={() => setOpen(true)}>Record quality review</Button>} flush>
      <DataTable rows={(d.quality?.checks ?? []).map((c: any) => ({ ...c, id: c.key }))} columns={[{ key: 'l', label: 'Check', render: (c: any) => c.label },
        { key: 'o', label: '', render: (c: any) => <Status value={c.ok ? 'approved' : 'pending'} label={c.ok ? 'Met' : 'Open'} /> }, { key: 'b', label: 'Basis', render: (c: any) => <span className="xs">{c.basis}</span> }]} /></Card>
    <Card title="Quality reviews" flush><DataTable rows={(d.quality?.reviews ?? []).map((r: any, i: number) => ({ ...r, id: i }))} empty="None yet" columns={[
      { key: 's', label: 'Stage', render: (r: any) => r.stage }, { key: 'r', label: 'Result', render: (r: any) => r.result }, { key: 'b', label: 'Reviewer', render: (r: any) => <>{r.by}<div className="xs muted">{fmtDate(r.on)}</div></> },
      { key: 'n', label: 'Notes', render: (r: any) => <span className="xs">{r.notes || '—'}</span> }]} /></Card>
    <Note>Quality review is done by someone independent of the fieldwork team.</Note>
    {open && <FormDialog title="Quality review" onClose={() => setOpen(false)} fields={[{ name: 'stage', label: 'Stage', type: 'select', required: true, options: opts(['planning', 'fieldwork', 'report']) },
      { name: 'result', label: 'Result', type: 'select', required: true, options: opts(['pass', 'pass_with_comments', 'fail']) }, { name: 'notes', label: 'Notes', type: 'textarea' }]}
      onSubmit={(v) => api.post(`engagements/${d.id}/quality-review`, v)} onDone={() => { setOpen(false); refresh(); }} />}
  </div>;
}

function WsTime({ id }: { id: string }) {
  const q = useR(`engagements/${id}/time`);
  const [open, setOpen] = useState(false);
  return <Load q={q}>{() => <div className="stack">
    <div className="row row--between"><p className="small">Logged {q.data.total} h of {q.data.budget || '—'} h budgeted.</p><Button size="sm" onClick={() => setOpen(true)}>Log time</Button></div>
    <Card flush><DataTable rows={q.data.rows.map((r: any, i: number) => ({ ...r, id: i }))} empty="No time logged" columns={[{ key: 'o', label: 'Date', render: (r: any) => fmtDate(r.on) },
      { key: 'w', label: 'Who', render: (r: any) => r.who }, { key: 'a', label: 'Activity', render: (r: any) => r.activity }, { key: 'h', label: 'Hours', num: true, render: (r: any) => r.hours },
      { key: 'n', label: 'Note', render: (r: any) => <span className="xs">{r.note}</span> }]} /></Card>
    {open && <FormDialog title="Log time" onClose={() => setOpen(false)} initial={{ on: new Date().toISOString().slice(0, 10), activity: 'fieldwork' }}
      fields={[{ name: 'on', label: 'Date', type: 'date', half: true }, { name: 'hours', label: 'Hours', type: 'number', half: true, required: true },
        { name: 'activity', label: 'Activity', type: 'select', options: opts(['planning', 'fieldwork', 'review', 'reporting', 'follow_up', 'admin']) }, { name: 'note', label: 'Note' }]}
      onSubmit={(v) => api.post(`engagements/${id}/time`, v)} onDone={() => { setOpen(false); void q.refetch(); }} />}</div>}</Load>;
}

function WsHistory({ id }: { id: string }) {
  const q = useR(`engagements/${id}/history`);
  return <Load q={q}>{() => <Card flush><DataTable rows={q.data.rows.map((r: any, i: number) => ({ ...r, id: i }))} empty="No history" columns={[
    { key: 'a', label: 'When', render: (r: any) => <span className="xs">{fmtDateTime(r.at)}</span> }, { key: 'r', label: 'Record', render: (r: any) => humanize(r.record) },
    { key: 'k', label: 'What', render: (r: any) => (r.kind === 'status' ? `${humanize(r.from || 'new')} → ${humanize(r.to)}` : humanize(r.kind)) },
    { key: 'b', label: 'By', render: (r: any) => r.by }, { key: 'x', label: 'Reason', render: (r: any) => <span className="xs">{r.reason || '—'}</span> }]} /></Card>}</Load>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Fieldwork registers
// ---------------------------------------------------------------------------------------------------------------------
export const Procedures = () => <Reg kind="procedures" title="Programs & procedures" desc="Planned → in progress → performed → reviewed by someone else. A failed or excepted result needs an explanation and evidence; reviewed work is locked." />;
export const Requests = () => <Reg kind="requests" title="Evidence requests" desc="Requested → acknowledged → submitted → accepted, or returned for resubmission. Overdue requests escalate to the owner’s manager." />;
function EvidenceExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  return <>{d.status === 'accepted' && <Button size="sm" variant="outline" onClick={() => setOpen(true)}>Replace with a new version</Button>}
    {d.sha256 && <Note>Content hash <span className="mono">{d.sha256}</span></Note>}
    {open && <FormDialog title="Replace evidence" onClose={() => setOpen(false)} intro="Accepted evidence is never edited. A new version is created and the old one is kept, marked superseded."
      fields={[{ name: 'reference', label: 'New reference', required: true }, { name: 'reason', label: 'Why', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`x/evidence/${d.id}/replace`, v)} onDone={() => { setOpen(false); refresh(); }} />}</>;
}
export const Evidence = () => <Reg kind="evidence" title="Evidence index" desc="Every item has a source, a provider, a date and a hash. Accepted evidence is locked; replacements are new versions." extra={(d, r) => <EvidenceExtra d={d} refresh={r} />} />;
function PaperExtra({ d, refresh }: { d: any; refresh: () => void }) {
  return d.status === 'reviewed' ? <Act label="Start a new version" run={() => api.post(`x/papers/${d.id}/version`, {})} onDone={refresh} /> : null;
}
export const Papers = () => <Reg kind="papers" title="Working papers" desc="Prepared by an auditor, reviewed by someone else. Reviewed papers are locked; changes are new versions. Never visible to management or external auditors." extra={(d, r) => <PaperExtra d={d} refresh={r} />} />;
export function Samples() {
  return <Reg kind="samples" title="Sampling" desc="Population, method, size and seed are recorded so any selection can be re-performed."
    extra={(d, refresh) => d.status !== 'tested' ? <SampleSelect id={d.id} onDone={refresh} /> : null} />;
}
function SampleSelect({ id, onDone }: { id: string; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  return <><Button size="sm" variant="outline" onClick={() => setOpen(true)}>Select items</Button>
    {open && <FormDialog title="Select the sample" onClose={() => setOpen(false)} intro="Random and systematic selections use a recorded seed so they can be re-performed. For judgmental selection list the items."
      fields={[{ name: 'population', label: 'Population item references (one per line)', type: 'textarea' }, { name: 'items', label: 'Judgmental picks (one per line)', type: 'textarea' }]}
      onSubmit={(v) => api.post(`x/samples/${id}/select`, { population: String(v.population ?? '').split('\n').map((s) => s.trim()).filter(Boolean),
        items: String(v.items ?? '').split('\n').map((s) => s.trim()).filter(Boolean) })} onDone={() => { setOpen(false); onDone(); }} />}</>;
}
export const Interviews = () => <Reg kind="interviews" title="Interviews" desc="Who, when, what was asked and what was said — confirmed by the interviewee where possible." />;
export const Limitations = () => <Reg kind="limitations" title="Scope limitations" desc="Evidence that couldn’t be obtained, why, the alternative procedure and the effect on the conclusion. Significant limitations appear in the report." />;

export function DataTests() {
  const list = useR('data-tests');
  const [test, setTest] = useState<string | null>(null);
  const run = useR('data-tests', { test }, !!test);
  return <>{T('Audit data analytics', 'Tests over records you can already see. Results are leads for an auditor to examine — never findings, and never a conclusion about a person.')}
    <Load q={list}>{() => <div className="stack"><div className="row row--wrap">{list.data.tests.map((t: any) => <Button key={t.key} size="sm" variant={test === t.key ? 'primary' : 'outline'}
      onClick={() => setTest(t.key)}>{t.label}</Button>)}</div>
      {test && <Load q={run}>{() => <Card title={run.data.label} flush><DataTable rows={run.data.rows.map((r: any, i: number) => ({ ...r, id: i }))} empty="No exceptions found" columns={[
        { key: 'r', label: 'Reference', render: (r: any) => <span className="mono xs">{r.ref}</span> }, { key: 't', label: 'Title', render: (r: any) => r.title },
        { key: 'd', label: 'Detail', render: (r: any) => r.detail }]} /><div style={{ padding: 12 }}><Note>{run.data.note}</Note></div></Card>}</Load>}</div>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Findings, actions, follow-up
// ---------------------------------------------------------------------------------------------------------------------
function FindingExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const [dlg, setDlg] = useState<null | 'validate' | 'position' | 'repeat'>(null);
  const s = d.structure ?? {};
  return <div className="stack">
    <Card title="Finding"><dl className="kv"><dt>Criteria</dt><dd>{s.criteria || '—'}</dd><dt>Condition</dt><dd>{s.condition || '—'}</dd><dt>Cause</dt><dd>{s.cause || '—'}</dd>
      <dt>Effect</dt><dd>{s.effect || '—'}</dd><dt>Risk</dt><dd>{s.risk || '—'}</dd><dt>Recommendation</dt><dd>{s.recommendation || '—'}</dd>
      <dt>Due</dt><dd>{d.dueBasis ?? '—'}{d.originalDue ? ` · originally ${fmtDate(d.originalDue)}` : ''}</dd></dl></Card>
    {d.repeatOf && <Alert tone="warning">Repeat of {d.repeatOf.number} — {d.repeatOf.title}. Repeat findings are escalated to the audit committee.</Alert>}
    {d.repeatCandidates?.length > 0 && <Alert tone="warning">Possible repeat of {d.repeatCandidates.map((c: any) => c.number).join(', ')}.{' '}
      <Button size="sm" variant="ghost" onClick={() => setDlg('repeat')}>Assess</Button></Alert>}
    {d.disagreement && <Alert tone="info">Disagreement — management: {d.disagreement.management ?? '—'}; audit: {d.disagreement.auditor ?? 'not yet stated'}{d.disagreement.escalated ? ' (escalated)' : ''}.</Alert>}
    <div className="row row--wrap">
      {d.me?.canValidate && d.status === 'awaiting_validation' && <Button size="sm" onClick={() => setDlg('validate')}>Validate remediation</Button>}
      {d.responses?.some((r: any) => r.positionKey === 'disagree' || r.positionKey === 'partially_agree') && <Button size="sm" variant="outline" onClick={() => setDlg('position')}>Record audit position</Button>}</div>
    {d.responses?.length > 0 && <Card title="Management responses" flush><DataTable rows={d.responses} columns={[
      { key: 'p', label: 'Position', render: (r: any) => <>{r.position}<div className="xs muted">{r.by} · {fmtDate(r.at)}</div></> },
      { key: 'e', label: 'Explanation & plan', render: (r: any) => <><div className="small">{r.explanation}</div>{r.actionPlan && <div className="xs muted">Plan: {r.actionPlan} · by {fmtDate(r.target)}</div>}
        {r.auditor && <div className="xs">Audit: {r.auditor}</div>}</> }, { key: 's', label: 'Status', render: (r: any) => r.status }]} /></Card>}
    {d.actions?.length > 0 && <Card title="Corrective actions" flush><DataTable rows={d.actions} columns={[
      { key: 't', label: 'Action', render: (a: any) => <Link to={`${ROOT}/actions?open=${a.id}`}>{a.number} · {a.title}</Link> }, { key: 'o', label: 'Owner', render: (a: any) => a.owner },
      { key: 'd', label: 'Due', render: (a: any) => fmtDate(a.due) }, { key: 'p', label: 'Progress', num: true, render: (a: any) => `${a.progress}%` }, { key: 's', label: 'Status', render: (a: any) => a.status }]} /></Card>}
    {d.validations?.length > 0 && <Card title="Validations" flush><DataTable rows={d.validations.map((v: any) => ({ ...v, id: v.number }))} columns={[
      { key: 'n', label: 'Validation', render: (v: any) => <>{v.number}<div className="xs muted">{v.by} · {fmtDate(v.on)}</div></> }, { key: 'r', label: 'Result', render: (v: any) => v.result },
      { key: 't', label: 'Test & conclusion', render: (v: any) => <span className="xs">{v.test} — {v.conclusion}</span> }]} /></Card>}
    {d.extensions?.length > 0 && <Card title="Due-date extensions" flush><DataTable rows={d.extensions.map((x: any) => ({ ...x, id: x.number }))} columns={[
      { key: 'n', label: 'Request', render: (x: any) => `${x.number}: ${fmtDate(x.from)} → ${fmtDate(x.to)}` }, { key: 'r', label: 'Reason', render: (x: any) => x.reason },
      { key: 's', label: 'Status', render: (x: any) => <>{x.status}{x.decidedBy && <div className="xs muted">{x.decidedBy}</div>}</> }]} /></Card>}
    {dlg === 'validate' && <FormDialog title="Validate remediation" wide onClose={() => setDlg(null)} submitLabel="Record validation"
      intro="Test whether the fix works. Not effective reopens the finding; effective lets an independent reviewer close it."
      fields={[{ name: 'test_performed', label: 'Test performed', type: 'textarea', required: true }, { name: 'result', label: 'Result', type: 'select', required: true,
        options: opts(['effective', 'partially_effective', 'not_effective']) }, { name: 'conclusion', label: 'Conclusion', type: 'textarea', required: true },
        { name: 'evidence', label: 'Evidence', type: 'multiselect', options: (d.evidence ?? []).map((x: any) => ({ value: x.id, label: `${x.number} · ${x.title}` })) }]}
      onSubmit={(v) => api.post(`findings/${d.id}/validate`, v)} onDone={() => { setDlg(null); refresh(); }} />}
    {dlg === 'position' && <FormDialog title="Audit position" onClose={() => setDlg(null)} intro="Both positions are kept. Escalated disagreements go to the audit committee."
      fields={[{ name: 'response_id', label: 'Response', type: 'select', required: true, options: (d.responses ?? []).map((r: any) => ({ value: r.id, label: `${r.position} — ${r.by}` })) },
        { name: 'auditor_position', label: 'Audit’s position', type: 'textarea', required: true }, { name: 'status', label: 'Outcome', type: 'select', required: true,
          options: opts(['accepted', 'escalated', 'revised']) }]}
      onSubmit={(v) => api.post(`findings/${d.id}/audit-position`, v)} onDone={() => { setDlg(null); refresh(); }} />}
    {dlg === 'repeat' && <FormDialog title="Repeat assessment" onClose={() => setDlg(null)} intro="Confirm the earlier finding this repeats, or record that it isn’t a repeat."
      fields={[{ name: 'repeat_of', label: 'Repeat of', type: 'select', options: [{ value: '', label: 'Not a repeat' }, ...(d.repeatCandidates ?? []).map((c: any) => ({ value: c.id, label: `${c.number} · ${c.title}` }))] },
        { name: 'reason', label: 'Reason', type: 'textarea' }]}
      onSubmit={(v) => api.post(`findings/${d.id}/repeat`, { ...v, repeat_of: v.repeat_of || null })} onDone={() => { setDlg(null); refresh(); }} />}
  </div>;
}
export const Findings = () => <Reg kind="findings" title="Audit findings" desc="Criteria, condition, cause, effect, risk and recommendation. Issued by a reviewer, answered by management, closed only after independent validation." extra={(d, r) => <FindingExtra d={d} refresh={r} />} />;
export const Actions = () => <Reg kind="actions" title="Corrective actions" desc="Owned by management. Completing an action sends it for validation — it never closes the finding by itself. Extensions keep the original date." />;
export function FollowUp() {
  return <>{T('Follow-up & validation', 'Findings whose actions are implemented and waiting for independent validation, and findings reopened after a failed validation.')}
    <Rg api={api} kind="findings" qk={K} base={{ status: 'awaiting_validation' }} renderExtra={(d, r) => <FindingExtra d={d} refresh={r} />} />
    <h3 style={{ marginTop: 24 }}>Reopened</h3><Rg api={api} kind="findings" qk={K} base={{ status: 'reopened' }} renderExtra={(d, r) => <FindingExtra d={d} refresh={r} />} /></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Reports and the committee
// ---------------------------------------------------------------------------------------------------------------------
function ReportExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const c = d.content ?? {};
  return <div className="stack">
    <div className="row row--wrap">{d.status === 'management_review' && <Act variant="primary" label="Submit for final approval" run={() => api.post(`x/reports/${d.id}/submit`, {})} onDone={refresh} />}
      {d.status === 'final' && <Act label="Issue a corrected version" run={() => api.post(`x/reports/${d.id}/version`, {})} onDone={refresh} />}</div>
    {d.frozen && <Alert tone="info">Final — frozen on {fmtDate(d.finalizedOn)} by {d.finalizedBy}. Content hash <span className="mono xs">{d.sha256}</span>.</Alert>}
    {d.quality && <Card title="Quality checks" flush><DataTable rows={d.quality.map((x: any) => ({ ...x, id: x.key }))} columns={[{ key: 'l', label: 'Check', render: (x: any) => x.label },
      { key: 'o', label: '', render: (x: any) => <Status value={x.ok ? 'approved' : 'pending'} label={x.ok ? 'Met' : 'Open'} /> }, { key: 'b', label: 'Basis', render: (x: any) => <span className="xs">{x.basis}</span> }]} /></Card>}
    {c.findings && <Card title={`Findings in the report (${c.findings.length})`} flush><DataTable rows={c.findings.map((f: any, i: number) => ({ ...f, id: i }))} columns={[
      { key: 'n', label: 'Finding', render: (f: any) => <>{f.number} · {f.title}</> }, { key: 's', label: 'Severity', render: (f: any) => humanize(f.severity ?? '') },
      { key: 'r', label: 'Management', render: (f: any) => humanize(f.managementPosition ?? f.position ?? '') || '—' }]} /></Card>}
    {c.scopeLimitations?.length > 0 && <Note>{c.scopeLimitations.length} scope limitation(s) are disclosed in the report.</Note>}
  </div>;
}
export const Reports = () => <Reg kind="reports" title="Audit reports" desc="Draft → quality review → management review → final approval by the head of audit. A final report is frozen with a content hash." extra={(d, r) => <ReportExtra d={d} refresh={r} />} />;

export function Committee() {
  const q = useR('committee-dashboard');
  const [p, setP] = useSearchParams();
  const tab = p.get('tab') || 'dashboard';
  return <>{T('Audit committee', 'Plan progress, major findings, overdue remediation, disagreements, coverage and final reports — and the items tabled for the committee.')}
    <Tabs value={tab} onChange={(v) => setP({ tab: v })} items={[{ value: 'dashboard', label: 'Dashboard' }, { value: 'items', label: 'Committee items' }]} />
    {tab === 'items' ? <Rg api={api} kind="committee" qk={K} /> : <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: `Plan ${d.plan.year}`, value: `${d.plan.completed} / ${d.plan.planned}`, hint: d.plan.status }, { label: 'Critical findings', value: d.findings.critical, tone: d.findings.critical ? 'alert' : undefined },
        { label: 'High findings', value: d.findings.high }, { label: 'Repeat findings', value: d.findings.repeat }, { label: 'Overdue actions', value: d.findings.overdueActions, tone: d.findings.overdueActions ? 'alert' : undefined },
        { label: 'Disagreements', value: d.findings.disagreements }, { label: 'Awaiting response', value: d.findings.awaitingResponse },
        ...(d.majorIncidents !== undefined ? [{ label: 'Major incidents (90 days)', value: d.majorIncidents }] : [])]} />
      <div className="grid grid--2">
        <Card title="Tabled items" flush><DataTable rows={d.items} empty="Nothing tabled" columns={[{ key: 't', label: 'Item', render: (c: any) => <><Link to={c.link}>{c.title}</Link>
          <div className="xs muted">{c.kind}{c.meeting ? ` · ${c.meeting}` : ''}</div></> }, { key: 's', label: 'Status', render: (c: any) => c.statusLabel }]} /></Card>
        <Card title="Final reports" flush><DataTable rows={d.reports} empty="None yet" columns={[{ key: 't', label: 'Report', render: (r: any) => <Link to={r.link}>{r.number} · {r.title}</Link> },
          { key: 'c', label: 'Conclusion', render: (r: any) => humanize(r.conclusion ?? '') || '—' }, { key: 'f', label: 'Final', render: (r: any) => fmtDate(r.finalized) }]} /></Card>
        {d.coverage && <Card title="Coverage"><CoverageSummary c={d.coverage} /></Card>}
      </div><Note>{d.note}</Note></div>; }}</Load>}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Analytics, administration
// ---------------------------------------------------------------------------------------------------------------------
export function Analytics() {
  const q = useR('analytics');
  const a = useR('assurance');
  return <>{T('Analytics & assurance', 'Audit performance, findings, remediation and the assurance audit gives over controls, risks and compliance — from records you can see.')}
    <Load q={q}>{() => { const d = q.data; const k = d.kpis; return <div className="stack">
      <Kpis items={[{ label: 'Plan completion', value: pct(k.planCompletionPct) }, { label: 'Avg audit cycle', value: k.avgCycleDays ?? '—', hint: 'days' },
        { label: 'Avg time to report', value: k.avgReportDays ?? '—', hint: 'days' }, { label: 'Avg management response', value: k.avgResponseDays ?? '—', hint: 'days' },
        { label: 'Avg time to validate', value: k.avgValidationDays ?? '—', hint: 'days' }, { label: 'Finding closure', value: pct(k.closureRatePct) },
        { label: 'Actions overdue', value: pct(k.overdueActionPct) }, { label: 'Repeat findings', value: pct(k.repeatRatePct) },
        { label: 'High-risk coverage', value: pct(k.highRiskCoveragePct) }, { label: 'QA pass rate', value: pct(k.qaPassRatePct) }]} />
      <div className="grid grid--2">
        <Card title="Performance"><Dict data={d.performance} /></Card>
        <Card title="Remediation"><Dict data={d.remediation} /></Card>
        <Card title="Findings by severity"><Counts rows={d.findings.bySeverity} label="severity" /></Card>
        <Card title="Findings by root cause"><Counts rows={d.findings.byRootCause} label="root cause" /></Card>
        <Card title="Findings by unit"><Counts rows={d.findings.byUnit} label="unit" /></Card>
        <Card title="Open findings by age (days)"><Dict data={d.findings.byAge} /><Note>{d.findings.new90d} new and {d.findings.closed90d} closed in 90 days · {d.findings.repeat} repeat</Note></Card>
        <Card title="Audit quality"><dl className="kv"><dt>QA pass rate</dt><dd>{pct(d.auditorQuality.qaPassRatePct)}</dd><dt>Procedures returned in review</dt><dd>{d.auditorQuality.proceduresReturned}</dd>
          <dt>Findings with evidence</dt><dd>{pct(d.auditorQuality.findingsWithEvidencePct)}</dd></dl><Note>{d.auditorQuality.basis}</Note></Card>
      </div><Note>{d.note}</Note></div>; }}</Load>
    {a.data && <div className="grid grid--2" style={{ marginTop: 16 }}>
      <Card title="Controls (audit testing)"><Dict data={a.data.controls} /></Card><Card title="Risks"><Dict data={a.data.risks} /></Card>
      {a.data.compliance && <Card title="Compliance requirements"><Dict data={a.data.compliance} /></Card>}<Card><Note>{a.data.note}</Note></Card></div>}</>;
}

export const Methodologies = () => <Reg kind="methodologies" title="Methodologies" desc="Versioned. Engagements keep the version that applied when their planning began." />;
export const Templates = () => <Reg kind="templates" title="Audit templates" desc="Starting programs by audit type. Copying a template adds procedures — never results." />;

export function Settings() {
  const q = useR('settings');
  const [edit, setEdit] = useState(false);
  return <>{T('Audit settings', 'Finding due dates, audit frequency, priority weights and bands, independence cooling-off, validation and quality-review rules, escalation and retention. Changes are audited.')}
    <Load q={q}>{() => { const d = q.data; const kv = (o: any, suffix = '') => Object.entries(o ?? {}).map(([k, v]) => `${humanize(k)} ${v}${suffix}`).join(' · ') || '—';
      return <div className="stack"><Card title="Settings" actions={d.canConfigure && <Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>}><dl className="kv">
        <dt>Finding due dates</dt><dd>{kv(d.severityDueDays, 'd')}</dd><dt>Audit frequency</dt><dd>{kv(d.frequencyMonths, ' mo')}</dd>
        <dt>Priority weights</dt><dd>{kv(d.priorityWeights)}</dd><dt>Priority bands</dt><dd>{(d.priorityBands ?? []).map((b: any) => `${b[0]}+ ${humanize(b[1])}`).join(' · ')}</dd>
        <dt>Conclusions</dt><dd>{(d.conclusions ?? []).map((c: any) => c[1]).join(' · ')}</dd><dt>Independence cooling-off</dt><dd>{d.coolingOffMonths} months</dd>
        <dt>Validation required for</dt><dd>{(d.validationRequired ?? []).map(humanize).join(', ') || '—'}</dd><dt>Quality review before management review</dt><dd>{d.qaRequired ? 'Required' : 'Not required'}</dd>
        <dt>Escalation</dt><dd>{(d.escalationDays ?? []).join(', ')} days overdue</dd><dt>Request reminders</dt><dd>{d.requestReminderDays} days before due</dd>
        <dt>Repeat look-back</dt><dd>{d.repeatLookbackYears} years</dd><dt>Retention</dt><dd>{kv(d.retentionYears, ' y')}</dd></dl></Card>
      {edit && <FormDialog title="Audit settings" onClose={() => setEdit(false)} wide initial={{ cooling_off_months: d.coolingOffMonths, qa_required: d.qaRequired,
        escalation_days: (d.escalationDays ?? []).join(' '), request_reminder_days: d.requestReminderDays, repeat_lookback_years: d.repeatLookbackYears,
        critical: d.severityDueDays?.critical, high: d.severityDueDays?.high, medium: d.severityDueDays?.medium, low: d.severityDueDays?.low }}
        fields={[{ name: 'critical', label: 'Critical findings due (days)', type: 'number', half: true }, { name: 'high', label: 'High (days)', type: 'number', half: true },
          { name: 'medium', label: 'Medium (days)', type: 'number', half: true }, { name: 'low', label: 'Low (days)', type: 'number', half: true },
          { name: 'cooling_off_months', label: 'Independence cooling-off (months)', type: 'number', half: true }, { name: 'request_reminder_days', label: 'Request reminder (days before)', type: 'number', half: true },
          { name: 'repeat_lookback_years', label: 'Repeat look-back (years)', type: 'number', half: true }, { name: 'escalation_days', label: 'Escalate overdue items after (days, e.g. 1 7 14)' },
          { name: 'qa_required', label: 'Quality review required before management review', type: 'checkbox' }]}
        onSubmit={(v) => api.patch('settings', { cooling_off_months: v.cooling_off_months, qa_required: v.qa_required, escalation_days: v.escalation_days,
          request_reminder_days: v.request_reminder_days, repeat_lookback_years: v.repeat_lookback_years,
          severity_due_days: { ...d.severityDueDays, critical: Number(v.critical), high: Number(v.high), medium: Number(v.medium), low: Number(v.low) } })}
        onDone={() => void q.refetch()} />}</div>; }}</Load></>;
}
