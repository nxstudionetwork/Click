/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 18 — Analytics & BI: the command center, executive overview, Click financials (GTV ≠ Click revenue ≠ commission ≠
 * partner earnings), the KPI center with governed definitions, versions, lineage and impact, dashboards and reports that are
 * calculated for each reader, schedules, the self-service explorer and Ask Data, forecasts and scenarios, insights and the
 * decision log, the data catalog, quality, freshness and reconciliation, alerts, workspaces and settings.
 * Every number comes from the one semantic layer with the reader's own access; nothing here computes its own formula. */
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button } from '@click/ui';
import { biApi } from '../../lib/api';
import { fmtDate, fmtDateTime, fmtNumber, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Sparkline } from '../../components/home/renderers';
import { Alert, Card, LoadingRows, QueryError, Status } from '../../components/ui';

const api = biApi;
const K = ['os', 'analytics'];
const ROOT = '/analytics';
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Analytics" root={ROOT} title={title} desc={desc} actions={actions} />;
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
const PERIODS = [['today', 'Today'], ['this_week', 'This week'], ['last_week', 'Last week'], ['this_month', 'This month'], ['last_month', 'Last month'],
  ['last_30_days', 'Last 30 days'], ['quarter', 'This quarter'], ['year', 'This year']] as const;
function PeriodPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return <select className="field__input" aria-label="Period" value={value} onChange={(e) => onChange(e.target.value)} style={{ width: 'auto' }}>
    {PERIODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>;
}
/** A value formatted by the measure's own format — money is never mixed with counts. */
const fmtVal = (v: any, format?: string, currency?: string) => (v === null || v === undefined || v === '' ? '—'
  : format === 'money' ? money(v, currency || 'INR') : format === 'percent' ? `${v}%` : fmtNumber(v));
const BAND: Record<string, [string, string]> = { on_target: ['approved', 'On target'], below_target: ['pending', 'Below target'], warning: ['pending', 'Warning'],
  critical: ['rejected', 'Critical'] };
const FRESH: Record<string, string> = { live: 'approved', fresh: 'approved', delayed: 'pending', failed: 'rejected', never: 'pending' };

/** A governed KPI card: value, change, target band, sparkline, certification, freshness and the definition one click away. */
function KpiCard({ c, compact }: { c: any; compact?: boolean }) {
  const down = c.goodWhen === 'down';
  const delta = c.deltaPct;
  const good = delta === null || delta === undefined ? null : (delta >= 0) !== down;
  return <div className="card" style={{ padding: 14 }}>
    <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
      <div><div className="small muted">{c.title}</div><strong style={{ fontSize: compact ? '1.1rem' : '1.45rem' }}>{c.error ? '—' : fmtVal(c.value, c.format, c.currency)}</strong>
        {delta !== null && delta !== undefined && <span className={`small ${good ? 'text-success' : 'text-danger'}`} style={{ marginLeft: 8 }}>{delta >= 0 ? '▲' : '▼'} {Math.abs(delta)}%</span>}</div>
      <div className="row" style={{ gap: 4 }}>{c.certified && <Status value="approved" label="Certified" />}{c.band && BAND[c.band] && <Status value={BAND[c.band]![0]} label={BAND[c.band]![1]} />}</div>
    </div>
    {!compact && <Sparkline series={c.series ?? []} down={down} />}
    {c.error && <Alert tone="warning">{c.error}</Alert>}
    <div className="xs muted" style={{ marginTop: 6 }}>
      {c.pointInTime ? 'Right now' : c.period} · {c.source || 'Semantic layer'} · v{c.version}
      {c.target !== null && c.target !== undefined && <> · target {fmtVal(c.target, c.format, c.currency)}</>}
      {c.freshness && <> · <span className={c.freshness.status === 'delayed' || c.freshness.status === 'failed' ? 'text-danger' : ''}>{c.freshness.label}</span></>}
    </div>
    {!compact && <div className="xs" style={{ marginTop: 4 }}><Link to={`${ROOT}/kpis?open=${c.id}`}>Definition & lineage</Link>{c.drill && <> · <Link to={c.drill}>Drill down</Link></>}</div>}
  </div>;
}
const Grid = ({ children }: { children: React.ReactNode }) => <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))', gap: 12 }}>{children}</div>;

export function AnalyticsLayout() { return <ModuleShell api={api} label="Analytics" root={ROOT} icon="chart" />; }

