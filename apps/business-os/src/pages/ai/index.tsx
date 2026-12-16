/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 19 — AI & Automation: Ask Business OS and the AI analyst (with your access only), agents that act with their own
 * service role intersected with yours, recommendations that become tasks or approvals, catalog-only automations with dry
 * runs, versions, approval, limits and owned exceptions, process intelligence, AI governance (models, evaluations,
 * incidents, request log), usage and cost, the emergency stop and settings. AI proposes; people decide. */
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button } from '@click/ui';
import { aiApi } from '../../lib/api';
import { fmtDateTime, fmtNumber, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Alert, Card, LoadingRows, QueryError, Status } from '../../components/ui';

const api = aiApi;
const K = ['os', 'ai'];
const ROOT = '/ai';
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="AI & Automation" root={ROOT} title={title} desc={desc} actions={actions} />;
function useR<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} onRetry={() => void q.refetch()} />;
  return <>{children()}</>;
}
const errMsg = (e: any) => e?.message ?? 'That didn’t work.';
const Note = ({ children }: { children: React.ReactNode }) => <p className="xs muted">{children}</p>;
const flat = (d: any) => ({ ...d, ...(d?.extra ?? {}) });
function Reg({ kind, title, desc, extra, base }: { kind: string; title: string; desc: React.ReactNode; extra?: (d: any, refresh: () => void) => React.ReactNode; base?: Record<string, any> }) {
  return <>{T(title, desc)}<Register api={api} kind={kind} title="" qk={K} base={base} renderExtra={extra ? (d, r) => extra(flat(d), r) : undefined} /></>;
}
const RUN_TONE: Record<string, string> = { completed: 'approved', waiting_approval: 'pending', skipped: 'pending', cancelled: 'rejected', failed: 'rejected',
  partial: 'pending', timed_out: 'rejected', running: 'pending', would_run: 'approved', done: 'approved', not_met: 'pending' };
const Json = ({ v }: { v: any }) => <pre className="xs" style={{ whiteSpace: 'pre-wrap', margin: 0, background: 'var(--c-surface-2, #f4f6fb)', padding: 8, borderRadius: 6 }}>{JSON.stringify(v, null, 2)}</pre>;
function Steps({ steps }: { steps: any[] }) {
  return <DataTable rows={steps ?? []} empty="No steps" columns={[
    { key: 'a', label: 'Step', render: (s: any) => s.action },
    { key: 's', label: 'Status', render: (s: any) => <Status value={RUN_TONE[s.status] ?? 'pending'} label={humanize(s.status)} /> },
    { key: 'o', label: 'Output / error', render: (s: any) => (s.error ? <span className="text-danger small">{s.error}</span> : <span className="xs">{s.output ? JSON.stringify(s.output) : ''}</span>) }]} />;
}
const Principles = ({ items }: { items: string[] }) => <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{items.map((p) => <li key={p}>{p}</li>)}</ul>;

export function AILayout() { return <ModuleShell api={api} label="AI & Automation" root={ROOT} icon="sparkle" />; }

