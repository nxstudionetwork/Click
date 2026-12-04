/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 16 — Risk, Compliance & Security: the command center, my work and my policies, the risk register with assessment,
 * heatmap and time-boxed acceptance, appetite and KRIs, frameworks → requirements → controls → tests → evidence → findings →
 * actions, exceptions and certifications, security assets, vulnerabilities, alerts and incidents, access security (read from
 * Identity & Access), third-party risk, business continuity, governance, analytics and settings.
 * Lists and forms come from the API's registers; the API decides who sees and does what. Posture figures are indicators with
 * their basis — never a certification or a guarantee of security. */
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button } from '@click/ui';
import { riskApi } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle, useAction } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Alert, Card, LoadingRows, QueryError, Status, Tabs } from '../../components/ui';

const api = riskApi;
const K = ['os', 'risk'];
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Risk & Compliance" root="/risk" title={title} desc={desc} actions={actions} />;
function useR<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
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
const LEVEL_TONE: Record<string, string> = { critical: 'rejected', high: 'rejected', moderate: 'pending', medium: 'pending', low: 'approved', very_low: 'approved' };
const lvl = (v?: string | null, label?: string | null) => (v ? <Status value={LEVEL_TONE[v] ?? 'pending'} label={label ?? humanize(v)} /> : '—');
const errMsg = (e: any) => e?.message ?? 'That didn’t work.';
function Dict({ data }: { data?: Record<string, any> | null }) {
  const e = Object.entries(data ?? {});
  if (!e.length) return <p className="muted small">Nothing yet.</p>;
  return <dl className="kv">{e.map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k || 'not set')}</dt><dd>{String(v)}</dd></div>)}</dl>;
}
function Reg({ kind, title, desc, extra }: { kind: string; title: string; desc: React.ReactNode; extra?: (d: any, refresh: () => void) => React.ReactNode }) {
  return <>{T(title, desc)}<Register api={api} kind={kind} title="" qk={K} renderExtra={extra} /></>;
}
const Note = ({ children }: { children: React.ReactNode }) => <p className="xs muted">{children}</p>;

export function RiskLayout() { return <ModuleShell api={api} label="Risk & Compliance" root="/risk" icon="shield" />; }

// ---------------------------------------------------------------------------------------------------------------------
export function RiskHome() {
  const q = useR('home');
  return <>{T('Risk, compliance & security', 'Top risks, compliance status, control effectiveness, findings and security — limited to what you are allowed to see.',
    <Link className="btn btn--outline" to="/risk/my-work">My work</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone === 'danger' ? 'error' : a.tone}><Link to={a.link}>{a.label}</Link></Alert>)}</Card>}
      {d.risk && <Kpis items={[{ label: 'Critical risks', value: d.risk.critical, tone: d.risk.critical ? 'alert' : undefined, to: '/risk/risks?residual_level=critical' },
        { label: 'High risks', value: d.risk.high, to: '/risk/risks?residual_level=high' }, { label: 'Outside appetite', value: d.risk.outsideAppetite, tone: d.risk.outsideAppetite ? 'alert' : undefined },
        { label: 'Increasing', value: d.risk.increasing }, { label: 'Accepted', value: d.risk.accepted, to: '/risk/acceptances' }, { label: 'Not assessed', value: d.risk.notAssessed }]} />}
      {d.compliance && <Kpis items={[{ label: 'Compliant', value: d.compliance.compliantPct === null ? '—' : `${d.compliance.compliantPct}%`, hint: `${d.compliance.requirements} applicable requirements` },
        { label: 'Open requirements', value: d.compliance.openRequirements, to: '/risk/requirements' },
        { label: 'Overdue obligations', value: d.compliance.overdueObligations, tone: d.compliance.overdueObligations ? 'alert' : undefined, to: '/risk/obligations' },
        ...(d.compliance.pendingAssessments !== null ? [{ label: 'Assessments in progress', value: d.compliance.pendingAssessments, to: '/risk/assessments' }] : [])]} />}
      {d.controls && <Kpis items={[{ label: 'Effective controls', value: d.controls.effective, tone: 'good' as const }, { label: 'Partially effective', value: d.controls.partiallyEffective },
        { label: 'Ineffective', value: d.controls.ineffective, tone: d.controls.ineffective ? 'alert' : undefined, to: '/risk/controls?effectiveness=ineffective' },
        { label: 'Not tested', value: d.controls.notTested }, { label: 'Testing overdue', value: d.controls.overdueTesting, to: '/risk/tests' }]} />}
      <div className="grid grid--2">
        {d.findings && <Card title="Findings"><dl className="kv"><dt>Open</dt><dd>{d.findings.open}</dd><dt>High & critical</dt><dd>{d.findings.critical}</dd>
          <dt>Overdue</dt><dd>{d.findings.overdue}</dd></dl><Link className="small" to="/risk/findings">Open findings →</Link></Card>}
        {d.security && <Card title="Security"><dl className="kv">{d.security.openIncidents !== undefined && <><dt>Open incidents</dt><dd>{d.security.openIncidents}</dd>
          <dt>High / critical incidents</dt><dd>{d.security.criticalIncidents}</dd></>}{d.security.criticalVulnerabilities !== undefined && <><dt>Critical vulnerabilities</dt>
          <dd>{d.security.criticalVulnerabilities}</dd><dt>Past remediation SLA</dt><dd>{d.security.overdueVulnerabilities}</dd></>}
          {d.security.openAlerts !== undefined && <><dt>Open alerts</dt><dd>{d.security.openAlerts}</dd></>}</dl></Card>}
        {d.exceptions && <Card title="Exceptions"><dl className="kv"><dt>Active</dt><dd>{d.exceptions.active}</dd><dt>Expiring in 30 days</dt><dd>{d.exceptions.expiring30}</dd></dl>
          <Link className="small" to="/risk/exceptions">Open exceptions →</Link></Card>}
        <Card title="My work"><dl className="kv"><dt>My risks</dt><dd>{d.my.risks}</dd><dt>My controls</dt><dd>{d.my.controls}</dd><dt>My actions</dt><dd>{d.my.actions}
          {d.my.overdueActions ? <span className="text-danger"> ({d.my.overdueActions} overdue)</span> : null}</dd><dt>Policies to acknowledge</dt><dd>{d.my.policiesToAck}</dd></dl>
          <Link className="small" to="/risk/my-work">Open my work →</Link></Card>
      </div>
      {d.topRisks && <Card title="Top risks (residual)" flush><RiskCards rows={d.topRisks} /></Card>}
      {d.decisionsRequired?.length > 0 && <Card title="Decisions required" flush><DataTable rows={d.decisionsRequired} columns={[
        { key: 't', label: 'Decision', render: (x: any) => <Link to={x.link}>{x.number} · {x.title}</Link> }]} /></Card>}
      <Note>{d.note}</Note></div>; }}</Load></>;
}

