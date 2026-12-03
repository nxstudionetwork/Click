/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 14 — Projects & Work Management: command center, my work, projects and the project workspace, RAID, change control,
 * strategy and portfolio, capacity, time, benefits and settings. Every list and form comes from the API's registers. */
import { useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { prjApi } from '../../lib/api';
import { fmtDate, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Register, regTone } from '../../components/Register';
import { Alert, Card, LoadingRows, QueryError, Status, Tabs } from '../../components/ui';

const api = prjApi;
const K = ['os', 'projects'];
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Projects" root="/projects" title={title} desc={desc} actions={actions} />;
function useP<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} onRetry={() => void q.refetch()} />;
  return <>{children()}</>;
}
const camel = (x: string) => x.replace(/_([a-z0-9])/g, (_: string, c: string) => c.toUpperCase());
const rag = (h?: string | null) => (h ? <Status value={h === 'green' ? 'approved' : h === 'red' ? 'rejected' : 'pending'} label={humanize(h)} /> : <span className="muted">—</span>);
function TabBar<V extends string>({ items, initial }: { items: { value: V; label: string }[]; initial: V }) {
  const [p, setP] = useSearchParams();
  const v = (p.get('tab') as V) || initial;
  return { v, bar: <Tabs value={v} onChange={(x) => setP({ tab: x })} items={items} /> };
}

export function PrjLayout() { return <ModuleShell api={api} label="Projects" root="/projects" icon="target" />; }

function TaskTable({ rows, empty }: { rows: any[]; empty: string }) {
  return <DataTable rows={rows} empty={empty} columns={[
    { key: 't', label: 'Work', render: (t: any) => <><Link to={`/projects/p/${t.projectId}?task=${t.id}`}><strong>{t.title}</strong></Link><div className="xs muted mono">{t.number} · {t.project}</div></> },
    { key: 'k', label: 'Type', render: (t: any) => t.kindLabel }, { key: 'a', label: 'Assignee', render: (t: any) => t.assignee ?? '—' },
    { key: 'd', label: 'Due', render: (t: any) => <span className={t.overdue ? 'text-danger' : ''}>{t.dueOn ? fmtDate(t.dueOn) : '—'}</span> },
    { key: 's', label: 'Status', render: (t: any) => <Status value={regTone(t.status)} label={t.statusLabel} /> }]} />;
}
function ProjectTable({ rows }: { rows: any[] }) {
  return <DataTable rows={rows} empty="No projects" columns={[
    { key: 'p', label: 'Project', render: (p: any) => <><Link to={`/projects/p/${p.id}`}><strong>{p.title}</strong></Link><div className="xs muted mono">{p.number}{p.confidential ? ' · confidential' : ''}</div></> },
    { key: 'm', label: 'Manager', render: (p: any) => p.manager ?? '—' }, { key: 'e', label: 'End', render: (p: any) => (p.endsOn ? fmtDate(p.endsOn) : '—') },
    { key: 'g', label: 'Progress', num: true, render: (p: any) => (p.progress === null || p.progress === undefined ? '—' : `${p.progress}%`) },
    { key: 'h', label: 'Health (system / manager)', render: (p: any) => <div className="row">{rag(p.health)}{p.managerHealth && rag(p.managerHealth)}</div> },
    { key: 's', label: 'Status', render: (p: any) => <Status value={regTone(p.status)} label={p.statusLabel} /> }]} />;
}