// ---------------------------------------------------------------------------------------------------------------------
// Command center, executive overview and Click financials
// ---------------------------------------------------------------------------------------------------------------------
export function AnalyticsHome() {
  const [period, setPeriod] = useState('last_30_days');
  const q = useR('home', { period });
  return <>{T('Analytics & BI', 'Certified KPIs, alerts, insights and data trust — every figure calculated with your access from one governed definition.',
    <div className="row"><PeriodPicker value={period} onChange={setPeriod} /><Link className="btn btn--outline" to={`${ROOT}/ask`}>Ask Data</Link></div>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone === 'danger' ? 'error' : a.tone}><Link to={a.link}>{a.label}</Link></Alert>)}</Card>}
      {d.kpis && <Card title="Certified KPIs">{d.kpis.length ? <Grid>{d.kpis.map((c: any) => <KpiCard key={c.id} c={c} />)}</Grid> : <p className="muted small">No certified KPIs you can see yet.</p>}
        {d.hidden > 0 && <Note>{d.hidden} certified KPI(s) are outside your access and are not shown.</Note>}</Card>}
      <div className="grid grid--2">
        {d.alerts && <Card title="Triggered alerts" flush><DataTable rows={d.alerts} empty="No alerts triggered" columns={[
          { key: 't', label: 'Alert', render: (a: any) => <Link to={`${ROOT}/alerts?open=${a.id}`}>{a.title}</Link> }, { key: 'k', label: 'KPI', render: (a: any) => a.kpi },
          { key: 'v', label: 'Value', render: (a: any) => a.value }, { key: 's', label: 'Severity', render: (a: any) => humanize(a.severity) }]} /></Card>}
        {d.insights && <Card title="New insights" flush><DataTable rows={d.insights} empty="No open insights" columns={[
          { key: 't', label: 'Insight', render: (i: any) => <><Link to={`${ROOT}/insights?open=${i.id}`}>{i.title}</Link><div className="xs muted">{i.number} · {i.category} · {i.source}</div></> },
          { key: 's', label: 'Severity', render: (i: any) => humanize(i.severity) }]} /></Card>}
        {d.quality && <Card title="Data trust" flush><DataTable rows={d.quality.datasets} empty="No datasets" columns={[
          { key: 't', label: 'Dataset', render: (x: any) => <Link to={`${ROOT}/catalog?open=${x.id}`}>{x.title}</Link> },
          { key: 'q', label: 'Quality', render: (x: any) => (x.score === null ? '—' : `${x.score}`) },
          { key: 'f', label: 'Freshness', render: (x: any) => <Status value={FRESH[x.status] ?? 'pending'} label={x.freshness} /> }]} /></Card>}
        {d.dashboards && <Card title="Dashboards" flush><DataTable rows={d.dashboards} empty="No dashboards shared with you" columns={[
          { key: 't', label: 'Dashboard', render: (x: any) => <Link to={`${ROOT}/dashboards/${x.id}`}>{x.title}</Link> }, { key: 'd', label: 'Domain', render: (x: any) => x.domain },
          { key: 's', label: '', render: (x: any) => (x.status === 'certified' ? <Status value="approved" label="Certified" /> : null) }]} /></Card>}
        {d.governance && <Card title="KPI governance"><dl className="kv">{Object.entries(d.governance).map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></div>)}</dl>
          <Link className="small" to={`${ROOT}/kpis`}>Open the KPI center →</Link></Card>}
      </div></div>; }}</Load></>;
}

function MetricTable({ rows }: { rows: any[] }) {
  return <DataTable rows={rows} empty="No metrics you can see" columns={[
    { key: 'l', label: 'Metric', render: (m: any) => <><strong>{m.label}</strong><div className="xs muted">{m.source}{m.platformWide ? ' · platform-wide' : ''}</div></> },
    { key: 'v', label: 'Value', render: (m: any) => (m.error ? <span className="text-danger small">{m.error}</span> : <strong>{fmtVal(m.value, m.format)}</strong>) },
    { key: 'p', label: 'Previous', render: (m: any) => (m.pointInTime ? 'Right now' : fmtVal(m.previous, m.format)) },
    { key: 'd', label: 'Change', render: (m: any) => (m.deltaPct === null || m.deltaPct === undefined ? '—'
      : <span className={(m.deltaPct >= 0) !== (m.goodWhen === 'down') ? 'text-success' : 'text-danger'}>{m.deltaPct >= 0 ? '+' : ''}{m.deltaPct}%</span>) },
    { key: 's', label: 'Trend', render: (m: any) => <div style={{ width: 120 }}><Sparkline series={m.series ?? []} down={m.goodWhen === 'down'} /></div> },
    { key: 'n', label: 'Basis', render: (m: any) => <span className="xs muted">{m.note || m.description}</span> },
    { key: 'x', label: '', render: (m: any) => (m.drill ? <Link className="small" to={m.drill}>Drill down</Link> : null) }]} />;
}

export function Executive() {
  const [period, setPeriod] = useState('this_month');
  const q = useR('executive', { period });
  return <>{T('Executive overview', 'Every governed measure you can see, grouped by area. Figures you have no access to are left out, never zeroed.', <PeriodPicker value={period} onChange={setPeriod} />)}
    <Load q={q}>{() => <div className="stack">{q.data.groups.map((g: any) => <Card key={g.domain} title={g.label} flush><MetricTable rows={g.metrics} /></Card>)}
      <Note>{q.data.note}</Note></div>}</Load></>;
}

export function Financials() {
  const [period, setPeriod] = useState('this_month');
  const q = useR('financials', { period });
  return <>{T('Click financials', 'Click is a mediator. Gross transaction value, Click revenue, commission, platform fees and partner earnings are different figures — they are never added together.',
    <PeriodPicker value={period} onChange={setPeriod} />)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Grid>{d.metrics.map((m: any) => <div key={m.key} className="card" style={{ padding: 14 }}>
        <div className="small muted">{m.label}</div><strong style={{ fontSize: '1.35rem' }}>{m.error ? '—' : fmtVal(m.value, m.format)}</strong>
        {m.deltaPct !== null && m.deltaPct !== undefined && <span className="small muted" style={{ marginLeft: 8 }}>{m.deltaPct >= 0 ? '+' : ''}{m.deltaPct}%</span>}
        <Sparkline series={m.series ?? []} down={m.goodWhen === 'down'} />
        <p className="xs muted" style={{ marginTop: 6 }}>{d.explanations[m.key] ?? m.note}</p></div>)}</Grid>
      <Alert tone="info">{d.note}</Alert></div>; }}</Load></>;
}