// ---------------------------------------------------------------------------------------------------------------------
// Overview, assistant, analyst
// ---------------------------------------------------------------------------------------------------------------------
export function AIHome() {
  const q = useR('home');
  return <>{T('AI & Automation', 'Business AI with your access, automations from an approved catalog, and the controls that keep both safe.',
    <Link className="btn btn--outline" to={`${ROOT}/assistant`}>Ask Business OS</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.emergency && <Alert tone="error">An emergency stop is in force — AI and automation are paused. <Link to={`${ROOT}/governance`}>Control center</Link></Alert>}
      {!d.aiEnabled && <Alert tone="warning">Click AI is turned off for this organization.</Alert>}
      <Kpis items={[
        ...(d.automations ? [{ label: 'Active automations', value: d.automations.active ?? 0 }, { label: 'In review', value: d.automations.review ?? 0 }] : []),
        ...(d.runs24h ? [{ label: 'Runs (24 h)', value: Object.values(d.runs24h as Record<string, number>).reduce((a, b) => a + b, 0) }] : []),
        ...(d.openExceptions !== undefined ? [{ label: 'Open exceptions', value: d.openExceptions, tone: d.openExceptions ? 'danger' : undefined }] : []),
        ...(d.recommendations !== undefined ? [{ label: 'Proposals for you', value: d.recommendations }] : []),
        ...(d.usage ? [{ label: 'AI spend this month', value: money(d.usage.monthSpend, 'INR'), hint: `Budget ${money(d.usage.budget, 'INR')}` }] : []),
      ] as any} />
      <div className="grid grid--2">
        <Card title="How Click AI works"><Principles items={d.principles} /><Note>Model: {d.model}</Note></Card>
        <Card title="Your recent requests" flush><DataTable rows={d.myRecent} empty="You haven't asked anything yet" columns={[
          { key: 'p', label: 'Request', render: (r: any) => <><span className="small">{r.prompt}</span><div className="xs muted">{r.number} · {r.kind}</div></> },
          { key: 'a', label: 'When', render: (r: any) => fmtDateTime(r.at) }]} /></Card>
        {d.runs24h && <Card title="Automation runs in the last 24 hours"><dl className="kv">{Object.entries(d.runs24h).map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></div>)}</dl>
          <Link className="small" to={`${ROOT}/runs`}>All runs →</Link></Card>}
      </div></div>; }}</Load></>;
}

function AskBox({ path, placeholder, render }: { path: string; placeholder: string; render: (d: any) => React.ReactNode }) {
  const [text, setText] = useState('');
  const [out, setOut] = useState<any>(null);
  const go = useAction((q: string) => api.post(path, path === 'assistant' || path === 'analyst' ? { question: q } : { text: q }), [K]);
  return <div className="stack">
    <Card><form className="row" onSubmit={(e) => { e.preventDefault(); if (text.trim()) go.mutate(text, { onSuccess: (d: any) => setOut(d) }); }}>
      <input className="field__input" aria-label="Question" placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} maxLength={500} style={{ flex: 1 }} />
      <Button type="submit" loading={go.isPending}>Ask</Button></form>
      {go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}</Card>
    {out && (out.blocked ? <Alert tone="warning">{out.answer}</Alert> : render(out))}
  </div>;
}

export function Assistant() {
  return <>{T('Ask Business OS', 'Answers from the records you can see — approvals, tasks, KPIs, automations and more. Nothing is changed by asking.')}
    <AskBox path="assistant" placeholder="e.g. What is waiting on me?" render={(d) => <Card title={d.labels?.answer ?? 'Answer'}>
      <p style={{ whiteSpace: 'pre-wrap' }}>{d.answer}</p>
      {d.link && <Link className="small" to={d.link}>Open the source →</Link>}
      <Note>{d.labels?.note ?? 'AI-assisted.'} Request {d.number}. <Link to={`${ROOT}/requests?open=${d.request}`}>Rate this answer</Link> · <Link to={`${ROOT}/incidents`}>Report a problem</Link></Note>
    </Card>} /></>;
}