export function PrjHome() {
  const q = useP('home');
  return <>{T('Projects command center', 'Active projects, what is late or at risk, and what needs a decision. Health is calculated from live records; the manager’s own view is shown next to it.')}
    <Load q={q}>{() => { const d = q.data; const c = d.counts; return <div className="stack">
      <Kpis items={[{ label: 'Active projects', value: c.active, to: '/projects/list' }, { label: 'At risk / blocked', value: c.atRisk, tone: c.atRisk ? 'alert' : undefined },
        { label: 'Awaiting approval', value: c.pendingApproval }, { label: 'My open work', value: c.myOpen, to: '/projects/my-work' },
        { label: 'My overdue', value: c.myOverdue, tone: c.myOverdue ? 'alert' : undefined }, { label: 'Overdue tasks', value: c.overdueTasks }]} />
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone === 'danger' ? 'error' : a.tone}><Link to={a.link}>{a.label}</Link></Alert>)}</Card>}
      <Card title="Active projects" flush><ProjectTable rows={d.projects} /></Card>
      <div className="grid grid--2"><Card title="My work" flush><TaskTable rows={d.myTasks} empty="Nothing assigned to you" /></Card>
        <Card title="Milestones (next 3 weeks)" flush><TaskTable rows={d.milestones} empty="No milestones due" /></Card></div></div>; }}</Load></>;
}

export function MyWork() {
  const q = useP('my-work');
  return <>{T('My work', 'Everything assigned to you across projects, deliverables waiting for your review, and your time this week.', <Link className="btn btn--outline" to="/projects/time">Log time</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Overdue', value: d.overdue.length, tone: d.overdue.length ? 'alert' : undefined }, { label: 'Due today', value: d.today.length },
        { label: 'Blocked', value: d.blocked.length }, { label: 'Reviews for me', value: d.reviews.length }, { label: 'Hours this week', value: String(d.hoursThisWeek) }]} />
      {d.overdue.length > 0 && <Card title="Overdue" flush><TaskTable rows={d.overdue} empty="" /></Card>}
      <Card title="Today" flush><TaskTable rows={d.today} empty="Nothing due today" /></Card>
      <Card title="Deliverables to review" flush><TaskTable rows={d.reviews} empty="No reviews waiting" /></Card>
      <Card title="Upcoming" flush><TaskTable rows={d.upcoming} empty="Nothing upcoming" /></Card>
      <Card title="My projects" flush><ProjectTable rows={d.projects} /></Card></div>; }}</Load></>;
}

function FromTemplate({ onClose }: { onClose: () => void }) {
  const t = useP('r/templates', { page: 1 });
  const nav = useNavigate();
  return <FormDialog title="New project from a template" onClose={onClose}
    intro={<p className="small muted">Creates the project as a draft with phases, tasks and standard risks. You still complete and submit the proposal.</p>}
    fields={[{ name: 'template', label: 'Template', type: 'select', required: true, options: (t.data?.results ?? []).map((x: any) => ({ value: x.id, label: x.title })) },
      { name: 'title', label: 'Project name', required: true }, { name: 'starts_on', label: 'Start', type: 'date', required: true }]}
    onSubmit={(v: any) => api.post(`templates/${v.template}/use`, { title: v.title, startsOn: v.startsOn ?? v.starts_on })} onDone={(r: any) => nav(`/projects/p/${r.id}`)} />;
}