export function Measures() {
  const q = useR('measures');
  return <>{T('Metric definitions', 'The semantic layer: one calculation per business fact, used by Home, dashboards, reports, alerts, forecasts and AI alike.')}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No measures" columns={[
      { key: 'l', label: 'Measure', render: (m: any) => <><strong>{m.label}</strong><div className="xs muted mono">{m.key}</div></> },
      { key: 'd', label: 'Area', render: (m: any) => humanize(m.domain) }, { key: 's', label: 'Source', render: (m: any) => m.source },
      { key: 'f', label: 'Type', render: (m: any) => `${humanize(m.format)}${m.pointInTime ? ' · point in time' : ''}${m.platformWide ? ' · platform-wide' : ' · row-level secured'}` },
      { key: 'p', label: 'Needs', render: (m: any) => <span className="xs mono">{m.permissions.join(' or ')}</span> },
      { key: 'a', label: 'Access', render: (m: any) => (m.visible ? <Status value="approved" label="You can see it" /> : <Status value="pending" label="No access" />) },
      { key: 'k', label: 'Governed KPIs', render: (m: any) => m.kpis.map((k: any) => <div key={k.id}><Link to={`${ROOT}/kpis?open=${k.id}`}>{k.number}</Link> <span className="xs muted">{humanize(k.status)}</span></div>) }]} /></Card>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// KPI center
// ---------------------------------------------------------------------------------------------------------------------
function Lineage({ l }: { l: any }) {
  if (!l?.nodes?.length) return null;
  const order = ['source', 'ingestion', 'transformation', 'dataset', 'semantic', 'metric', 'dashboard', 'report', 'alert', 'forecast', 'ai', 'embedded'];
  const cols = order.map((k) => l.nodes.filter((n: any) => n.kind === k)).filter((c: any[]) => c.length);
  return <div className="row" style={{ alignItems: 'stretch', overflowX: 'auto', gap: 6 }}>{cols.map((c: any[], i: number) => <div key={i} className="row" style={{ gap: 6, alignItems: 'center' }}>
    <div className="stack" style={{ gap: 4, minWidth: 150 }}>{c.map((n: any) => <div key={n.id} className="card" style={{ padding: '6px 8px' }}>
      <div className="xs muted">{humanize(n.kind)}</div><div className="small">{n.link ? <Link to={n.link}>{n.label}</Link> : n.label}</div></div>)}</div>
    {i < cols.length - 1 && <span className="muted" aria-hidden>→</span>}</div>)}</div>;
}
function Impact({ i }: { i: any }) {
  if (!i) return null;
  const rows = [['KPIs', i.kpis?.map((k: any) => k.label)], ['Dashboards', i.dashboards], ['Reports', i.reports], ['Alerts', i.alerts], ['Forecasts', i.forecasts], ['AI', i.ai], ['APIs', i.apis]];
  return <dl className="kv">{rows.map(([k, v]: any) => <div key={k} style={{ display: 'contents' }}><dt>{k}</dt><dd>{v?.length ? v.join(' · ') : '—'}</dd></div>)}</dl>;
}

export function Kpis_() {
  const [revise, setRevise] = useState<string | null>(null);
  return <>{T('KPI center', 'One governed definition per metric. Approved and certified KPIs change only through a new version with a reason, approver and effective date — history is never rewritten.')}
    <Rg api={api} kind="kpis" title="" qk={K} renderExtra={(d, refresh) => <div className="stack">
      {d.value ? <KpiCard c={d.value} /> : <Alert tone="info">You can see the definition but not the values for this KPI.</Alert>}
      <div className="row">{d.canSubmit && <Act label="Submit for approval" variant="primary" run={() => api.post(`kpis/${d.id}/submit`, {})} onDone={refresh} />}
        {d.canRevise && <Button size="sm" variant="outline" onClick={() => setRevise(d.id)}>Start a new version</Button>}
        {d.approval && <span className="small muted">Approval {d.approval.reference} · {humanize(d.approval.status)}</span>}</div>
      <Card title="Definition"><dl className="kv"><dt>Definition</dt><dd>{d.definition?.definition}</dd><dt>Formula</dt><dd>{d.definition?.formula}</dd>
        <dt>Calculation</dt><dd className="mono small">{d.definition?.metric} · {d.definition?.source}</dd><dt>Grain / time basis</dt><dd>{d.definition?.grain || '—'} · {d.definition?.timeBasis}</dd>
        <dt>Owners</dt><dd>Business: {d.definition?.owners?.business ?? '—'} · Data: {d.definition?.owners?.data ?? '—'} · Analytics: {d.definition?.owners?.analytics ?? '—'}</dd>
        <dt>Version</dt><dd>v{d.definition?.version} · effective {fmtDate(d.definition?.effectiveFrom)}</dd>
        {d.definition?.variantOf && <><dt>Variant of</dt><dd>{d.definition.variantOf} — {d.definition.variantPurpose}</dd></>}</dl></Card>
      {d.history?.length > 1 && <Card title="Monthly history (snapshots)"><Sparkline series={d.history.map((h: any) => ({ v: h.value ?? '0' }))} />
        <Note>{d.history.map((h: any) => `${h.period.slice(0, 7)}: ${h.value ?? '—'}`).join(' · ')}</Note></Card>}
      <Card title="Lineage"><Lineage l={d.lineage} /></Card>
      <Card title="Impact of a change"><Impact i={d.impact} /></Card>
      {d.versions?.length > 0 && <Card title="Versions" flush><DataTable rows={d.versions} empty="—" columns={[{ key: 'v', label: 'Version', render: (v: any) => `v${v.version}` },
        { key: 's', label: 'Change', render: (v: any) => <>{v.summary}{v.reason && <div className="xs muted">{v.reason}</div>}</> },
        { key: 'a', label: 'Approved by', render: (v: any) => v.approvedBy ?? '—' }, { key: 'e', label: 'Effective', render: (v: any) => fmtDate(v.effectiveFrom) }]} /></Card>}
      {d.reconciliations?.length > 0 && <Card title="Reconciliation with the source" flush><DataTable rows={d.reconciliations} empty="—" columns={[
        { key: 'p', label: 'Period', render: (r: any) => fmtDate(r.period) }, { key: 's', label: 'Source', render: (r: any) => fmtNumber(r.source) },
        { key: 'a', label: 'Analytics', render: (r: any) => fmtNumber(r.analytics) }, { key: 'st', label: 'Result', render: (r: any) => humanize(r.status) }]} /></Card>}
      <Annotations target="kpi" id={d.id} />
    </div>} />
    {revise && <FormDialog title="Start a new version" onClose={() => setRevise(null)} intro="The current definition is preserved as a version. The new version starts as a draft and needs approval again."
      fields={[{ name: 'reason', label: 'Why is the definition changing?', type: 'textarea', required: true }]}
      onSubmit={(v) => api.post(`kpis/${revise}/revise`, { reason: v.reason })} onDone={() => setRevise(null)} />}</>;
}