export function Analyst() {
  return <>{T('AI analyst', 'Explains a governed KPI: what changed, when, by how much, the source and the limits. It never claims a cause.')}
    <AskBox path="analyst" placeholder="e.g. Why did GTV change last month?" render={(d) => <Card title={d.kind === 'answer' ? 'Analysis' : 'Answer'}>
      {d.kind !== 'answer' ? <p>{d.answer}</p> : <dl className="kv">{d.sections.map((s: any) => <div key={s.key} style={{ display: 'contents' }}><dt>{s.label}</dt><dd className="small">{s.text}</dd></div>)}</dl>}
      {d.evidence?.[0]?.drill && <Link className="small" to={d.evidence[0].drill}>Drill down →</Link>}
      <Note>From the analytics semantic layer with your access · request {d.number}</Note></Card>} /></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Agents and recommendations
// ---------------------------------------------------------------------------------------------------------------------
function AgentRun({ d }: { d: any }) {
  const [goal, setGoal] = useState('');
  const [out, setOut] = useState<any>(null);
  const go = useAction((g: string) => api.post(`agents/${d.id}/run`, { goal: g }), [K]);
  if (d.status !== 'active') return <Note>Only active agents can be used.</Note>;
  return <div className="stack">
    <form className="row" onSubmit={(e) => { e.preventDefault(); if (goal.trim()) go.mutate(goal, { onSuccess: setOut }); }}>
      <input className="field__input" aria-label="Goal" placeholder="What should the agent help with?" value={goal} onChange={(e) => setGoal(e.target.value)} style={{ flex: 1 }} />
      <Button type="submit" size="sm" loading={go.isPending}>Run agent</Button></form>
    {go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}
    {out && (out.blocked ? <Alert tone="warning">{out.answer}</Alert> : <>
      {out.findings?.map((f: any, i: number) => <div key={i} className="small"><strong>{f.tool}:</strong> {f.answer} {f.link && <Link to={f.link}>Open</Link>}</div>)}
      {out.recommendation && <Alert tone="info">Proposed: <Link to={`${ROOT}/recommendations?open=${out.recommendation.id}`}>{out.recommendation.number} · {out.recommendation.title}</Link></Alert>}
      <Note>{out.note}</Note></>)}
    <Note>The agent uses its own service role, limited to what you may do too. {d.serviceAccount && <>Acts as “{d.serviceAccount}”.</>}</Note>
  </div>;
}
export const Agents = () => <Reg kind="agents" title="AI agents" desc="Agents gather facts and propose next steps. They act with their own service role, never more than the person using them, and changes always go through tasks or approvals."
  extra={(d) => <Card title="Use this agent"><AgentRun d={d} /></Card>} />;

function Accept({ d, refresh }: { d: any; refresh: () => void }) {
  const go = useAction(() => api.post(`recommendations/${d.id}/accept`, {}), [K], 'Accepted');
  return <Card title="Why">
    <p className="small" style={{ whiteSpace: 'pre-wrap' }}>{d.rationale}</p>
    {d.proposed && <><div className="xs muted">Proposed action</div><Json v={d.proposed} /></>}
    {d.status === 'proposed' && <div className="row" style={{ marginTop: 8 }}><Button size="sm" loading={go.isPending} onClick={() => go.mutate(undefined as any, { onSuccess: refresh })}>Accept</Button>
      <Note>Accepting creates a task (or an approval request for high-risk proposals). Nothing runs automatically.</Note></div>}
    {go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}
    {d.task && <Link className="small" to="/tasks">Task created →</Link>}{d.approval && <Link className="small" to={`/approvals/${d.approval}`}>Approval request →</Link>}
  </Card>;
}
export const Recommendations = () => <Reg kind="recommendations" title="Recommendations" desc="Proposals from agents, automations and process intelligence, with the evidence. Accept to turn one into a task or an approval request; reject with a reason."
  extra={(d, r) => <Accept d={d} refresh={r} />} />;

// ---------------------------------------------------------------------------------------------------------------------
// Automations
// ---------------------------------------------------------------------------------------------------------------------
function AutomationExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const [dry, setDry] = useState<any>(null);
  const [rb, setRb] = useState(false);
  const dr = useAction(() => api.post(`automations/${d.id}/dry-run`, {}), [K]);
  const run = useAction(() => api.post(`automations/${d.id}/run`, {}), [K], 'Run finished');
  const stop = useAction((reason: string) => api.post('emergency', { scope: 'automation', target: d.id, reason }), [K], 'Stopped');
  return <div className="stack">
    <Card title="Definition">
      <dl className="kv"><dt>Trigger</dt><dd>{d.triggerLabel}</dd><dt>Actions</dt><dd>{(d.actionsExplained ?? []).join(' → ') || '—'}</dd>
        <dt>Open exceptions</dt><dd>{d.exceptions ? <Link to={`${ROOT}/exceptions`}>{d.exceptions}</Link> : 0}</dd>
        {d.approval && <><dt>Approval</dt><dd><Link to={`/approvals/${d.approval}`}>Open approval</Link></dd></>}</dl>
      <div className="row" style={{ marginTop: 8, flexWrap: 'wrap' }}>
        <Button size="sm" variant="outline" loading={dr.isPending} onClick={() => dr.mutate(undefined as any, { onSuccess: setDry })}>Dry run</Button>
        {d.status === 'active' && <Button size="sm" variant="outline" loading={run.isPending} onClick={() => run.mutate(undefined as any, { onSuccess: refresh })}>Run now</Button>}
        {(d.status === 'draft' || d.status === 'paused') && <Button size="sm" variant="ghost" onClick={() => setRb(true)}>Restore a version</Button>}
        {!d.stopped && <Button size="sm" variant="ghost" onClick={() => { const r = window.prompt('Why stop this automation now?'); if (r) stop.mutate(r, { onSuccess: refresh }); }}>Emergency stop</Button>}
      </div>
      {[dr, run, stop].map((m, i) => m.error && <Alert key={i} tone="error">{errMsg(m.error)}</Alert>)}
      {d.stopped && <Alert tone="error">Emergency-stopped. Lift it from the <Link to={`${ROOT}/governance`}>control center</Link> with a recovery note.</Alert>}
    </Card>
    {dry && <Card title={`Dry run · ${dry.sample} sample record(s)`}><Alert tone="info">{dry.note}</Alert>
      {dry.runs.map((r: any, i: number) => <div key={i} className="stack"><strong className="small">{r.record} — {r.status}</strong>{r.error && <span className="text-danger small">{r.error}</span>}<Steps steps={r.steps} /></div>)}</Card>}
    <Card title="Versions" flush><DataTable rows={d.versions ?? []} empty="No versions" columns={[
      { key: 'v', label: 'Version', render: (v: any) => `v${v.version}` }, { key: 's', label: 'Change', render: (v: any) => v.summary },
      { key: 'a', label: 'Author', render: (v: any) => v.author }, { key: 'p', label: 'Approved by', render: (v: any) => v.approvedBy ?? '—' },
      { key: 't', label: 'When', render: (v: any) => fmtDateTime(v.at) }]} /></Card>
    <Card title="Recent runs" flush><DataTable rows={d.runs ?? []} empty="No runs yet" columns={[
      { key: 'n', label: 'Run', render: (r: any) => <Link to={`${ROOT}/runs?open=${r.id}`}>{r.number}</Link> }, { key: 'r', label: 'Record', render: (r: any) => r.record },
      { key: 's', label: 'Status', render: (r: any) => <>{r.status}{r.dry && <span className="xs muted"> (dry)</span>}</> }, { key: 't', label: 'When', render: (r: any) => fmtDateTime(r.at) }]} /></Card>
    {rb && <FormDialog title="Restore an approved version" onClose={() => setRb(false)} initial={{ version: '' }}
      fields={[{ name: 'version', label: 'Version', type: 'select', options: (d.versions ?? []).filter((v: any) => v.approvedBy).map((v: any) => ({ value: String(v.version), label: `v${v.version} · ${v.summary}` })) }]}
      onSubmit={(v) => api.post(`automations/${d.id}/rollback`, v)} onDone={refresh} />}
  </div>;
}
export const Automations = () => <Reg kind="automations" title="Automations" desc={<>Trigger → conditions → catalog actions. Dry-run first; medium and high-risk automations need an approved version before activation; editing an approved one creates a new version. <Link to={`${ROOT}/builder`}>Build one</Link> or start from a <Link to={`${ROOT}/templates`}>template</Link>.</>}
  extra={(d, r) => <AutomationExtra d={d} refresh={r} />} />;