export function ProjectList() {
  const [tpl, setTpl] = useState(false);
  return <>{T('Projects', 'Every project names a sponsor, manager, objective, scope, budget model, timeline and success criteria before it can be approved.')}
    <Register api={api} kind="projects" title="" qk={K} actions={<Button variant="outline" onClick={() => setTpl(true)}>From template</Button>}
      renderExtra={(d) => <Link className="btn btn--outline btn--sm" to={`/projects/p/${d.id}`}>Open project workspace</Link>} />
    {tpl && <FromTemplate onClose={() => setTpl(false)} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function ProjectWorkspace() {
  const { id } = useParams();
  const q = useP(`p/${id}`);
  const tabs = TabBar({ initial: 'overview', items: [{ value: 'overview', label: 'Overview' }, { value: 'plan', label: 'Plan' }, { value: 'raid', label: 'RAID' },
    { value: 'changes', label: 'Changes' }, { value: 'team', label: 'Team' }, { value: 'reports', label: 'Reports' }, { value: 'gates', label: 'Gates & closure' }] as const });
  const act = useAction((v: { action: string; body?: any }) => api.post(`p/${id}/${v.action}`, v.body ?? {}), [K], 'Done');
  const [cancel, setCancel] = useState(false);
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data; const p = d.project; const base = { project_id: id };
  return <>{T(p.title, <>{p.number} · {p.type} · {p.statusLabel}{p.program ? ` · ${p.program}` : ''}</>, d.canManage && <div className="row">
    {['draft', 'proposed'].includes(p.status) && <Button onClick={() => act.mutate({ action: 'submit' })} loading={act.isPending}>Send for approval</Button>}
    {p.status === 'completed' && <Button onClick={() => act.mutate({ action: 'closure' })} loading={act.isPending}>Request closure</Button>}
    {['planned', 'active', 'at_risk', 'blocked', 'on_hold'].includes(p.status) && <Button variant="outline" onClick={() => setCancel(true)}>Request cancellation</Button>}
    <Button variant="ghost" onClick={() => act.mutate({ action: 'recalculate' })}>Recalculate health</Button></div>)}
    {act.error && <Alert tone="error">{(act.error as any)?.message ?? 'That didn’t work.'}</Alert>}
    {d.proposalGaps?.length > 0 && <Alert tone="warning">Before approval: {d.proposalGaps.join(', ')}.</Alert>}
    {d.external && <Alert>You’re an external collaborator: you see the tasks shared with you.</Alert>}
    {!d.external && tabs.bar}
    {(d.external || tabs.v === 'overview') && <Overview d={d} />}
    {!d.external && tabs.v === 'plan' && <Plan d={d} id={id!} />}
    {!d.external && tabs.v === 'raid' && <div className="stack">{(['risks', 'issues', 'decisions', 'assumptions', 'requirements'] as const).map((k) =>
      <Register key={k} api={api} kind={k} title={humanize(k)} base={base} qk={K} />)}</div>}
    {!d.external && tabs.v === 'changes' && <Register api={api} kind="changes" title="Change requests" base={base} qk={K} />}
    {!d.external && tabs.v === 'team' && <div className="stack"><Register api={api} kind="members" title="Team" base={base} qk={K} />
      <Register api={api} kind="resources" title="Resource requests" base={base} qk={K} /><Register api={api} kind="meetings" title="Meetings" base={base} qk={K} /></div>}
    {!d.external && tabs.v === 'reports' && <div className="stack"><Register api={api} kind="reports" title="Status reports" base={base} qk={K}
      renderExtra={(r) => r.extra?.computed && <Card title="System-calculated health at submission"><HealthGrid h={r.extra.computed} /></Card>} />
      <Register api={api} kind="benefits" title="Benefits" base={base} qk={K} /><Register api={api} kind="lessons" title="Lessons learned" base={base} qk={K} /></div>}
    {!d.external && tabs.v === 'gates' && <Gates d={d} id={id!} />}
    {cancel && <FormDialog title="Request cancellation" fields={[{ name: 'reason', label: 'Reason', type: 'textarea', required: true }]} onClose={() => setCancel(false)}
      onSubmit={(v: any) => api.post(`p/${id}/cancel`, v)} onDone={() => void q.refetch()} />}</>;
}

function HealthGrid({ h }: { h: any }) {
  return <dl className="kv">{['overall', 'schedule', 'budget', 'scope', 'resources', 'risk'].map((k) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt>
    <dd>{rag(h[k])} <span className="xs muted">{h.reasons?.[k] ?? ''}</span></dd></div>)}</dl>;
}

function Overview({ d }: { d: any }) {
  const p = d.project;
  return <div className="stack">
    <Kpis items={[{ label: 'Progress', value: d.progress.pct === null || d.progress.pct === undefined ? '—' : `${d.progress.pct}%`, hint: d.progress.basis },
      { label: 'Planned end', value: p.endsOn ? fmtDate(p.endsOn) : '—' }, { label: 'Stage gate', value: d.stageGate ?? '—' },
      ...(p.budget ? [{ label: 'Approved budget', value: money(p.budget.approved) }, { label: 'Forecast', value: money(p.budget.forecast) }] : [])]} />
    {d.progress.note && <p className="xs muted">{d.progress.note}</p>}
    <div className="grid grid--2">
      <Card title="Charter"><dl className="kv"><dt>Objective</dt><dd>{d.objective || '—'}</dd><dt>Problem</dt><dd>{d.problem || '—'}</dd>
        <dt>In scope</dt><dd>{(d.scopeIn ?? []).join(', ') || '—'}</dd><dt>Out of scope</dt><dd>{(d.scopeOut ?? []).join(', ') || '—'}</dd>
        <dt>Success criteria</dt><dd>{(d.successCriteria ?? []).join('; ') || '—'}</dd><dt>Sponsor</dt><dd>{p.sponsor ?? '—'}</dd><dt>Manager</dt><dd>{p.manager ?? '—'}</dd></dl></Card>
      {d.health && <Card title="Health">{d.health.assessed && <p className="small">Manager’s assessment: {rag(d.health.assessed)} {d.health.assessedNote}</p>}<HealthGrid h={d.health} /></Card>}</div>
    {d.financials && <Card title="Financials (Finance actuals)"><dl className="kv"><dt>Actual cost</dt><dd>{money(d.financials.actual)}</dd>
      <dt>Cost center</dt><dd>{d.financials.costCenter ?? 'Not linked — actuals unavailable'}</dd>
      {d.financials.evm?.available ? <><dt>CPI / SPI</dt><dd>{d.financials.evm.cpi ?? '—'} / {d.financials.evm.spi ?? '—'}</dd></> : <><dt>Earned value</dt><dd className="muted">{d.financials.evm?.reason ?? 'Not enough data'}</dd></>}</dl></Card>}
    {d.related && Object.keys(d.related).length > 0 && <Card title="Related work in other modules">
      {(d.related.purchaseRequests ?? []).map((r: any) => <div key={r.number} className="small">Purchase request {r.number} · {r.title} · {r.status}</div>)}
      {(d.related.operationsWork ?? []).map((r: any) => <div key={r.number} className="small">Operations {r.number} · {r.title} · {r.status}</div>)}
      {!(d.related.purchaseRequests?.length || d.related.operationsWork?.length) && <p className="small muted">Nothing linked yet.</p>}</Card>}
    <Card title={d.external ? 'Shared tasks' : 'Open work'} flush><TaskTable rows={d.tasks.filter((t: any) => !['completed', 'cancelled'].includes(t.status) && !['phase', 'workstream'].includes(t.kind))} empty="No open work" /></Card>
  </div>;
}

function Plan({ d, id }: { d: any; id: string }) {
  const [dep, setDep] = useState(false);
  const cp = d.criticalPath;
  const crit = new Set<string>((cp?.critical ?? []).map(String));
  const work = d.tasks.filter((t: any) => !['phase', 'workstream'].includes(t.kind));
  return <div className="stack">
    {cp?.error && <Alert tone="error">{cp.error}</Alert>}
    {cp?.note && <p className="small muted">{cp.note}</p>}
    <Register api={api} kind="tasks" title="Work breakdown" base={{ project_id: id }} qk={K}
      actions={<Button variant="outline" onClick={() => setDep(true)}>Add dependency</Button>}
      renderExtra={(t) => <DeliverableActions t={t} />} />
    <Card title="Timeline" flush><DataTable rows={work} empty="No dated work" columns={[
      { key: 't', label: 'Work', render: (t: any) => <><strong>{t.title}</strong>{crit.has(t.id) && <span className="badge badge--danger" style={{ marginLeft: 6 }}>critical</span>}<div className="xs muted mono">{t.number}</div></> },
      { key: 's', label: 'Start', render: (t: any) => (t.startsOn ? fmtDate(t.startsOn) : '—') }, { key: 'd', label: 'Due', render: (t: any) => (t.dueOn ? fmtDate(t.dueOn) : '—') },
      { key: 'b', label: 'Baseline due', render: (t: any) => (t.baselineDue ? fmtDate(t.baselineDue) : t.inBaseline ? '—' : <span className="xs muted">added after baseline</span>) },
      { key: 'p', label: 'Progress', num: true, render: (t: any) => `${t.progress}%` }]} /></Card>
    <Card title="Dependencies" flush><DataTable rows={d.dependencies} empty="No dependencies" columns={[
      { key: 'a', label: 'Predecessor', render: (x: any) => x.from }, { key: 'k', label: 'Type', render: (x: any) => x.kind.toUpperCase() + (x.lagDays ? ` +${x.lagDays}d` : '') },
      { key: 'b', label: 'Successor', render: (x: any) => x.to }]} /></Card>
    {dep && <FormDialog title="Add dependency" onClose={() => setDep(false)} fields={[
      { name: 'predecessor_id', label: 'This must happen first', type: 'select', required: true, options: work.map((t: any) => ({ value: t.id, label: `${t.number} ${t.title}` })) },
      { name: 'successor_id', label: 'Before this', type: 'select', required: true, options: work.map((t: any) => ({ value: t.id, label: `${t.number} ${t.title}` })) },
      { name: 'kind', label: 'Type', type: 'select', options: [['fs', 'Finish → start'], ['ss', 'Start → start'], ['ff', 'Finish → finish'], ['sf', 'Start → finish']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'lag_days', label: 'Lag (days)', type: 'number' }]} initial={{ kind: 'fs' }} onSubmit={(v) => api.post(`p/${id}/dependency`, v)} onDone={() => undefined} />}
  </div>;
}

function DeliverableActions({ t }: { t: any }) {
  const act = useAction((v: { a: string; body?: any }) => api.post(`tasks/${t.id}/${v.a}`, v.body ?? {}), [K], 'Updated');
  const [crit, setCrit] = useState(false);
  const kind = t.values?.kind;
  if (kind !== 'deliverable') return null;
  const criteria: string[] = t.values?.acceptanceCriteria ?? [];
  return <Card title="Deliverable acceptance"><p className="small muted">The producer submits; someone else reviews each criterion and accepts.</p>
    <div className="row row--wrap">{['submit', 'start_review', 'request_changes', 'accept'].map((a) => <Button key={a} size="sm" variant="outline" loading={act.isPending}
      onClick={() => act.mutate({ a, body: a === 'request_changes' ? { reason: 'See comments' } : {} })}>{humanize(a)}</Button>)}
      <Button size="sm" onClick={() => setCrit(true)}>Approve against criteria</Button></div>
    {act.error && <Alert tone="error">{(act.error as any)?.message ?? 'Not allowed.'}</Alert>}
    {crit && <FormDialog title="Criteria met" onClose={() => setCrit(false)} fields={criteria.map((c, i) => ({ name: `c${i}`, label: c, type: 'checkbox' as const }))}
      onSubmit={(v: any) => api.post(`tasks/${t.id}/approve`, { criteria: Object.fromEntries(criteria.map((_, i) => [String(i), !!v[`c${i}`]])) })} onDone={() => undefined} />}</Card>;
}

function Gates({ d, id }: { d: any; id: string }) {
  const [g, setG] = useState<any>(null);
  const act = useAction((v: { action: string; body?: any }) => api.post(`p/${id}/${v.action}`, v.body ?? {}), [K], 'Saved');
  return <div className="stack">
    <Card title="Stage gates" flush><DataTable rows={d.gates} empty="Gates are created when the proposal is approved" columns={[
      { key: 'n', label: 'Gate', render: (x: any) => <><strong>{x.sequence}. {x.name}</strong><div className="xs muted">{x.requirements.filter((r: any) => r.done).length}/{x.requirements.length} done</div></> },
      { key: 's', label: 'Status', render: (x: any) => <Status value={regTone(x.status)} label={humanize(x.status)} /> },
      { key: 'a', label: '', render: (x: any) => d.canManage && ['pending', 'rejected'].includes(x.status) && <Button size="sm" variant="outline" onClick={() => setG(x)}>Update</Button> }]} /></Card>
    {d.closure && <Card title="Closure checklist" flush><DataTable rows={d.closure.map((c: any) => ({ ...c, id: c.key }))} columns={[
      { key: 'l', label: 'Item', render: (c: any) => <>{c.label}{c.why && <div className="xs muted">{c.why}</div>}</> },
      { key: 's', label: '', render: (c: any) => <Status value={c.ok ? 'approved' : 'pending'} label={c.ok ? 'Done' : 'Open'} /> },
      { key: 'a', label: '', render: (c: any) => !c.automatic && d.canManage && !c.ok && <Button size="sm" variant="ghost" onClick={() => act.mutate({ action: 'closure-item', body: { key: c.key, done: true, note: 'Confirmed' } })}>Confirm</Button> }]} /></Card>}
    {d.canManage && <Card title="Operational handover"><Button size="sm" variant="outline" onClick={() => setG({ handover: true })}>Record handover</Button></Card>}
    {g && !g.handover && <FormDialog title={`Gate ${g.sequence}: ${g.name}`} wide onClose={() => setG(null)}
      intro={<p className="small muted">Each required item needs to be done with evidence (document number, link or note). Submitting sends the gate for approval.</p>}
      fields={[...g.requirements.flatMap((r: any) => [{ name: `d_${r.key}`, label: r.label, type: 'checkbox' as const, half: true }, { name: `e_${r.key}`, label: 'Evidence', half: true }]),
        { name: 'submit', label: 'Submit for gate approval', type: 'checkbox' }]}
      initial={Object.fromEntries(g.requirements.flatMap((r: any) => [[`d_${r.key}`, r.done], [`e_${r.key}`, r.evidence]]))}
      onSubmit={(v: any) => api.post(`p/${id}/gate`, { gateId: g.id, submit: !!v.submit, items: Object.fromEntries(g.requirements.map((r: any) => [r.key, {
        done: !!(v[`d_${r.key}`] ?? v[camel(`d_${r.key}`)]), evidence: v[`e_${r.key}`] ?? v[camel(`e_${r.key}`)] ?? '' }])) })}
      onDone={() => undefined} />}
    {g?.handover && <FormDialog title="Operational handover" onClose={() => setG(null)} fields={['team', 'owner', 'transfer_on', 'support', 'documents', 'training', 'kpis'].map((k) =>
      ({ name: k, label: humanize(k), type: k === 'transfer_on' ? 'date' as const : 'text' as const, half: true }))} onSubmit={(v) => api.post(`p/${id}/handover`, v)} onDone={() => undefined} />}
  </div>;
}

// ---------------------------------------------------------------------------------------------------------------------
export const Tasks = () => <>{T('Work items', 'Tasks, deliverables and milestones across the projects you can see. Dependencies block completion; deliverables are accepted by someone other than the producer.')}
  <Register api={api} kind="tasks" title="" qk={K} /></>;

export function Raid() {
  const t = TabBar({ initial: 'risks', items: [{ value: 'risks', label: 'Risks' }, { value: 'issues', label: 'Issues' }, { value: 'decisions', label: 'Decisions' },
    { value: 'assumptions', label: 'Assumptions & constraints' }, { value: 'requirements', label: 'Requirements' }] as const });
  return <>{T('Risks, issues & decisions', 'A risk may happen; an issue has happened. Risks scored 15+ are escalated to the sponsor. A risk that occurs becomes a linked issue.')}
    {t.bar}<Register key={t.v} api={api} kind={t.v} title="" qk={K} /></>;
}
export const Changes = () => <>{T('Change requests', 'Scope, schedule and budget change only through an assessed, approved change request — then the baseline is versioned.')}
  <Register api={api} kind="changes" title="" qk={K} /></>;

export function Strategy() {
  const t = TabBar({ initial: 'objectives', items: [{ value: 'objectives', label: 'Objectives' }, { value: 'initiatives', label: 'Initiatives' },
    { value: 'portfolios', label: 'Portfolios' }, { value: 'programs', label: 'Programs' }] as const });
  return <>{T('Objectives & programs', 'Strategy to delivery: objectives → initiatives → portfolios and programs → projects.')}{t.bar}<Register key={t.v} api={api} kind={t.v} title="" qk={K} /></>;
}

export function Portfolio() {
  const q = useP('portfolio');
  return <>{T('Portfolio', 'Value (prioritization score) against health, by portfolio. Scores suggest; an authorized person sets priority.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Green', value: d.health.green, tone: 'good' }, { label: 'Amber', value: d.health.amber }, { label: 'Red', value: d.health.red, tone: d.health.red ? 'alert' : undefined },
        ...(d.budget ? [{ label: 'Approved budget (active)', value: money(d.budget.approved) }, { label: 'Forecast (active)', value: money(d.budget.forecast) }] : [])]} />
      <Card title="Prioritization matrix" flush><DataTable rows={[...d.matrix].sort((a: any, b: any) => Number(b.value ?? 0) - Number(a.value ?? 0))} columns={[
        { key: 'p', label: 'Project', render: (x: any) => <Link to={`/projects/p/${x.id}`}>{x.number} · {x.title}</Link> },
        { key: 'v', label: 'Value score', num: true, render: (x: any) => x.value ?? '—' }, { key: 'h', label: 'Health', render: (x: any) => rag(x.health) }]} /></Card>
      <Card title="By portfolio" flush><DataTable rows={d.byPortfolio.map((r: any, i: number) => ({ ...r, id: String(i) }))} columns={[
        { key: 'p', label: 'Portfolio', render: (r: any) => r.portfolioTitle ?? 'Unassigned' }, { key: 'n', label: 'Projects', num: true, render: (r: any) => r.n }]} /></Card>
      <Card title="All projects" flush><ProjectTable rows={d.projects} /></Card></div>; }}</Load></>;
}