function RiskCards({ rows }: { rows: any[] }) {
  return <DataTable rows={rows} empty="No assessed risks" columns={[
    { key: 't', label: 'Risk', render: (r: any) => <><Link to={r.link}><strong>{r.title}</strong></Link><div className="xs muted mono">{r.number}</div></> },
    { key: 'r', label: 'Residual', render: (r: any) => lvl(r.residual?.toLowerCase().replace(' ', '_'), r.residual) },
    { key: 'tr', label: 'Trend', render: (r: any) => humanize(r.trend ?? 'unknown') },
    { key: 'a', label: 'Appetite', render: (r: any) => (r.outside ? <Status value="rejected" label="Outside" /> : '—') },
    { key: 'o', label: 'Owner', render: (r: any) => r.owner ?? '—' }]} />;
}

// ---------------------------------------------------------------------------------------------------------------------
export function MyWork() {
  const q = useR('my-work');
  const [report, setReport] = useState(false);
  const sec = (title: string, rows: any[], extra: (x: any) => React.ReactNode) => <Card title={title} flush><DataTable rows={rows} empty="Nothing here" columns={[
    { key: 't', label: 'Item', render: (x: any) => <><Link to={x.link}><strong>{x.title}</strong></Link><div className="xs muted mono">{x.number}</div></> },
    { key: 'e', label: '', render: extra }, { key: 's', label: 'Status', render: (x: any) => x.statusLabel }]} /></Card>;
  return <>{T('My work', 'Risks, controls, corrective actions, requirements and security work assigned to you.', <Button variant="outline" onClick={() => setReport(true)}>Report a security incident</Button>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {sec('My corrective actions', d.actions, (x) => <span className={x.overdue ? 'text-danger' : ''}>Due {fmtDate(x.due)} · {x.finding}</span>)}
      <div className="grid grid--2">
        {sec('My risks', d.risks, (x) => <>{x.residual ?? 'Not assessed'}{x.review ? ` · review ${fmtDate(x.review)}` : ''}</>)}
        {sec('My controls', d.controls, (x) => <>{x.effectiveness}{x.nextTest ? ` · test ${fmtDate(x.nextTest)}` : ''}</>)}
        {sec('My requirements', d.requirements, (x) => x.compliance)}
        {sec('Security work', d.security, (x) => humanize(x.severity ?? ''))}
        {sec('Reviews & tests', d.reviews, (x) => x.kind ?? x.control ?? '')}
      </div></div>; }}</Load>
    {report && <FormDialog title="Report a suspected security incident" onClose={() => setReport(false)} submitLabel="Report"
      intro="Tell the security team what you saw. Don’t investigate further or forward suspicious messages to others."
      initial={{ detected_at: new Date().toISOString().slice(0, 16), detection_source: 'Employee report', severity: 'medium', incident_type: 'suspicious_activity' }}
      fields={[{ name: 'title', label: 'What happened?', required: true }, { name: 'incident_type', label: 'Type', type: 'select', options: ['phishing', 'lost_device', 'suspicious_activity',
        'unauthorized_access', 'malware', 'data_exposure', 'credential_compromise', 'other'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'detected_at', label: 'When', type: 'datetime-local', half: true }, { name: 'severity', label: 'How serious does it look?', type: 'select', half: true,
        options: ['low', 'medium', 'high', 'critical'].map((v) => ({ value: v, label: humanize(v) })) }, { name: 'impact', label: 'Details', type: 'textarea' }]}
      onSubmit={(v) => api.post('r/incidents', { ...v, detection_source: 'Employee report' })} />}</>;
}

export function MyPolicies() {
  const q = useR('my-policies');
  const ack = useAction((v: { id: string; action: string; question?: string }) => api.post(`policies/${v.id}/${v.action}`, { question: v.question }), [K], 'Thank you');
  const [ask, setAsk] = useState<string | null>(null);
  return <>{T('My policies', 'Policies you are asked to read and acknowledge. Questions go to the policy owner.')}
    <Load q={q}>{() => <div className="stack">{q.data.rows.length === 0 && <Card><p className="muted">Nothing to acknowledge.</p></Card>}
      {q.data.rows.map((p: any) => <Card key={p.policyId + p.version} title={`${p.title} · v${p.version}`} actions={p.acknowledgedAt
        ? <Status value="approved" label={`Acknowledged ${fmtDate(p.acknowledgedAt)}`} />
        : <div className="row"><Button size="sm" onClick={() => ack.mutate({ id: p.policyId, action: 'acknowledge' })} loading={ack.isPending}>I have read and understood</Button>
          <Button size="sm" variant="ghost" onClick={() => setAsk(p.policyId)}>Ask a question</Button></div>}>
        <p className="xs muted">{p.number} · effective {fmtDate(p.effectiveOn)}</p><div className="prewrap small">{p.body}</div>
        {p.question && <Alert tone="info">Your question: {p.question}{p.answer ? ` — Answer: ${p.answer}` : ''}</Alert>}</Card>)}</div>}</Load>
    {ask && <FormDialog title="Ask the policy owner" onClose={() => setAsk(null)} fields={[{ name: 'question', label: 'Your question', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`policies/${ask}/ask`, v)} onDone={() => void q.refetch()} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
function RiskExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const h = useR(`risks/${d.id}/assessments`);
  const [dlg, setDlg] = useState<null | 'assess' | 'accept'>(null);
  const n = (v: any) => Number(v);
  const scale = [1, 2, 3, 4, 5].map((v) => ({ value: String(v), label: String(v) }));
  return <div className="stack">
    <div className="row row--wrap"><Button size="sm" onClick={() => setDlg('assess')}>Record assessment</Button>
      {d.status !== 'accepted' && d.status !== 'closed' && <Button size="sm" variant="outline" onClick={() => setDlg('accept')}>Request acceptance</Button>}</div>
    {h.data && <>
      {h.data.appetite && <p className="small">Appetite: {h.data.appetite.title} — threshold {h.data.appetite.threshold} (escalates at {h.data.appetite.escalation}).</p>}
      {h.data.trendNote && <Note>{h.data.trendNote}</Note>}
      <DataTable rows={h.data.rows} empty="No assessments yet" columns={[{ key: 'o', label: 'Assessed', render: (a: any) => <>{fmtDate(a.on)}<div className="xs muted">{a.by} · {a.reason}</div></> },
        { key: 'i', label: 'Inherent', num: true, render: (a: any) => a.inherent }, { key: 'r', label: 'Residual', num: true, render: (a: any) => a.residual },
        { key: 'l', label: 'Level', render: (a: any) => a.level }]} />
      {h.data.controls.length > 0 && <p className="small">Controls: {h.data.controls.map((c: any) => `${c.number} (${c.effectiveness})`).join(', ')}</p>}</>}
    {dlg === 'assess' && <FormDialog title="Record an assessment" onClose={() => setDlg(null)} intro="Inherent is before controls; residual is after controls. Residual can't exceed inherent."
      fields={[{ name: 'inherent_likelihood', label: 'Inherent likelihood', type: 'select', options: scale, half: true, required: true },
        { name: 'inherent_impact', label: 'Inherent impact', type: 'select', options: scale, half: true, required: true },
        { name: 'residual_likelihood', label: 'Residual likelihood', type: 'select', options: scale, half: true, required: true },
        { name: 'residual_impact', label: 'Residual impact', type: 'select', options: scale, half: true, required: true },
        { name: 'reason', label: 'Why now', type: 'select', options: ['periodic', 'incident', 'control_failure', 'business_change', 'regulation', 'third_party', 'exposure', 'kri']
          .map((v) => ({ value: v, label: humanize(v) })) }, { name: 'notes', label: 'Notes', type: 'textarea' }]}
      onSubmit={(v) => api.post(`risks/${d.id}/assess`, { ...v, inherent_likelihood: n(v.inherent_likelihood), inherent_impact: n(v.inherent_impact),
        residual_likelihood: n(v.residual_likelihood), residual_impact: n(v.residual_impact) })} onDone={() => { refresh(); void h.refetch(); }} />}
    {dlg === 'accept' && <FormDialog title="Request risk acceptance" onClose={() => setDlg(null)} submitLabel="Send for approval"
      intro="Acceptance is never permanent and is approved by someone else — the executive for high and critical residual risk."
      fields={[{ name: 'reason', label: 'Reason', type: 'textarea', required: true }, { name: 'justification', label: 'Business justification', type: 'textarea', required: true },
        { name: 'compensating_controls', label: 'Compensating controls (required for high / critical)', type: 'textarea' },
        { name: 'expires_on', label: 'Expires / review by', type: 'date', required: true }]}
      onSubmit={(v) => api.post(`risks/${d.id}/accept`, v)} onDone={refresh} />}
  </div>;
}

export function Risks() {
  return <Reg kind="risks" title="Risk register" desc="Inherent (before controls), residual (after controls) and target (after treatment) ratings. A trend needs two assessments."
    extra={(d, refresh) => <RiskExtra d={d} refresh={refresh} />} />;
}

export function Heatmap() {
  const [basis, setBasis] = useState<'residual' | 'inherent'>('residual');
  const q = useR('heatmap', { basis });
  return <>{T('Risk heatmap', 'Likelihood × impact for open risks. Labels come from your organization’s risk matrix.', <div className="row">
    <Button size="sm" variant={basis === 'residual' ? 'primary' : 'outline'} onClick={() => setBasis('residual')}>Residual</Button>
    <Button size="sm" variant={basis === 'inherent' ? 'primary' : 'outline'} onClick={() => setBasis('inherent')}>Inherent</Button></div>)}
    <Load q={q}>{() => { const d = q.data; return <Card>
      <table className="heatmap" style={{ borderCollapse: 'collapse', width: '100%' }}><tbody>
        {[5, 4, 3, 2, 1].map((l) => <tr key={l}><th className="xs" style={{ textAlign: 'right', paddingRight: 8 }}>{d.likelihood[l - 1] ?? l}</th>
          {[1, 2, 3, 4, 5].map((i) => { const n = d.cells[`${l}-${i}`] ?? 0; const level = d.levels[`${l}-${i}`];
            return <td key={i} style={{ border: '1px solid var(--line, #ddd)', height: 56, textAlign: 'center' }} className={`hm hm--${level}`} title={humanize(level)}>
              {n ? <Link to={`/risk/risks?${basis}_level=${level}`}><strong>{n}</strong></Link> : <span className="muted">·</span>}</td>; })}</tr>)}
        <tr><th />{[1, 2, 3, 4, 5].map((i) => <th key={i} className="xs">{d.impact[i - 1] ?? i}</th>)}</tr></tbody></table>
      <Note>{d.total} rated · {d.unrated} not yet rated on this basis. Rows: likelihood; columns: impact.</Note></Card>; }}</Load></>;
}

export const Treatments = () => <Reg kind="treatments" title="Risk treatment" desc="Actions that reduce, avoid, transfer or share a risk. Verified by someone other than the owner." />;
export const Acceptances = () => <Reg kind="acceptances" title="Risk acceptances" desc="Time-boxed, justified and approved by someone else. Expired acceptances return the risk to monitoring." />;
export const Appetite = () => <Reg kind="appetite" title="Risk appetite & tolerance" desc="Thresholds per category or unit. A risk above its threshold is flagged and escalated." />;
export function Kris() {
  return <Reg kind="kris" title="Key risk indicators" desc="Indicators fed from source modules, or entered by their owner. A red reading triggers reassessment."
    extra={(d, refresh) => d.source === 'manual' ? <KriReading id={d.id} onDone={refresh} /> : <Note>Fed from {d.source}.</Note>} />;
}
function KriReading({ id, onDone }: { id: string; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  return <>{<Button size="sm" variant="outline" onClick={() => setOpen(true)}>Record reading</Button>}
    {open && <FormDialog title="Record KRI reading" onClose={() => setOpen(false)} fields={[{ name: 'value', label: 'Value', type: 'number', required: true }]}
      onSubmit={(v) => api.post(`kris/${id}/reading`, v)} onDone={onDone} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
export const Frameworks = () => <Reg kind="frameworks" title="Frameworks & regulations" desc="What Click tracks. Adding a framework is not a claim of compliance or certification." />;
export function Requirements() {
  return <Reg kind="requirements" title="Requirements" desc="Compliance status is derived from controls, tests, accepted evidence, findings and exceptions — never set by hand."
    extra={(d) => <Trace id={d.id} />} />;
}
function Trace({ id }: { id: string }) {
  const q = useR(`requirements/${id}/trace`);
  if (!q.data) return null;
  const d = q.data;
  return <div className="stack"><p className="small"><strong>{d.requirement.compliance}</strong> — {d.requirement.basis?.why}</p>
    {d.controls.map((c: any) => <div key={c.number} className="small"><strong>{c.number}</strong> {c.title} · {c.effectiveness}{c.owner ? ` · ${c.owner}` : ''}
      <div className="xs muted">Tests: {c.tests.map((t: any) => `${t.number} ${t.result ?? t.status}`).join(', ') || 'none'} · Evidence: {c.evidence.map((e: any) => `${e.number} (${e.status})`).join(', ') || 'none'}</div></div>)}</div>;
}
export const Obligations = () => <Reg kind="obligations" title="Regulatory obligations" desc="Filings, reports, reviews and renewals with owners and due dates. Recurring ones roll forward when completed." />;
export function Policies() {
  return <Reg kind="policies" title="Policies & standards" desc="Versions are never overwritten. Publishing needs approval by someone other than the author; acknowledgments are per version."
    extra={(d, refresh) => <PolicyExtra d={d} refresh={refresh} />} />;
}
function PolicyExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const q = useR(`policies/${d.id}/versions`);
  const [dlg, setDlg] = useState(false);
  const submit = useAction(() => api.post(`policies/${d.id}/submit`, {}), [K], 'Sent for approval');
  return <div className="stack">
    <div className="row"><Button size="sm" variant="outline" onClick={() => setDlg(true)}>Write new version</Button>
      {['draft', 'review', 'revision'].includes(d.status) && <Button size="sm" onClick={() => submit.mutate(undefined as any, { onSuccess: refresh })} loading={submit.isPending}>Submit for approval</Button>}</div>
    {submit.error && <Alert tone="error">{errMsg(submit.error)}</Alert>}
    {q.data && <><DataTable rows={q.data.versions} columns={[{ key: 'v', label: 'Version', render: (v: any) => `v${v.version}` }, { key: 's', label: 'Status', render: (v: any) => v.status },
      { key: 'a', label: 'Author / approver', render: (v: any) => `${v.author ?? '—'} / ${v.approvedBy ?? '—'}` }, { key: 'e', label: 'Effective', render: (v: any) => fmtDate(v.effectiveOn) },
      { key: 'h', label: 'Hash', render: (v: any) => <span className="mono xs">{v.sha256}</span> }]} />
      <p className="small">Acknowledged {q.data.acknowledgment.done} of {q.data.acknowledgment.required}.</p></>}
    {dlg && <FormDialog title="Policy text" wide onClose={() => setDlg(false)} fields={[{ name: 'summary', label: 'What changed' }, { name: 'body', label: 'Policy text', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`policies/${d.id}/version`, v)} onDone={() => { refresh(); void q.refetch(); }} />}
  </div>;
}
export const Controls = () => <Reg kind="controls" title="Control library" desc="Effectiveness comes from the latest reviewed test — never set by hand. Key controls are tested independently." />;
export const Tests = () => <Reg kind="tests" title="Control testing" desc="Planned → evidence → performed → reviewed by someone other than the tester and the control owner. Failures raise findings." />;
export const EvidencePage = () => <Reg kind="evidence" title="Evidence" desc="Points to a document or system record. Reviewed by someone other than the collector. Incident evidence views are logged." />;
export const Assessments = () => <Reg kind="assessments" title="Assessments & external audits" desc="Compliance, gap and maturity assessments, external / regulatory / certification audits, security and third-party assessments. Internal audit engagements live in Audit." />;
export const Findings = () => <Reg kind="findings" title="Findings" desc="Root cause → corrective action → evidence → independent verification → closure." />;
export const Actions = () => <Reg kind="actions" title="Corrective actions" desc="Implemented with evidence or a remediation reference; verified by someone other than the action and finding owners. Overdue actions escalate." />;
export function Exceptions() {
  return <Reg kind="exceptions" title="Exceptions & waivers" desc="Temporary, justified, with a compensating control — approved by someone else and expiring unless explicitly renewed."
    extra={(d, refresh) => d.status === 'draft' ? <SubmitException id={d.id} onDone={refresh} /> : null} />;
}
function SubmitException({ id, onDone }: { id: string; onDone: () => void }) {
  const go = useAction(() => api.post(`exceptions/${id}/submit`, {}), [K], 'Sent for approval');
  return <>{go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}<Button size="sm" onClick={() => go.mutate(undefined as any, { onSuccess: onDone })} loading={go.isPending}>Submit for approval</Button></>;
}
export const Certifications = () => <Reg kind="certifications" title="Certifications" desc="Valid only with the accepted certificate or report as evidence and a future expiry." />;

// ---------------------------------------------------------------------------------------------------------------------
export const Assets = () => <Reg kind="assets" title="Security assets" desc="Systems, apps, APIs, databases, cloud and SaaS. Secrets are recorded by name and rotation date — never their values." />;
export const DataAssets = () => <Reg kind="data" title="Data inventory" desc="What sensitive data Click holds, where, and how it must be handled." />;
export const Vulnerabilities = () => <Reg kind="vulnerabilities" title="Vulnerabilities" desc="Severity-based remediation deadlines. Fixes are verified by someone other than the fixer; exceptions need approval." />;
export const Threats = () => <Reg kind="threats" title="Threats" desc="Threats relevant to Click, the assets they target and the controls that address them." />;
export function Alerts() {
  return <Reg kind="alerts" title="Security monitoring" desc="Alerts from monitoring sources. Escalation to an incident is a person's decision."
    extra={(d, refresh) => ['new', 'investigating'].includes(d.status) ? <Escalate id={d.id} onDone={refresh} /> : null} />;
}
function Escalate({ id, onDone }: { id: string; onDone: () => void }) {
  const go = useAction(() => api.post(`incidents/${id}/from-alert`, {}), [K], 'Incident opened');
  return <Button size="sm" variant="outline" onClick={() => go.mutate(undefined as any, { onSuccess: onDone })} loading={go.isPending}>Escalate to an incident</Button>;
}
export function Incidents() {
  return <Reg kind="incidents" title="Security incidents" desc="Detected → triage → classified → contained → investigated → eradicated → recovered → verified → closed → lessons. Investigation detail is need-to-know."
    extra={(d, refresh) => <IncidentExtra d={d} refresh={refresh} />} />;
}
function IncidentExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const act = useAction((a: string) => api.post(`incidents/${d.id}/${a}`, {}), [K], 'Done');
  return <div className="row row--wrap">{act.error && <Alert tone="error">{errMsg(act.error)}</Alert>}
    <Button size="sm" variant="outline" onClick={() => act.mutate('finding', { onSuccess: refresh })}>Raise a finding</Button>
    <Button size="sm" variant="outline" onClick={() => act.mutate('legal-matter', { onSuccess: refresh })}>Refer to Legal</Button></div>;
}
export function Access() {
  const q = useR('access-security');
  const rows = (x: any) => <DataTable rows={(x.rows ?? []).map((r: any, i: number) => ({ ...r, id: i }))} empty="—" columns={[{ key: 'u', label: 'Person', render: (r: any) => r.user ?? '—' },
    { key: 'r', label: 'Role', render: (r: any) => r.role ?? '—' }, { key: 'd', label: 'Until / last sign-in', render: (r: any) => fmtDateTime(r.until ?? r.lastLogin) }]} />;
  return <>{T('Access security', 'Read from Identity & Access — the source of truth. Changes are made there, not here.', <Link className="btn btn--outline" to="/access">Open Identity & Access</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Employee MFA', value: d.mfa.pct === null ? '—' : `${d.mfa.pct}%`, hint: `${d.mfa.enabled} of ${d.mfa.accounts}` },
        { label: 'Privileged access', value: d.privileged.count, hint: `${d.privileged.withoutMfa} without MFA` }, { label: 'Dormant accounts', value: d.dormant.count },
        { label: 'Temporary access', value: d.temporary.count }, { label: 'Break-glass active', value: d.breakGlass.count, tone: d.breakGlass.count ? 'alert' : undefined },
        { label: 'Failed sign-ins (7 days)', value: d.failedSignins7d }, { label: 'Live SoD exceptions', value: d.sodExceptions },
        { label: 'Access reviews overdue', value: d.overdueReviews, tone: d.overdueReviews ? 'alert' : undefined }]} />
      {d.namesVisible ? <div className="grid grid--2"><Card title="Privileged" flush>{rows(d.privileged)}</Card><Card title="Dormant" flush>{rows(d.dormant)}</Card>
        <Card title="Temporary" flush>{rows(d.temporary)}</Card><Card title="Break-glass" flush>{rows(d.breakGlass)}</Card></div>
        : <Note>Names are shown only to people allowed to analyse access.</Note>}<Note>{d.note}</Note></div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function ThirdParties() {
  const q = useR('third-party-overview');
  return <>{T('Third-party risk', 'Partners, suppliers, carriers, payment, cloud and software providers — rated from what they access, assessments, findings and contract terms.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack"><div className="grid grid--2">
      <Card title="By rating"><Dict data={d.byRating} /></Card>
      <Card title="Concentration" flush><DataTable rows={(d.concentration ?? []).map((c: any, i: number) => ({ ...c, id: i }))} empty="No concentration data" columns={[
        { key: 's', label: 'Service', render: (c: any) => c.serviceType }, { key: 'p', label: 'Largest provider', render: (c: any) => (c.top ? `${c.top} (${c.topShare}%) of ${c.providers}` : c.basis) },
        { key: 'f', label: '', render: (c: any) => (c.flag ? <Status value="rejected" label="Concentrated" /> : '') }]} /></Card></div><Note>{d.note}</Note></div>; }}</Load>
    <Register api={api} kind="third-parties" title="" qk={K} renderExtra={(t, refresh) => <Rate id={t.id} onDone={refresh} />} /></>;
}
function Rate({ id, onDone }: { id: string; onDone: () => void }) {
  const go = useAction(() => api.post(`third-parties/${id}/rate`, {}), [K], 'Rating refreshed');
  return <Button size="sm" variant="outline" onClick={() => go.mutate(undefined as any, { onSuccess: onDone })} loading={go.isPending}>Recalculate rating</Button>;
}
export const Services = () => <Reg kind="services" title="Critical services & BIA" desc="Business impact, RTO, RPO and maximum tolerable downtime; the systems, providers and locations each service depends on." />;
export const Plans = () => <Reg kind="plans" title="Continuity & DR plans" desc="Approved by someone with continuity authority; tested on a schedule." />;
export const RecoveryTests = () => <Reg kind="recovery-tests" title="Recovery testing" desc="Tabletop to technical failover. A failed test raises a finding and needs a retest." />;
export const Crises = () => <Reg kind="crises" title="Crisis management" desc="Command, communications, decisions and recovery for major events." />;

// ---------------------------------------------------------------------------------------------------------------------
export function Calendar() {
  const q = useR('calendar', { days: 90 });
  return <>{T('Governance calendar', 'Risk reviews, control tests, compliance deadlines, policy reviews, assessments, certifications, recovery tests and exception expiries — next 90 days.')}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.items.map((x: any, i: number) => ({ ...x, id: i }))} empty="Nothing scheduled" columns={[
      { key: 'd', label: 'Date', render: (x: any) => <span className={x.overdue ? 'text-danger' : ''}>{fmtDate(x.on)}</span> }, { key: 'k', label: 'What', render: (x: any) => x.kind },
      { key: 't', label: 'Item', render: (x: any) => <Link to={x.link}>{x.number ? `${x.number} · ` : ''}{x.title}</Link> }]} /></Card>}</Load></>;
}
export function Committees() {
  const t = TabBar({ initial: 'committees', items: [{ value: 'committees', label: 'Committees' }, { value: 'meetings', label: 'Meetings' }, { value: 'decisions', label: 'Decisions' }] as const });
  return <>{T('Committees & decisions', 'Risk, security and compliance committees, their meetings, minutes and the decisions they record.')}{t.bar}<Register key={t.v} api={api} kind={t.v} title="" qk={K} /></>;
}
export const Awareness = () => <Reg kind="awareness" title="Security awareness" desc="Training and authorised phishing simulations. Results are aggregate — never used to shame individuals." />;

export function Analytics() {
  const q = useR('analytics');
  return <>{T('Analytics & executive report', 'Risk, compliance, controls, findings, security, third-party and continuity indicators — from records you can see.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.risk && <div className="grid grid--2"><Card title="Open risks by residual level"><Dict data={d.risk.byResidual} /></Card><Card title="Trend"><Dict data={d.risk.trend} /></Card>
        <Card title="Treatment progress"><Dict data={d.risk.treatmentProgress} /></Card><Card title="By business domain"><Dict data={d.risk.byDomain} /></Card></div>}
      {d.topRisks && <Card title="Top risks" flush><RiskCards rows={d.topRisks} /></Card>}
      {d.complianceHeatmap && <Card title="Compliance by framework" flush><DataTable rows={d.complianceHeatmap.map((f: any) => ({ ...f, id: f.framework }))} columns={[
        { key: 'f', label: 'Framework', render: (f: any) => <>{f.framework}{f.certified && <div className="xs muted">Certified</div>}</> },
        { key: 'r', label: 'Requirements', num: true, render: (f: any) => f.requirements }, { key: 'c', label: 'Compliant', num: true, render: (f: any) => f.compliance.compliant ?? 0 },
        { key: 'g', label: 'Gaps', num: true, render: (f: any) => (f.compliance.non_compliant ?? f.compliance.nonCompliant ?? 0) + (f.compliance.partially_compliant ?? f.compliance.partiallyCompliant ?? 0) },
        { key: 'e', label: 'Effective controls', num: true, render: (f: any) => `${f.effective} / ${f.controls}` }, { key: 'o', label: 'Open findings', num: true, render: (f: any) => f.openFindings }]} /></Card>}
      <div className="grid grid--2">
        {d.controls && <Card title="Controls by effectiveness"><Dict data={d.controls.byEffectiveness} /></Card>}
        {d.findings && <Card title="Open findings by severity"><Dict data={d.findings.openBySeverity} /><Note>{d.findings.overdue} overdue · {d.findings.closed90d} closed in 90 days</Note></Card>}
        {d.security && <Card title="Security"><Dict data={d.security.vulnerabilities} />{d.security.mfaCoveragePct !== undefined && <Note>MFA coverage {d.security.mfaCoveragePct ?? '—'}% ({d.security.mfaBasis}) · {d.security.backupTested} assets with tested backups ({d.security.backupBasis})</Note>}</Card>}
        {d.thirdParty && <Card title="Third parties by rating"><Dict data={d.thirdParty.byRating} /></Card>}
        {d.continuity && <Card title="Continuity"><Dict data={d.continuity} /></Card>}
      </div>
      {d.security?.heatmap && <Card title="Security heatmap by asset" flush><DataTable rows={d.security.heatmap.map((a: any) => ({ ...a, id: a.asset }))} columns={[
        { key: 'a', label: 'Asset', render: (a: any) => <>{a.asset}{a.exposed && <div className="xs muted">Internet-exposed</div>}</> }, { key: 'c', label: 'Criticality', render: (a: any) => lvl(a.criticality) },
        { key: 'cr', label: 'Critical vulns', num: true, render: (a: any) => a.critical }, { key: 'h', label: 'High vulns', num: true, render: (a: any) => a.high },
        { key: 'i', label: 'Incidents', num: true, render: (a: any) => a.incidents }]} /></Card>}
      <Note>{d.note}</Note></div>; }}</Load></>;
}

export function Settings() {
  const q = useR('settings');
  const [edit, setEdit] = useState(false);
  return <>{T('Risk & compliance settings', 'The risk matrix, acceptance and exception limits, independent testing, vulnerability SLAs and escalation. Changes are audited.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="Settings" actions={d.canConfigure && <Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>}><dl className="kv">
        <dt>Scoring</dt><dd>{humanize(d.scoring)}</dd><dt>Bands</dt><dd>{(d.bands ?? []).map((b: any) => `${b[0]}+ ${humanize(b[1])}`).join(' · ')}</dd>
        <dt>Likelihood</dt><dd>{(d.likelihoodLabels ?? []).join(' · ')}</dd><dt>Impact</dt><dd>{(d.impactLabels ?? []).join(' · ')}</dd>
        <dt>Acceptance authority</dt><dd>{Object.entries(d.acceptanceAuthority ?? {}).map(([k, v]) => `${humanize(k)}: ${v}`).join(' · ') || '—'}</dd>
        <dt>Longest acceptance</dt><dd>{d.acceptanceMaxDays} days</dd><dt>Longest exception</dt><dd>{d.exceptionMaxDays} days</dd>
        <dt>Independent testing of key controls</dt><dd>{d.independentTesting ? 'Required' : 'Not required'}</dd>
        <dt>Vulnerability SLAs</dt><dd>{Object.entries(d.vulnSlaDays ?? {}).map(([k, v]) => `${humanize(k)} ${v}d`).join(' · ')}</dd>
        <dt>Escalation</dt><dd>{(d.escalationDays ?? []).join(', ')} days overdue</dd><dt>Concentration flag</dt><dd>{d.concentrationPct}% of a service type</dd></dl></Card>
      <Card title="Connected KRI metrics" flush><DataTable rows={d.metrics.map((m: any) => ({ ...m, id: m.key }))} columns={[{ key: 'k', label: 'Metric', render: (m: any) => m.label },
        { key: 'c', label: 'Key', render: (m: any) => <span className="mono xs">{m.key}</span> }]} /></Card>
      {edit && <FormDialog title="Risk & compliance settings" onClose={() => setEdit(false)} initial={{ acceptance_max_days: d.acceptanceMaxDays, exception_max_days: d.exceptionMaxDays,
        independent_testing: d.independentTesting, escalation_days: (d.escalationDays ?? []).join(' '), concentration_pct: d.concentrationPct, scoring: d.scoring }}
        fields={[{ name: 'scoring', label: 'Scoring model', type: 'select', options: ['multiply', 'weighted', 'max'].map((v) => ({ value: v, label: humanize(v) })) },
          { name: 'acceptance_max_days', label: 'Longest risk acceptance (days)', type: 'number', half: true }, { name: 'exception_max_days', label: 'Longest exception (days)', type: 'number', half: true },
          { name: 'escalation_days', label: 'Escalate overdue actions after (days, e.g. 1 7 14)' }, { name: 'concentration_pct', label: 'Concentration flag (%)', type: 'number', half: true },
          { name: 'independent_testing', label: 'Key controls need independent testing', type: 'checkbox' }]}
        onSubmit={(v) => api.patch('settings', v)} onDone={() => void q.refetch()} />}</div>; }}</Load></>;
}