function UseTemplate({ d }: { d: any }) {
  const [done, setDone] = useState<any>(null);
  const go = useAction(() => api.post(`templates/${d.id}/use`, {}), [K], 'Draft created');
  return <Card title="Use this template"><Json v={{ trigger: d.trigger, conditions: d.conditions, actions: d.actions }} />
    <div className="row" style={{ marginTop: 8 }}><Button size="sm" loading={go.isPending} onClick={() => go.mutate(undefined as any, { onSuccess: setDone })}>Create a draft automation</Button></div>
    {go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}
    {done && <Alert tone="success">Draft {done.number} created. <Link to={`${ROOT}/automations?open=${done.id}`}>Review it</Link> — it can't run until approved and activated.</Alert>}</Card>;
}
export const Templates = () => <Reg kind="templates" title="Automation templates" desc="Ready-made starting points. Using one creates a draft you review, dry-run, submit and activate." extra={(d) => <UseTemplate d={d} />} />;

export function Builder() {
  const cat = useR('catalog');
  const [draft, setDraft] = useState<any>(null);
  const [created, setCreated] = useState<any>(null);
  const save = useAction((v: any) => api.post('r/automations', v), [K], 'Draft saved');
  return <>{T('Automation builder', 'Describe what you want; Click AI drafts a trigger and actions from the approved catalog for you to review. Drafts never run until approved and activated.')}
    <div className="stack">
      <AskBox path="builder" placeholder="e.g. Remind contract owners 90 days before a contract ends" render={(d) => (d.draft ? <Card title="AI-drafted automation">
        <Alert tone="info">{d.label}</Alert><ul className="small">{d.explanation.map((x: string) => <li key={x}>{x}</li>)}</ul><Json v={d.draft} />
        <div className="row" style={{ marginTop: 8 }}><Button size="sm" onClick={() => setDraft(d.draft)}>Review and save as draft</Button></div></Card> : <Alert tone="warning">{d.answer}</Alert>)} />
      {created && <Alert tone="success">Draft {created.number} saved. <Link to={`${ROOT}/automations?open=${created.id}`}>Open it</Link> to dry-run and submit.</Alert>}
      {save.error && <Alert tone="error">{errMsg(save.error)}</Alert>}
      <Load q={cat}>{() => <Card title="Catalog">
        <div className="grid grid--2">
          <div><strong className="small">Trigger sources you can use</strong><ul className="small">{cat.data.sources.map((s: any) => <li key={s.key}>{s.label} <span className="xs muted">({s.fields.join(', ')})</span></li>)}<li>Schedule: {cat.data.schedules.join(', ')}</li></ul></div>
          <div><strong className="small">Actions</strong><ul className="small">{cat.data.actions.map((a: any) => <li key={a.key}>{a.label} <span className="xs muted">· {a.risk} risk{a.retrySafe ? '' : ' · never retried automatically'}</span></li>)}</ul></div>
        </div><Note>Conditions: {cat.data.operators.join(', ')} · placeholders {cat.data.placeholders.join(' ')} · recipients {cat.data.recipients.join(', ')}</Note></Card>}</Load>
    </div>
    {draft && <FormDialog title="Save draft automation" wide onClose={() => setDraft(null)} initial={{ name: draft.name, purpose: draft.name, category: 'operations', trigger: JSON.stringify(draft.trigger), conditions: JSON.stringify(draft.conditions ?? {}), actions: JSON.stringify(draft.actions) }}
      fields={[{ name: 'name', label: 'Name' }, { name: 'purpose', label: 'Business purpose', type: 'textarea' }, { name: 'category', label: 'Category', half: true },
        { name: 'trigger', label: 'Trigger (JSON)', type: 'textarea' }, { name: 'conditions', label: 'Conditions (JSON)', type: 'textarea' }, { name: 'actions', label: 'Actions (JSON)', type: 'textarea' }]}
      onSubmit={(v: any) => save.mutateAsync({ ...v, trigger: JSON.parse(v.trigger), conditions: JSON.parse(v.conditions || '{}'), actions: JSON.parse(v.actions) })}
      onDone={(r: any) => { setCreated(r); setDraft(null); }} />}</>;
}

export const Runs = () => <Reg kind="runs" title="Automation runs" desc="Every run and dry run: what triggered it, the record, each step with its output, affected records, the executor and any approval."
  extra={(d) => <><Card title="Steps"><Steps steps={d.steps} /></Card><Card title="Inputs & affected records"><Json v={{ inputs: d.inputs, affected: d.affected, chain: d.chain, trigger: d.trigger }} /></Card></>} />;

function Retry({ d, refresh }: { d: any; refresh: () => void }) {
  const go = useAction(() => api.post(`exceptions/${d.id}/retry`, {}), [K], 'Retried');
  return <Card title="Run"><p className="small">{d.run?.number} · retries so far {d.run?.retries}</p><Steps steps={d.run?.steps ?? []} />
    {(d.status === 'open' || d.status === 'escalated') && (d.retrySafe ? <Button size="sm" variant="outline" loading={go.isPending} onClick={() => go.mutate(undefined as any, { onSuccess: refresh })}>Retry</Button>
      : <Alert tone="warning">This step isn't safe to retry automatically (financial, security or external). Complete it manually, then resolve the exception.</Alert>)}
    {go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}</Card>;
}
export const Exceptions = () => <Reg kind="exceptions" title="Automation exceptions" desc="Automation never fails silently. Each exception has an owner and an SLA; past the SLA it escalates to AI administrators." extra={(d, r) => <Retry d={d} refresh={r} />} />;

export function Process() {
  const q = useR('process');
  const suggest = useAction(() => api.post('process', {}), [K], 'Suggestions refreshed');
  return <>{T('Process intelligence', 'Where work waits and how automations perform — signals to investigate, not verdicts.',
    <Button size="sm" variant="outline" loading={suggest.isPending} onClick={() => suggest.mutate(undefined as any)}>Suggest automations</Button>)}
    {suggest.error && <Alert tone="error">{errMsg(suggest.error)}</Alert>}
    {suggest.data !== undefined && <Alert tone="info">{(suggest.data as any).created} new suggestion(s). <Link to={`${ROOT}/recommendations`}>Recommendations</Link></Alert>}
    <Load q={q}>{() => { const d = q.data; return <div className="grid grid--2">
      <Card title="Approval cycle time by process" flush><DataTable rows={d.approvals} empty="No decided approvals" columns={[
        { key: 'p', label: 'Process', render: (r: any) => r.process }, { key: 'n', label: 'Decided', render: (r: any) => r.decided }, { key: 'h', label: 'Avg hours', render: (r: any) => r.avgHours ?? '—' }]} /></Card>
      <Card title="Waiting now" flush><DataTable rows={d.waiting} empty="Nothing waiting" columns={[{ key: 'p', label: 'Process', render: (r: any) => r.process }, { key: 'w', label: 'Waiting', render: (r: any) => r.waiting }]} /></Card>
      <Card title="Automation performance" flush><DataTable rows={d.automations} empty="No runs yet" columns={[
        { key: 'a', label: 'Automation', render: (r: any) => r.automation }, { key: 'r', label: 'Runs', render: (r: any) => r.runs },
        { key: 's', label: 'Success', render: (r: any) => (r.successPct === null ? '—' : `${r.successPct}%`) }, { key: 'f', label: 'Failed', render: (r: any) => r.failed }]} /></Card>
      <Card title="Basis"><p className="small">{d.basis}</p><p className="small">Completed automation runs: {fmtNumber(d.completedRuns)}</p></Card>
    </div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Governance
// ---------------------------------------------------------------------------------------------------------------------
export function Governance() {
  const q = useR('emergency');
  const [scope, setScope] = useState<string | null>(null);
  const [lift, setLift] = useState<any>(null);
  return <>{T('AI control center', 'Stop everything, one automation, a category, an agent or a model — immediately, with a reason. Lifting a stop needs a recovery note. Both are audited.',
    <Button variant="primary" onClick={() => setScope('organization')}>Stop all AI & automation</Button>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.organizationStopped ? <Alert tone="error">Everything is stopped.</Alert> : <Alert tone="success">AI and automation are running.</Alert>}
      <Card title="Stops in force" flush><DataTable rows={d.active} empty="No stops in force" columns={[
        { key: 's', label: 'Scope', render: (s: any) => s.scopeLabel }, { key: 't', label: 'Target', render: (s: any) => s.target }, { key: 'r', label: 'Reason', render: (s: any) => s.reason },
        { key: 'b', label: 'By', render: (s: any) => <>{s.by}<div className="xs muted">{fmtDateTime(s.at)} · {s.runs} run(s) cancelled</div></> },
        { key: 'l', label: '', render: (s: any) => <Button size="sm" variant="outline" onClick={() => setLift(s)}>Lift</Button> }]} /></Card>
      <Card title="Targeted stop"><div className="row" style={{ flexWrap: 'wrap' }}>{['automation', 'category', 'agent', 'model'].map((s) => <Button key={s} size="sm" variant="outline" onClick={() => setScope(s)}>Stop one {s}</Button>)}</div></Card>
      {scope && <FormDialog title={`Emergency stop · ${humanize(scope)}`} onClose={() => setScope(null)} initial={{ scope, target: '', reason: '' }}
        fields={[...(scope === 'organization' ? [] : [{ name: 'target', label: humanize(scope), type: 'select' as const, options:
          scope === 'automation' ? d.automations.map((a: any) => ({ value: a.id, label: a.label })) : scope === 'agent' ? d.agents.map((a: any) => ({ value: a.id, label: a.label }))
            : scope === 'model' ? d.models.map((a: any) => ({ value: a.id, label: a.label })) : d.categories.map((c: string) => ({ value: c, label: humanize(c) })) }]),
          { name: 'reason', label: 'Reason', type: 'textarea' as const }]}
        onSubmit={(v) => api.post('emergency', { ...v, scope })} onDone={() => void q.refetch()} />}
      {lift && <FormDialog title={`Lift stop · ${lift.target}`} onClose={() => setLift(null)} initial={{ recovery: '' }} fields={[{ name: 'recovery', label: 'Recovery action taken', type: 'textarea' }]}
        onSubmit={(v) => api.post(`stops/${lift.id}/lift`, v)} onDone={() => void q.refetch()} />}
    </div>; }}</Load>
    <Register api={api} kind="stops" title="Emergency stop history" qk={K} /></>;
}

export function Models() {
  return <>{T('Models & providers', 'Approved providers (where data is processed, retention, agreement), models with the highest risk they may serve and their cost, and the capabilities AI may be used for.')}
    <Register api={api} kind="providers" title="Providers" qk={K} />
    <Register api={api} kind="models" title="Models" qk={K} />
    <Register api={api} kind="capabilities" title="Capabilities" qk={K} /></>;
}
export const Evaluations = () => <Reg kind="evaluations" title="AI evaluations" desc="Accuracy, grounding and permission-leakage tests. External models need a passing evaluation with no leakage before approval." />;
export const Incidents = () => <Reg kind="incidents" title="AI incidents" desc="Report a wrong, ungrounded or unsafe answer, data exposure, prompt injection or an outage. AI governance owns the resolution." />;
export const Requests = () => <Reg kind="requests" title="AI request log" desc="Your AI requests (AI governance sees everyone's): tools used, sources, denials, blocked attempts, cost and latency. Personal details in prompts are masked. Rate an answer to improve it."
  extra={(d) => <Card title="Answer"><p className="small" style={{ whiteSpace: 'pre-wrap' }}>{d.answer || '—'}</p>{d.sources?.length > 0 && <Note>Sources: {d.sources.join(', ')}</Note>}<Note>Provider: {d.provider}</Note></Card>} />;

export function Usage() {
  const [days, setDays] = useState(30);
  const q = useR('usage', { days });
  return <>{T('Usage & cost', 'AI requests, cost against budget, blocked and denied requests, and feedback.',
    <select className="field__input" aria-label="Days" value={days} onChange={(e) => setDays(Number(e.target.value))} style={{ width: 'auto' }}>{[7, 30, 90].map((n) => <option key={n} value={n}>Last {n} days</option>)}</select>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Requests', value: fmtNumber(d.requests) }, { label: 'Cost', value: money(d.cost, 'INR') }, { label: 'This month', value: money(d.monthSpend, 'INR'), hint: `Budget ${money(d.budget, 'INR')}` },
        { label: 'Blocked', value: d.blocked }, { label: 'Denied (no access)', value: d.denied }, { label: 'Avg latency', value: `${d.avgLatencyMs} ms` }] as any} />
      <div className="grid grid--2">
        <Card title="By type" flush><DataTable rows={d.byKind} empty="No requests" columns={[{ key: 'k', label: 'Type', render: (r: any) => humanize(r.kind) }, { key: 'n', label: 'Requests', render: (r: any) => r.n }, { key: 'c', label: 'Cost', render: (r: any) => money(r.cost, 'INR') }]} /></Card>
        {d.byUser && <Card title="By person" flush><DataTable rows={d.byUser} empty="No requests" columns={[{ key: 'u', label: 'Person', render: (r: any) => r.user }, { key: 'n', label: 'Requests', render: (r: any) => r.n }]} /></Card>}
        <Card title="Feedback"><dl className="kv">{Object.entries(d.feedback).map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></div>)}</dl></Card>
      </div></div>; }}</Load></>;
}

export function Settings() {
  const q = useR('settings');
  const [edit, setEdit] = useState(false);
  const jobs = useAction(() => api.post('jobs', {}), [K], 'Jobs finished');
  return <>{T('AI & automation settings', 'Switches, limits, budget, retention and prompt redaction. Changes are audited.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="Settings" actions={<Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>}><dl className="kv">
        <dt>Click AI</dt><dd>{d.aiEnabled ? 'On' : 'Off'}</dd><dt>Automation</dt><dd>{d.automationEnabled ? 'On' : 'Off'}</dd>
        <dt>Automation runs / hour (organization)</dt><dd>{d.maxRunsPerHour}</dd><dt>Max chain depth</dt><dd>{d.maxChainDepth}</dd>
        <dt>Monthly AI budget</dt><dd>{money(d.monthlyBudget, 'INR')}</dd><dt>AI requests / person / hour</dt><dd>{d.assistantRatePerHour}</dd>
        <dt>Mask personal details in prompts</dt><dd>{d.redactPrompts ? 'Yes' : 'No'}</dd><dt>Keep request text</dt><dd>{d.requestRetentionDays} days</dd>
        <dt>Disabled tools</dt><dd>{(d.disabledTools ?? []).join(', ') || 'None'}</dd></dl></Card>
      <Card title="Scheduled jobs"><p className="small">Due automations, exception escalation, recommendation expiry, automation suggestions and retention run every 15 minutes as the automation service.</p>
        <Button variant="outline" loading={jobs.isPending} onClick={() => jobs.mutate(undefined as any)}>Run jobs now</Button>{jobs.error && <Alert tone="error">{errMsg(jobs.error)}</Alert>}</Card>
      {edit && <FormDialog title="AI & automation settings" wide onClose={() => setEdit(false)} initial={{ ai_enabled: d.aiEnabled, automation_enabled: d.automationEnabled, max_runs_per_hour: d.maxRunsPerHour,
        max_chain_depth: d.maxChainDepth, monthly_budget: d.monthlyBudget, assistant_rate_per_hour: d.assistantRatePerHour, redact_prompts: d.redactPrompts, request_retention_days: d.requestRetentionDays,
        disabled_tools: d.disabledTools ?? [] }}
        fields={[{ name: 'ai_enabled', label: 'Click AI on', type: 'checkbox' }, { name: 'automation_enabled', label: 'Automation on', type: 'checkbox' },
          { name: 'max_runs_per_hour', label: 'Automation runs / hour', type: 'number', half: true }, { name: 'max_chain_depth', label: 'Max chain depth', type: 'number', half: true },
          { name: 'monthly_budget', label: 'Monthly budget (INR)', type: 'number', half: true }, { name: 'assistant_rate_per_hour', label: 'Requests / person / hour', type: 'number', half: true },
          { name: 'request_retention_days', label: 'Keep request text (days)', type: 'number', half: true }, { name: 'redact_prompts', label: 'Mask personal details in prompts', type: 'checkbox' },
          { name: 'disabled_tools', label: 'Disabled tools', type: 'multiselect', options: d.tools.map((t: any) => ({ value: t.key, label: t.label })) }]}
        onSubmit={(v) => api.patch('settings', v)} onDone={() => void q.refetch()} />}
    </div>; }}</Load></>;
}