export function Capacity() {
  const [skill, setSkill] = useState('');
  const [weeks, setWeeks] = useState(2);
  const q = useP('capacity', { weeks, skill: skill || undefined });
  return <>{T('Capacity & skills', 'Assigned hours against capacity, with approved HR leave taken into account. Planning data, not attendance.')}
    <Card><div className="row row--wrap"><label className="small">Weeks <select className="field__input" value={weeks} onChange={(e) => setWeeks(Number(e.target.value))}>{[1, 2, 4, 8].map((w) => <option key={w}>{w}</option>)}</select></label>
      <div className="search-input"><Icon name="search" size={16} /><input value={skill} onChange={(e) => setSkill(e.target.value)} placeholder="Find people by skill" aria-label="Skill" /></div></div></Card>
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="Over-allocated" flush><DataTable rows={d.load.map((r: any) => ({ ...r, id: r.userId }))} empty="No one is over-allocated" columns={[
        { key: 'n', label: 'Person', render: (r: any) => r.name }, { key: 'a', label: 'Assigned (h)', num: true, render: (r: any) => r.assignedHours },
        { key: 'v', label: 'Available (h)', num: true, render: (r: any) => r.availableHours }, { key: 'p', label: 'Allocation', num: true, render: (r: any) => `${r.allocationPct}%` }]} /></Card>
      {skill && <Card title={`People with “${skill}”`} flush><DataTable rows={d.skills.map((r: any) => ({ ...r, id: r.userId }))} empty="No match in HR skills" columns={[
        { key: 'n', label: 'Person', render: (r: any) => r.name }, { key: 's', label: 'Skill', render: (r: any) => `${r.skill} (${humanize(String(r.proficiency))})` },
        { key: 'l', label: 'Current load', render: (r: any) => (r.overallocated ? 'Over-allocated' : 'Available') }]} /></Card>}
      <p className="xs muted">{d.note}</p>
      <Register api={api} kind="resources" title="Resource requests" qk={K} /></div>; }}</Load></>;
}