function Annotations({ target, id }: { target: string; id: string }) {
  const q = useR('annotations', { target, id });
  const [body, setBody] = useState('');
  const add = useAction(() => api.post('annotations', { target, id, body }), [K], 'Comment added');
  return <Card title="Comments">{q.data?.results?.map((a: any) => <div key={a.id} className="small" style={{ marginBottom: 6 }}><strong>{a.by}</strong> <span className="xs muted">{fmtDateTime(a.at)}</span><div>{a.body}</div></div>)}
    <div className="row"><input className="field__input grow" placeholder="Add a comment (text only)" value={body} onChange={(e) => setBody(e.target.value)} />
      <Button size="sm" disabled={!body.trim()} loading={add.isPending} onClick={() => add.mutate(undefined as any, { onSuccess: () => { setBody(''); void q.refetch(); } })}>Add</Button></div></Card>;
}

export function Alerts() {
  const [sup, setSup] = useState<string | null>(null);
  return <>{T('Metric alerts', 'Threshold and change alerts on governed KPIs. Evaluated with the owner’s access; others are notified only if they may see the KPI.')}
    <Rg api={api} kind="alerts" title="" qk={K} renderExtra={(d, refresh) => <div className="row">
      <Act label="Test now" run={() => api.post(`alerts/${d.id}/evaluate`, {})} onDone={refresh} />
      <Button size="sm" variant="outline" onClick={() => setSup(d.id)}>Suppress…</Button></div>} />
    {sup && <FormDialog title="Suppress alert" onClose={() => setSup(null)} fields={[{ name: 'hours', label: 'For how many hours', type: 'number', required: true },
      { name: 'reason', label: 'Reason (maintenance, known incident …)', required: true }]} initial={{ hours: 24 }}
      onSubmit={(v) => api.post(`alerts/${sup}/suppress`, v)} onDone={() => setSup(null)} />}</>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Dashboards, reports and schedules
// ---------------------------------------------------------------------------------------------------------------------
export function Dashboards() {
  return <Reg kind="dashboards" title="Dashboards" desc="Built only from governed KPIs and recalculated for each viewer. Certified dashboards may only show certified KPIs."
    extra={(d) => <Link className="btn btn--primary btn--sm" to={`${ROOT}/dashboards/${d.id}`}>Open dashboard</Link>} />;
}

export function DashboardView() {
  const { id } = useParams();
  const [period, setPeriod] = useState('last_30_days');
  const q = useR(`dashboards/${id}/data`, { period });
  return <Load q={q}>{() => { const d = q.data; return <>{T(d.title, <>{d.description} <span className="xs muted">{d.number} · v{d.version} · {d.owner ?? ''}</span></>,
    <div className="row">{d.certified && <Status value="approved" label="Certified" />}<PeriodPicker value={period} onChange={setPeriod} /></div>)}
    <div className="stack">{d.tiles.length ? <Grid>{d.tiles.map((c: any, i: number) => <KpiCard key={`${c.id}-${i}`} c={c} compact={c.viz === 'card'} />)}</Grid>
      : <Card><p className="muted">No KPIs on this dashboard that you can see.</p></Card>}
      {d.withheld > 0 && <Alert tone="info">{d.withheld} tile(s) use KPIs outside your access and are not shown.</Alert>}
      <Annotations target="dashboard" id={d.id} /></div></>; }}</Load>;
}

export function Reports() {
  return <Reg kind="reports" title="Reports" desc="Standard, operational, management and regulatory reports. Management and regulatory reports are approved and use certified KPIs only."
    extra={(d, refresh) => <div className="stack"><div className="row"><Link className="btn btn--primary btn--sm" to={`${ROOT}/reports/${d.id}`}>Open report</Link>
      {d.canSubmit && <Act label="Submit for approval" run={() => api.post(`reports/${d.id}/submit`, {})} onDone={refresh} />}
      {['published', 'approved'].includes(d.status) && <Act label="Send now" run={() => api.post(`reports/${d.id}/run`, {})} onDone={refresh} />}</div>
      {d.uncertified?.length > 0 && ['management', 'regulatory'].includes(d.kind) && <Alert tone="warning">Uses KPIs that are not certified: {d.uncertified.join(', ')}.</Alert>}
      {d.runs?.length > 0 && <Card title="Runs" flush><DataTable rows={d.runs} empty="—" columns={[{ key: 'a', label: 'When', render: (r: any) => fmtDateTime(r.at) },
        { key: 'p', label: 'Period', render: (r: any) => r.period }, { key: 'r', label: 'Sent to', render: (r: any) => `${r.recipients}${r.withheld ? ` (${r.withheld} skipped — no access)` : ''}` },
        { key: 'b', label: 'By', render: (r: any) => r.by }]} /></Card>}</div>} />;
}

export function ReportView() {
  const { id } = useParams();
  const [period, setPeriod] = useState('');
  const q = useR(`reports/${id}/data`, period ? { period } : {});
  return <Load q={q}>{() => { const d = q.data; return <>{T(d.title, <span className="xs muted">{d.number} · {humanize(d.kind)} · v{d.version} · {d.period} · generated {fmtDateTime(d.generatedAt)}</span>,
    <div className="row"><PeriodPicker value={period || 'last_month'} onChange={setPeriod} />
      <DownloadButton api={api} path={`reports/${id}/data`} query={period ? { period } : {}} filename={`${d.number}.csv`} /></div>)}
    <div className="stack">{d.sections.map((s: any, i: number) => <Card key={i} title={s.title}>{s.narrative && <p className="small">{s.narrative}</p>}
      {s.kpis.length ? <Grid>{s.kpis.map((c: any) => <KpiCard key={c.id} c={c} compact />)}</Grid> : <p className="muted small">No KPIs in this section that you can see.</p>}
      {s.notes && <Note>{s.notes}</Note>}</Card>)}
      {d.withheld > 0 && <Alert tone="info">{d.withheld} figure(s) are outside your access and are not shown.</Alert>}<Note>{d.note}</Note></div></>; }}</Load>;
}

export function Schedules() {
  return <Reg kind="schedules" title="Report schedules" desc="Scheduled delivery sends a link, never the data — each recipient sees the report with their own access, and people who lost access are skipped." />;
}

// ---------------------------------------------------------------------------------------------------------------------
// Explore, saved analyses and Ask Data
// ---------------------------------------------------------------------------------------------------------------------
export function Explore() {
  const m = useR('measures');
  const [sel, setSel] = useState<string[]>([]);
  const [period, setPeriod] = useState('last_30_days');
  const [compare, setCompare] = useState('previous');
  const run = useAction((v: any) => api.post('explore', v), [], 'Updated');
  const res: any = run.data;
  const visible = (m.data?.results ?? []).filter((x: any) => x.visible);
  return <>{T('Explore', 'Pick governed metrics, a period and a comparison. Only governed calculations can be explored — no free-form formulas and no raw tables.')}
    <Load q={m}>{() => <div className="stack"><Card>
      <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>{visible.map((x: any) => <label key={x.key} className="chip" style={{ cursor: 'pointer' }}>
        <input type="checkbox" checked={sel.includes(x.key)} onChange={(e) => setSel(e.target.checked ? [...sel, x.key].slice(0, 8) : sel.filter((s) => s !== x.key))} /> {x.label}</label>)}</div>
      <div className="row" style={{ marginTop: 10 }}><PeriodPicker value={period} onChange={setPeriod} />
        <select className="field__input" style={{ width: 'auto' }} value={compare} onChange={(e) => setCompare(e.target.value)} aria-label="Compare">
          <option value="previous">vs previous period</option><option value="target">vs target</option></select>
        <Button size="sm" disabled={!sel.length} loading={run.isPending} onClick={() => run.mutate({ metrics: sel, period, compare })}>Run</Button>
        {sel.length > 0 && <DownloadButton api={api} path="explore/export" query={{ metrics: sel.join(','), period }} filename={`analytics-${period}.csv`} />}</div>
      {run.error && <Alert tone="error">{errMsg(run.error)}</Alert>}</Card>
      {res && <Card title={res.period?.label} flush><MetricTable rows={res.results} />{compare === 'target' && <Note>Targets come from the approved KPI for each metric, where one exists.</Note>}</Card>}
      {res && <Note>{res.note}</Note>}</div>}</Load></>;
}

export function Analyses() {
  return <Reg kind="analyses" title="Saved analyses" desc="Your saved explorations and bookmarks. Personal unless shared; shared analyses are recalculated for each viewer." />;
}

export function Ask() {
  const [qtext, setQ] = useState('');
  const [hist, setHist] = useState<any[]>([]);
  const ask = useAction((v: any) => api.post('ask', v), [], 'Answered');
  const go = (question: string) => ask.mutate({ question }, { onSuccess: (r: any) => setHist([r, ...hist].slice(0, 10)) });
  return <>{T('Ask Data', 'Ask in plain language. Answers come from governed metrics with your access, with the source, the period used, the confidence and the assumptions. They describe what changed — not why.')}
    <div className="stack"><Card><form className="row" onSubmit={(e) => { e.preventDefault(); if (qtext.trim()) go(qtext); }}>
      <input className="field__input grow" placeholder="e.g. What was GTV last month? How many projects are at risk?" value={qtext} onChange={(e) => setQ(e.target.value)} />
      <Button type="submit" loading={ask.isPending}>Ask</Button></form>
      <div className="row" style={{ flexWrap: 'wrap', gap: 6, marginTop: 8 }}>{['Click revenue this month', 'Orders last week', 'Partner earnings vs commission this year', 'Projects at risk', 'Open audit findings']
        .map((s) => <button key={s} className="chip" type="button" onClick={() => { setQ(s); go(s); }}>{s}</button>)}</div>
      {ask.error && <Alert tone="error">{errMsg(ask.error)}</Alert>}</Card>
      {hist.map((a, i) => <Card key={i} title={a.question}>
        <p><span className="xs muted">{a.labels?.fact ?? 'Answer'}:</span> {a.answer}</p>
        {a.options && <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>{a.options.map((o: string) => <button key={o} type="button" className="chip" onClick={() => { setQ(o); go(o); }}>{o}</button>)}</div>}
        {a.explanation && <p className="small"><span className="xs muted">Explanation:</span> {a.explanation}</p>}
        {a.evidence?.length > 0 && <DataTable rows={a.evidence} empty="—" columns={[
          { key: 'l', label: 'Metric', render: (e: any) => e.label }, { key: 'v', label: 'Value', render: (e: any) => fmtVal(e.value, e.format) },
          { key: 's', label: 'Source', render: (e: any) => <span className="xs">{e.source?.kpi ?? `${e.source?.metric} (not yet a governed KPI)`}</span> },
          { key: 'm', label: 'Largest movement', render: (e: any) => (e.largestMove ? `${fmtDate(e.largestMove.when)}: ${e.largestMove.change}` : '—') },
          { key: 'd', label: '', render: (e: any) => (e.drill ? <Link className="small" to={e.drill}>Open</Link> : null) }]} />}
        <Note>{a.confidence && <>Confidence: {a.confidence}. </>}{(a.assumptions ?? []).join(' ')}</Note></Card>)}</div></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Forecasts, scenarios, insights, decisions
// ---------------------------------------------------------------------------------------------------------------------
export function Forecasts() {
  return <Reg kind="forecasts" title="Forecasts" desc="Forecasts of governed KPIs with method, inputs, assumptions, a confidence interval and measured accuracy. Always labelled as forecasts."
    extra={(d, refresh) => <div className="stack"><Alert tone="info">{d.label}</Alert>
      <div className="row"><Act label="Recalculate" variant="primary" run={() => api.post(`forecasts/${d.id}/refresh`, {})} onDone={refresh} />
        <span className="small muted">{d.method} · confidence {d.confidence} · v{d.version} · {d.refreshed ? `calculated ${fmtDateTime(d.refreshed)}` : 'not calculated yet'}</span></div>
      {d.values?.length > 0 && <DataTable rows={d.values} empty="—" columns={[{ key: 'p', label: 'Month', render: (v: any) => String(v.period).slice(0, 7) },
        { key: 'v', label: 'Forecast', render: (v: any) => fmtNumber(v.value) }, { key: 'r', label: '95% range', render: (v: any) => `${fmtNumber(v.low)} – ${fmtNumber(v.high)}` }]} />}
      {d.inputs?.length > 0 && <Note>Actuals used: {d.inputs.map((x: any) => `${String(x.period).slice(0, 7)} ${x.value}`).join(' · ')}</Note>}
      {d.accuracy?.mape !== undefined && <Note>Accuracy: MAPE {d.accuracy.mape ?? '—'}% · bias {d.accuracy.bias} over {d.accuracy.compared} period(s). {d.accuracy.basis}</Note>}
      {d.assumptions && <Note>Assumptions: {d.assumptions}</Note>}</div>} />;
}

export function Scenarios() {
  return <Reg kind="scenarios" title="Scenarios (what-if)" desc="Apply driver changes to a copy of the baseline. Scenarios never change operational records."
    extra={(d, refresh) => <div className="stack"><Alert tone="info">{d.note}</Alert>
      <div><Act label="Calculate" variant="primary" run={() => api.post(`scenarios/${d.id}/compute`, {})} onDone={refresh} /></div>
      {d.results?.length > 0 && <DataTable rows={d.results} empty="—" columns={[{ key: 'k', label: 'KPI', render: (r: any) => r.title ?? r.kpi },
        { key: 'b', label: 'Baseline', render: (r: any) => r.error ?? fmtNumber(r.baseline) }, { key: 'c', label: 'Change', render: (r: any) => (r.changePct !== undefined ? `${r.changePct}%` : '—') },
        { key: 's', label: 'Scenario', render: (r: any) => fmtNumber(r.scenario) }, { key: 'd', label: 'Difference', render: (r: any) => fmtNumber(r.difference) }]} />}</div>} />;
}

export function Insights() {
  const detect = useAction(() => api.post('insights/detect', {}), [K], 'Detection finished');
  return <>{T('Insights', 'Insight → review → decision → action → outcome. Observed facts, inference and recommendation are kept apart; nothing is executed automatically.',
    <Button variant="outline" loading={detect.isPending} onClick={() => detect.mutate(undefined as any)}>Detect now</Button>)}
    <Rg api={api} kind="insights" title="" qk={K} renderExtra={(d) => <div className="stack">
      <Card title={d.labels?.evidence ?? 'Evidence'}>{d.evidence?.length ? <dl className="kv">{d.evidence.map((e: any, i: number) => <div key={i} style={{ display: 'contents' }}><dt>{e.label}</dt><dd>{e.value}</dd></div>)}</dl> : <p className="muted small">—</p>}</Card>
      {d.inference && <Alert tone="info"><strong>{d.labels?.inference}:</strong> {d.inference}</Alert>}
      {d.recommendation && <Alert tone="warning"><strong>{d.labels?.recommendation}:</strong> {d.recommendation}</Alert>}
      <Note>Source: {d.source}{d.acknowledged && <> · acknowledged by {d.acknowledged.by} {fmtDateTime(d.acknowledged.at)}</>}</Note>
      <Annotations target="insight" id={d.id} /></div>} /></>;
}

export function Decisions() {
  return <Reg kind="decisions" title="Decision log" desc="Important decisions with the data and assumptions behind them, who decided, the expected outcome — and, at review, what actually happened." />;
}

// ---------------------------------------------------------------------------------------------------------------------
// Data trust: catalog, quality, issues, freshness & reconciliation
// ---------------------------------------------------------------------------------------------------------------------
export function Catalog() {
  return <Reg kind="datasets" title="Data catalog" desc="Every governed analytical asset with owner, steward, grain, sensitivity, refresh expectation, dictionary, lineage and certification. The source module owns the facts."
    extra={(d, refresh) => <div className="stack">
      <div className="row"><Status value={FRESH[d.freshness?.status] ?? 'pending'} label={d.freshness?.label} />
        {d.certifiedBy && <span className="small muted">Certified by {d.certifiedBy} {fmtDate(d.certifiedAt)}</span>}</div>
      <div className="row"><Act label="Certify" variant="primary" run={() => api.post(`datasets/${d.id}/certify`, { level: 'certified' })} onDone={refresh} />
        <Act label="Mark trusted" run={() => api.post(`datasets/${d.id}/certify`, { level: 'trusted' })} onDone={refresh} />
        <Act label="Run quality rules" run={() => api.post(`datasets/${d.id}/quality`, {})} onDone={refresh} /></div>
      {d.dictionary?.length > 0 && <Card title="Data dictionary" flush><DataTable rows={d.dictionary} empty="—" columns={[{ key: 'n', label: 'Field', render: (f: any) => <><strong>{f.label ?? f.name}</strong><div className="xs mono muted">{f.name}</div></> },
        { key: 't', label: 'Type', render: (f: any) => f.type }, { key: 'd', label: 'Definition', render: (f: any) => f.definition }, { key: 's', label: 'Sensitivity', render: (f: any) => humanize(f.sensitivity ?? 'internal') }]} /></Card>}
      <Card title="Lineage"><dl className="kv"><dt>Upstream</dt><dd>{(d.upstream ?? []).join(' · ') || '—'}</dd><dt>Transformations</dt><dd>{(d.transformations ?? []).join(' → ') || '—'}</dd></dl></Card>
      <Card title="Quality"><dl className="kv"><dt>Score</dt><dd>{d.quality?.score ?? 'Not scored'}</dd>{d.quality?.detail?.dimensions && <><dt>By dimension</dt><dd>{Object.entries(d.quality.detail.dimensions).map(([k, v]) => `${humanize(k)} ${v}`).join(' · ')}</dd></>}</dl>
        <Note>{d.quality?.detail?.basis}</Note>
        {d.rules?.length > 0 && <DataTable rows={d.rules} empty="—" columns={[{ key: 't', label: 'Rule', render: (r: any) => <>{r.title}{r.critical && <span className="xs text-danger"> · critical</span>}</> },
          { key: 'r', label: 'Result', render: (r: any) => (r.passed === null ? 'Not run' : r.passed ? <Status value="approved" label="Pass" /> : <Status value="rejected" label="Fail" />) },
          { key: 'd', label: 'Detail', render: (r: any) => <span className="xs">{r.detail}</span> }]} />}</Card>
      <Card title="What depends on it"><Impact i={d.impact} /></Card></div>} />;
}

export function Quality() {
  const q = useR('quality');
  const run = useAction(() => api.post('quality', {}), [K], 'Quality rules run');
  return <>{T('Data quality', 'Rule → failure → issue → owner → resolution → retest. A failing critical rule caps a dataset’s score so it can never show green.',
    q.data?.canRun && <Button variant="outline" loading={run.isPending} onClick={() => run.mutate(undefined as any)}>Run all rules</Button>)}
    <Load q={q}>{() => <div className="stack"><Kpis items={[{ label: 'Open issues', value: q.data.issues.open, to: `${ROOT}/issues`, tone: q.data.issues.open ? 'alert' : undefined },
      { label: 'Investigating', value: q.data.issues.investigating }, { label: 'Awaiting retest', value: q.data.issues.resolved }]} />
      <Card flush><DataTable rows={q.data.datasets} empty="No datasets" columns={[{ key: 't', label: 'Dataset', render: (x: any) => <Link to={`${ROOT}/catalog?open=${x.id}`}>{x.number} · {x.title}</Link> },
        { key: 's', label: 'Score', render: (x: any) => <strong className={x.score !== null && Number(x.score) < 60 ? 'text-danger' : ''}>{x.score ?? '—'}</strong> },
        { key: 'd', label: 'Dimensions', render: (x: any) => <span className="xs">{Object.entries(x.detail?.dimensions ?? {}).map(([k, v]) => `${humanize(k)} ${v}`).join(' · ') || '—'}</span> },
        { key: 'c', label: 'Certification', render: (x: any) => x.certification }, { key: 'f', label: 'Freshness', render: (x: any) => <Status value={FRESH[x.freshness.status] ?? 'pending'} label={x.freshness.label} /> }]} /></Card>
      <Rg api={api} kind="rules" title="Rules" qk={K} /></div>}</Load></>;
}

export function Issues() {
  return <Reg kind="issues" title="Data quality issues" desc="Each failing rule raises one issue with an owner. A resolved issue closes automatically only when the retest passes; a failed retest reopens it." />;
}

export function Freshness() {
  const q = useR('freshness');
  return <>{T('Freshness & reconciliation', 'When each dataset was last refreshed, whether it is late, and how analytics totals compare with the source module. Stale data is never shown as current.')}
    <Load q={q}>{() => <div className="stack"><Card title="Datasets" flush><DataTable rows={q.data.datasets} empty="—" columns={[
      { key: 't', label: 'Dataset', render: (x: any) => <Link to={`${ROOT}/catalog?open=${x.id}`}>{x.number} · {x.title}</Link> }, { key: 's', label: 'Source', render: (x: any) => x.source },
      { key: 'm', label: 'Refresh', render: (x: any) => x.mode }, { key: 'f', label: 'Status', render: (x: any) => <Status value={FRESH[x.freshness.status] ?? 'pending'} label={x.freshness.label} /> },
      { key: 'e', label: 'Expected next', render: (x: any) => fmtDateTime(x.freshness.expected) }, { key: 'r', label: 'Error', render: (x: any) => <span className="xs text-danger">{x.error}</span> }]} /></Card>
      <Card title="Reconciliation" flush><DataTable rows={q.data.reconciliations} empty="No reconciliations yet" columns={[
        { key: 'k', label: 'KPI', render: (r: any) => r.kpi }, { key: 'p', label: 'Period', render: (r: any) => fmtDate(r.period) },
        { key: 's', label: 'Source', render: (r: any) => fmtNumber(r.sourceTotal) }, { key: 'a', label: 'Analytics', render: (r: any) => fmtNumber(r.analyticalTotal) },
        { key: 'd', label: 'Difference', render: (r: any) => fmtNumber(r.difference) }, { key: 't', label: 'Tolerance', render: (r: any) => `${r.tolerancePct}%` },
        { key: 'st', label: 'Result', render: (r: any) => <Status value={r.status === 'Mismatch' ? 'rejected' : r.status === 'Not available' ? 'pending' : 'approved'} label={r.status} /> },
        { key: 'e', label: 'Explanation', render: (r: any) => <span className="xs">{r.explanation}</span> }]} /></Card></div>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Workspaces and settings
// ---------------------------------------------------------------------------------------------------------------------
export function Workspaces() {
  return <Reg kind="workspaces" title="Analytics workspaces" desc="Enterprise, department, project and team workspaces. Sharing with a workspace shares with its members only." />;
}

export function Settings() {
  const q = useR('settings');
  const [edit, setEdit] = useState(false);
  const jobs = useAction(() => api.post('jobs', {}), [K], 'Jobs finished');
  return <>{T('Analytics settings', 'Fiscal year, reporting currency, official-report rules, export limits, reconciliation tolerance, history and alert cooldown. Changes are audited.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack"><Card title="Settings" actions={d.canConfigure && <Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>}><dl className="kv">
      <dt>Fiscal year starts</dt><dd>Month {d.fiscalYearStartMonth}</dd><dt>Reporting currency</dt><dd>{d.reportingCurrency}</dd>
      <dt>Official reports use certified KPIs only</dt><dd>{d.officialReportingRequiresCertified ? 'Yes' : 'No'}</dd><dt>Export row limit</dt><dd>{fmtNumber(d.exportRowLimit)}</dd>
      <dt>Reconciliation tolerance</dt><dd>{d.defaultReconciliationTolerancePct}%</dd><dt>Snapshot history</dt><dd>{d.snapshotHistoryDays} days</dd>
      <dt>Alert cooldown</dt><dd>{d.alertDefaultCooldownHours} hours</dd><dt>Scheduled jobs run as</dt><dd>{d.serviceIdentity}</dd></dl></Card>
      {d.canConfigure && <Card title="Scheduled jobs"><p className="small">Refresh, quality, reconciliation, alerts, report schedules and insight detection run hourly as the service identity. Run them now:</p>
        <Button variant="outline" loading={jobs.isPending} onClick={() => jobs.mutate(undefined as any)}>Run jobs now</Button>{jobs.error && <Alert tone="error">{errMsg(jobs.error)}</Alert>}</Card>}
      {edit && <FormDialog title="Analytics settings" onClose={() => setEdit(false)} wide initial={{ fiscal_year_start_month: d.fiscalYearStartMonth, reporting_currency: d.reportingCurrency,
        official_reporting_requires_certified: d.officialReportingRequiresCertified, export_row_limit: d.exportRowLimit, default_reconciliation_tolerance_pct: d.defaultReconciliationTolerancePct,
        snapshot_history_days: d.snapshotHistoryDays, alert_default_cooldown_hours: d.alertDefaultCooldownHours }}
        fields={[{ name: 'fiscal_year_start_month', label: 'Fiscal year start month (1–12)', type: 'number', half: true }, { name: 'reporting_currency', label: 'Reporting currency', half: true },
          { name: 'export_row_limit', label: 'Export row limit', type: 'number', half: true }, { name: 'default_reconciliation_tolerance_pct', label: 'Reconciliation tolerance %', type: 'number', half: true },
          { name: 'snapshot_history_days', label: 'Snapshot history (days)', type: 'number', half: true }, { name: 'alert_default_cooldown_hours', label: 'Alert cooldown (hours)', type: 'number', half: true },
          { name: 'official_reporting_requires_certified', label: 'Official reports may only use certified KPIs', type: 'checkbox' }]}
        onSubmit={(v) => api.patch('settings', v)} onDone={() => void q.refetch()} />}</div>; }}</Load></>;
}

export { Kpis_ as KPIs };