export function Time() {
  const t = TabBar({ initial: 'mine', items: [{ value: 'mine', label: 'Time' }, { value: 'approve', label: 'To approve' }] as const });
  return <>{T('Project time', 'Log time on projects you are a member of. Someone else approves it. This is project cost and capacity data — HR and Finance remain responsible for pay.')}
    {t.bar}<Register key={t.v} api={api} kind="timesheets" title="" qk={K} base={t.v === 'approve' ? { status: 'submitted' } : {}} /></>;
}

export function Benefits() {
  const t = TabBar({ initial: 'benefits', items: [{ value: 'benefits', label: 'Benefits' }, { value: 'lessons', label: 'Lessons learned' }] as const });
  return <>{T('Benefits & lessons', 'Benefits are measured after delivery and confirmed by the benefits owner. Lessons are searchable across projects.')}
    {t.bar}<Register key={t.v} api={api} kind={t.v} title="" qk={K} /></>;
}

export function Settings() {
  const q = useP('settings');
  const [edit, setEdit] = useState(false);
  return <>{T('Templates & settings', 'Scoring weights, health thresholds, the Finance review threshold for proposals, and automation. Changes are audited.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card title="Settings" actions={d.canConfigure && <Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>}><dl className="kv">
        <dt>Finance review from</dt><dd>{money(d.financeReviewAmount)}</dd><dt>Budget amber / red</dt><dd>{d.budgetAmberPct}% / {d.budgetRedPct}%</dd>
        <dt>Schedule amber / red</dt><dd>{d.scheduleAmberDays} / {d.scheduleRedDays} days</dd><dt>Capacity per week</dt><dd>{d.capacityHoursPerWeek} h</dd>
        <dt>Stage gates required</dt><dd>{d.requireGates ? 'Yes' : 'No'}</dd>
        <dt>Scoring weights</dt><dd>{Object.entries(d.scoringWeights ?? {}).map(([k, v]) => `${d.criteria[k] ?? humanize(k)} ${v}`).join(' · ')}</dd>
        <dt>Automations</dt><dd>{Object.entries(d.automations ?? {}).filter(([, v]) => v).map(([k]) => humanize(k)).join(', ') || 'None'}</dd></dl></Card>
      <Card title="Stage gates" flush><DataTable rows={d.gates.map((g: any) => ({ ...g, id: String(g.sequence) }))} columns={[
        { key: 'n', label: 'Gate', render: (g: any) => `${g.sequence}. ${g.name}` }, { key: 'r', label: 'Requires', render: (g: any) => <span className="xs">{g.requirements.join('; ')}</span> }]} /></Card>
      <Register api={api} kind="templates" title="Project templates" qk={K} />
      {edit && <FormDialog title="Project settings" onClose={() => setEdit(false)} initial={{ finance_review_amount: d.financeReviewAmount, budget_amber_pct: d.budgetAmberPct,
        budget_red_pct: d.budgetRedPct, schedule_amber_days: d.scheduleAmberDays, schedule_red_days: d.scheduleRedDays, capacity_hours_per_week: d.capacityHoursPerWeek, require_gates: d.requireGates }}
        fields={[{ name: 'finance_review_amount', label: 'Finance review from (₹)', type: 'number', half: true }, { name: 'capacity_hours_per_week', label: 'Capacity h / week', type: 'number', half: true },
          { name: 'budget_amber_pct', label: 'Budget amber %', type: 'number', half: true }, { name: 'budget_red_pct', label: 'Budget red %', type: 'number', half: true },
          { name: 'schedule_amber_days', label: 'Schedule amber (days)', type: 'number', half: true }, { name: 'schedule_red_days', label: 'Schedule red (days)', type: 'number', half: true },
          { name: 'require_gates', label: 'Stage gates required', type: 'checkbox' }]} onSubmit={(v) => api.patch('settings', v)} onDone={() => void q.refetch()} />}</div>; }}</Load></>;
}
