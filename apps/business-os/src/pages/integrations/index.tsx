/* eslint-disable @typescript-eslint/no-explicit-any */
/** Integrations: how Click connects its own systems and external systems. Connector catalog, connections (tested, with a
 * circuit breaker), integrations with owners, criticality, SLA, runbook and approval to go live, Click's API catalog and
 * API clients (keys shown once), the event catalog and stream, webhook endpoints, subscriptions and deliveries with the
 * dead-letter queue (financial replays need approval), mappings, sync jobs, conflicts and reconciliation (every amount kept
 * apart), monitoring, logs, the dependency map and a test console. Sandbox connections never leave Click. */
import { Fragment, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, useToast } from '@click/ui';
import { apiMessage, integrationsApi } from '../../lib/api';
import { fmtDateTime, fmtMoney, humanize } from '../../lib/format';
import { DataTable } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Alert, Card, Dialog, LoadingRows, QueryError, Status } from '../../components/ui';

const api = integrationsApi;
const K = ['os', 'integrations'];
const ROOT = '/integrations';
type Tone = 'success' | 'warning' | 'danger' | 'info' | 'brand' | 'neutral';
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Integrations" root={ROOT} title={title} desc={desc} actions={actions} />;
function useR<R = any>(path: string, query: Record<string, any> = {}, opts: { enabled?: boolean; poll?: number } = {}) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled: opts.enabled ?? true, refetchInterval: opts.poll });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} onRetry={() => void q.refetch()} />;
  return <>{children()}</>;
}
const Note = ({ children }: { children: React.ReactNode }) => <p className="xs muted">{children}</p>;
const flat = (d: any) => ({ ...d, ...(d?.extra ?? {}) });
function Reg({ kind, title, desc, extra, actions, base }: { kind: string; title: string; desc: React.ReactNode; extra?: (d: any, refresh: () => void) => React.ReactNode; actions?: React.ReactNode; base?: Record<string, any> }) {
  return <>{T(title, undefined, actions)}<Register api={api} kind={kind} title="" desc={desc} qk={K} base={base} renderExtra={extra ? (d, r) => extra(flat(d), r) : undefined} /></>;
}
const HEALTH: Record<string, Tone> = { healthy: 'success', degraded: 'warning', failed: 'danger', unknown: 'neutral' };
const SEV: Record<string, Tone> = { critical: 'danger', high: 'danger', medium: 'warning', low: 'info' };
const Health = ({ h }: { h?: string }) => <Status value={h ?? 'unknown'} label={humanize(h ?? 'unknown')} tone={HEALTH[h ?? 'unknown'] ?? 'neutral'} />;
function useRefresh() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: K });
}
function Json({ value }: { value: any }) {
  return <pre className="xs mono" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', margin: 0 }}>{JSON.stringify(value, null, 2)}</pre>;
}
const ACRONYMS: Record<string, string> = { erp: 'ERP', crm: 'CRM', hr: 'HR', ai: 'AI', sms: 'SMS', api: 'API', hmac: 'HMAC', oauth2: 'OAuth 2.0', mtls: 'mTLS', sftp: 'SFTP', scim: 'SCIM', saml: 'SAML', oidc: 'OIDC', jwt: 'JWT' };
const label = (s: string) => humanize(s).split(' ').map((w) => ACRONYMS[w.toLowerCase()] ?? w).join(' ');
const pct = (v: any) => (v === null || v === undefined ? '—' : `${v}%`);

/** A button that calls an action and refreshes; shows the server's message on failure. */
function Act({ label, path, body, onDone, variant = 'outline', confirm, disabled }: { label: string; path: string; body?: any; onDone?: (r: any) => void; variant?: 'outline' | 'primary'; confirm?: string; disabled?: boolean }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [busy, setBusy] = useState(false);
  return <Button size="sm" variant={variant === 'primary' ? undefined : 'outline'} loading={busy} disabled={disabled} onClick={async () => {
    if (confirm && !window.confirm(confirm)) return;
    setBusy(true);
    try { const r = await api.post(path, body ?? {}); onDone?.(r); refresh(); } catch (e) { toast(apiMessage(e)); } finally { setBusy(false); }
  }}>{label}</Button>;
}

export function IntegrationsLayout() { return <ModuleShell api={api} label="Integrations" root={ROOT} icon="plug" />; }

// ---------------------------------------------------------------------------------------------------------------------
// Home
// ---------------------------------------------------------------------------------------------------------------------
export function IntHome() {
  const q = useR('home', {}, { poll: 60_000 });
  return <>{T('Integrations', 'How Click connects its apps, Business OS and external systems — and whether those connections are healthy. Business modules stay the source of truth for their data.',
    <Link className="btn btn--outline" to={`${ROOT}/catalog`}>Connector catalog</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[
        { label: 'Active integrations', value: d.overall.active, to: `${ROOT}/integrations` },
        { label: 'Degraded or failed', value: d.overall.degraded + d.overall.failed, tone: d.overall.degraded + d.overall.failed ? 'alert' : 'good', to: `${ROOT}/monitoring` },
        { label: 'Authentication expired', value: d.overall.authExpired, tone: d.overall.authExpired ? 'alert' : undefined, to: `${ROOT}/integrations` },
        { label: 'Pending approval', value: d.overall.pendingApproval + d.pending.apiClients + d.pending.webhooks + d.pending.replays, to: '/approvals' },
        { label: 'Dead-lettered', value: d.events.deadLettered, tone: d.events.deadLettered ? 'alert' : 'good', to: `${ROOT}/dead-letters` },
        { label: 'Open conflicts', value: d.sync.conflicts, to: `${ROOT}/conflicts` },
      ]} />
      {d.attention.length > 0 && <Card title="Needs attention"><DataTable rows={d.attention.map((a: any, i: number) => ({ ...a, id: String(i) }))} columns={[
        { key: 's', label: 'Severity', render: (a: any) => <Status value={a.severity} label={humanize(a.severity)} tone={SEV[a.severity]} /> },
        { key: 'l', label: 'Item', render: (a: any) => <Link to={a.to}>{a.label}</Link> }]} /></Card>}
      <div className="grid grid--2">
        <Card title="APIs (24 h)"><dl className="dl">
          <dt>Requests</dt><dd>{d.api.requests}</dd><dt>Success rate</dt><dd>{pct(d.api.successRate)}</dd><dt>Error rate</dt><dd>{pct(d.api.errorRate)}</dd>
          <dt>Average latency</dt><dd>{d.api.avgLatencyMs ? `${d.api.avgLatencyMs} ms` : '—'}</dd><dt>Rate-limited</dt><dd>{d.api.rateLimited}</dd></dl></Card>
        <Card title="Events & webhooks (24 h)"><dl className="dl">
          <dt>Published</dt><dd>{d.events.published}</dd><dt>Delivered</dt><dd>{d.events.delivered}</dd><dt>Retrying</dt><dd>{d.events.retrying}</dd>
          <dt>Dead-lettered</dt><dd>{d.events.deadLettered}</dd><dt>Incoming accepted / rejected</dt><dd>{d.webhooks.accepted} / {d.webhooks.rejected}</dd>
          <dt>Endpoints active / disabled</dt><dd>{d.webhooks.active} / {d.webhooks.disabled}</dd></dl></Card>
        <Card title="Synchronization (24 h)"><dl className="dl">
          <dt>Succeeded</dt><dd>{d.sync.succeeded}</dd><dt>Partly failed</dt><dd>{d.sync.partial}</dd><dt>Failed</dt><dd>{d.sync.failed}</dd>
          <dt>Pending</dt><dd>{d.sync.pending}</dd><dt>Delayed schedules</dt><dd>{d.sync.delayed}</dd><dt>Open conflicts</dt><dd>{d.sync.conflicts}</dd></dl></Card>
        <Card title="Security"><dl className="dl">
          <dt>Expired credentials</dt><dd>{d.security.expired}</dd><dt>Expiring (30 days)</dt><dd>{d.security.expiring}</dd>
          <dt>Rejected callers (24 h)</dt><dd>{d.security.unauthorized}</dd><dt>Rate-limited callers</dt><dd>{d.security.rateLimited}</dd>
          <dt>Paused connections</dt><dd>{d.security.openCircuits}</dd></dl>
          <Note>Credentials are references managed in Administration — secrets never appear here.</Note></Card>
      </div>
      <Card title="Recent failures">{d.recentFailures.length ? <DataTable rows={d.recentFailures.map((x: any, i: number) => ({ ...x, id: String(i) }))} columns={[
        { key: 'a', label: 'When', render: (x: any) => fmtDateTime(x.at) }, { key: 'k', label: 'Kind', render: (x: any) => x.kind },
        { key: 'e', label: 'Error', render: (x: any) => x.errorClass ?? '—' }, { key: 's', label: 'What happened', render: (x: any) => x.summary }]} /> : <Note>No failures recorded.</Note>}</Card>
      <Note>{d.cost.note}</Note>
    </div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Catalog and integrations
// ---------------------------------------------------------------------------------------------------------------------
export function CatalogPage() {
  const [q, setQ] = useState('');
  const [cat, setCat] = useState('');
  const r = useR('catalog', { q: q || undefined, category: cat || undefined });
  return <>{T('Connector catalog', 'Reusable connectors by provider. A connection is your configured account for a connector; an integration is the business relationship that uses it.')}
    <Card flush><div className="toolbar">
      <input className="field__input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search connectors, operations or events" aria-label="Search connectors" />
      <select className="field__input" value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Category"><option value="">Any category</option>
        {(r.data?.categories ?? []).map((c: string) => <option key={c} value={c}>{label(c)}</option>)}</select></div></Card>
    <Load q={r}>{() => <>
      <Note>Lifecycle: {r.data.lifecycle.join(' → ')}</Note>
      <div className="grid grid--2">{r.data.results.map((c: any) => <Card key={c.key} title={c.name}>
        <div className="stack">
          <div className="row row--wrap"><Status value={c.status} label={humanize(c.status)} tone={c.status === 'available' ? 'success' : 'info'} />
            <span className="small muted">{c.provider} · {label(c.category)} · v{c.version}</span>
            {c.financial && <Status value="fin" label="Financial" tone="warning" />}{c.personalData && <Status value="pii" label="Personal data" tone="info" />}
            {c.internal && <Status value="int" label="Internal" tone="brand" />}</div>
          <p className="small">Operations: {c.operations.join(', ') || '—'}</p>
          {c.events.length > 0 && <p className="small">Events: <span className="mono xs">{c.events.join(', ')}</span></p>}
          <p className="small">Authentication: {c.authentication.map(label).join(', ')} · Environments: {c.environments.join(', ')}</p>
          {c.security.length > 0 && <Note>{c.security.join(' · ')}</Note>}
          <div className="row row--wrap">
            <span className="xs muted">{c.connections} connection(s) · {c.integrations} integration(s)</span>
            {c.serverConfigured !== null && <Status value={c.serverConfigured ? 'ok' : 'not_configured'} label={c.serverConfigured ? 'Live on this server' : 'Not configured on the server'} />}
            {c.docs && <a className="xs" href={c.docs} target="_blank" rel="noreferrer noopener">Documentation</a>}
            <Link className="btn btn--outline btn--sm" to={`${ROOT}/connections`}>Add connection</Link></div>
        </div></Card>)}</div></>}</Load></>;
}

function IntegrationExtra({ d }: { d: any }) {
  const [mapping, setMapping] = useState('');
  const [msg, setMsg] = useState<any>(null);
  const nav = useNavigate();
  const h = d.health ?? {};
  return <div className="stack">
    <div className="row row--wrap"><Health h={h.health} /><span className="small muted">24 h: {h.requests ?? 0} requests · success {pct(h.successRate)} · p95 {h.p95Ms ?? '—'} ms</span></div>
    {d.needsApproval?.length > 0 && <Alert tone="info">Going live needs approval because of: {d.needsApproval.join(', ')}.</Alert>}
    {d.governanceGaps?.length > 0 && <Alert tone="warning">Before production: add {d.governanceGaps.join(', ')}.</Alert>}
    <dl className="dl">
      <dt>Connector</dt><dd>{d.connector?.name} ({d.connector?.provider})</dd>
      <dt>Connection</dt><dd>{d.connection ? <Link to={`${ROOT}/connections?open=${d.connection.id}`}>{d.connection.number} {d.connection.name}</Link> : '—'} {d.connection && <>· {humanize(d.connection.status)} · circuit {humanize(d.connection.circuit)}</>}</dd>
      <dt>Last success / failure</dt><dd>{fmtDateTime(d.lastSuccess)} / {fmtDateTime(d.lastFailure)}</dd>
      <dt>Depends on</dt><dd>{d.dependencies?.length ? d.dependencies.map((x: any) => x.name).join(', ') : '—'}</dd>
    </dl>
    <Card title="Impact if it fails">
      <p className="small">Highest criticality affected: <strong>{humanize(d.impact?.highestCriticality ?? '')}</strong></p>
      <p className="small">Dependent integrations: {d.impact?.dependents?.length ? d.impact.dependents.map((x: any) => `${x.name} (${x.criticality})`).join(', ') : 'none'}</p>
      <p className="small">Modules: {d.impact?.modules?.join(', ') || '—'} · Subscriptions: {d.impact?.subscriptions?.length ?? 0}</p>
      {d.impact?.sharesConnection?.length > 0 && <p className="small">Shares its connection with: {d.impact.sharesConnection.map((x: any) => x.name).join(', ')}</p>}
    </Card>
    {d.mappings?.length > 0 && <div className="row row--wrap">
      <select className="field__input" value={mapping} onChange={(e) => setMapping(e.target.value)} aria-label="Mapping"><option value="">Active mapping…</option>
        {d.mappings.filter((m: any) => m.status === 'active').map((m: any) => <option key={m.id} value={m.id}>{m.number} {m.name}</option>)}</select>
      <Act label="Run incremental sync" path={`integrations/${d.id}/sync`} body={{ mapping: mapping || undefined, mode: 'incremental' }} onDone={(r) => nav(`${ROOT}/syncs?open=${r.id}`)} />
      <Act label="Full sync" path={`integrations/${d.id}/sync`} body={{ mapping: mapping || undefined, mode: 'full' }} onDone={(r) => nav(`${ROOT}/syncs?open=${r.id}`)} /></div>}
    {d.financial && <div className="row"><Act label="Reconcile last 7 days" path={`integrations/${d.id}/reconcile`} onDone={(r) => { setMsg(r); nav(`${ROOT}/reconciliation?open=${r.id}`); }} /></div>}
    {msg && <Note>Reconciliation {msg.number} created.</Note>}
  </div>;
}

export function IntegrationsPage() {
  return <Reg kind="integrations" title="Integrations" desc="Each relationship with another system: purpose, owners, pattern, data, criticality, SLA, runbook and lifecycle. Production, financial, personal-data and partner integrations go live only after approval by someone else."
    extra={(d) => <IntegrationExtra d={d} />} />;
}

export function DependencyMapPage() {
  const q = useR('graph');
  return <>{T('Dependency map', 'Which business modules depend on which integrations, and which connections those use. A failing connection affects everything to its left.')}
    <Load q={q}>{() => {
      const nodes: any[] = q.data.nodes; const edges: any[] = q.data.edges;
      const by = (k: string) => nodes.filter((n) => n.kind === k);
      const out = (id: string) => edges.filter((e) => e.from === id);
      const label = (id: string) => nodes.find((n) => n.id === id)?.label ?? id;
      return <div className="grid grid--3">
        <Card title="Modules">{by('module').map((m) => <div key={m.id} className="small" style={{ marginBottom: 6 }}><strong>{m.label}</strong>
          <div className="xs muted">→ {out(m.id).map((e) => label(e.to)).join(', ')}</div></div>)}</Card>
        <Card title="Integrations">{by('integration').map((n) => <div key={n.id} className="small" style={{ marginBottom: 6 }}>
          <Link to={`${ROOT}/integrations?open=${n.ref}`}><strong>{n.label}</strong></Link> <Health h={n.health} />
          <div className="xs muted">{out(n.id).map((e) => `${e.label}: ${label(e.to)}`).join(' · ') || 'No dependencies'}</div></div>)}</Card>
        <Card title="Connections">{by('connection').map((n) => <div key={n.id} className="small" style={{ marginBottom: 6 }}>
          <Link to={`${ROOT}/connections?open=${n.ref}`}>{n.label}</Link> <Status value={n.status} label={humanize(n.status)} />
          {n.circuit === 'open' && <Status value="open" label="Paused (circuit open)" tone="danger" />}</div>)}</Card>
      </div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Connections, APIs, clients
// ---------------------------------------------------------------------------------------------------------------------
function ConnectionExtra({ d }: { d: any }) {
  const [result, setResult] = useState<any>(null);
  return <div className="stack">
    <div className="row row--wrap">
      <Act label="Test connection" path={`connections/${d.id}/test`} variant="primary" onDone={setResult} />
      {d.circuit !== 'closed' && <Act label="Reset circuit" path={`connections/${d.id}/reset-circuit`} confirm="Resume requests to this provider now?" />}
    </div>
    {result && <Alert tone={result.ok ? 'success' : 'error'}>{result.message}</Alert>}
    <DataTable rows={(result?.checks ?? d.checks ?? []).map((c: any, i: number) => ({ ...c, id: String(i) }))} columns={[
      { key: 'l', label: 'Check', render: (c: any) => c.label }, { key: 's', label: 'Result', render: (c: any) => <Status value={c.status} label={humanize(c.status)} /> },
      { key: 'd', label: 'Detail', render: (c: any) => c.detail }]} />
    <dl className="dl">
      <dt>Circuit</dt><dd>{humanize(d.circuit)} {d.failureCount ? `· ${d.failureCount} failure(s) in a row` : ''} {d.circuitOpenedAt ? `· opened ${fmtDateTime(d.circuitOpenedAt)}` : ''}</dd>
      <dt>Last tested</dt><dd>{fmtDateTime(d.lastTestedAt)} {d.lastTestResult && `— ${d.lastTestResult}`}</dd>
      <dt>Credential</dt><dd>{d.credential ? <>{d.credential.number} {d.credential.name} · <span className="mono xs">{d.credential.reference}</span> · {d.credential.daysToExpiry === null ? 'no expiry' : `${d.credential.daysToExpiry} days to expiry`}</> : '—'}</dd>
      <dt>Used by</dt><dd>{d.integrations?.map((i: any) => i.name).join(', ') || '—'}</dd>
    </dl>
    <Note>{d.note}</Note>
  </div>;
}

export function ConnectionsPage() {
  return <Reg kind="connections" title="Connections" desc="Your configured accounts for each connector, per environment. Test before use; repeated provider failures pause requests (circuit breaker) until recovery is confirmed."
    extra={(d) => <ConnectionExtra d={d} />} />;
}

export function ApisPage() {
  return <Reg kind="apis" title="API catalog" desc="Click's own APIs with versions, audience, scopes and rate limits. Deprecated versions carry a sunset date; retired versions refuse calls."
    extra={(d) => <div className="stack">
      <dl className="dl"><dt>Calls (24 h)</dt><dd>{d.usage24h?.calls} · failures {d.usage24h?.failures} · rate-limited {d.usage24h?.rateLimited}</dd>
        <dt>Versions</dt><dd>{d.versions?.map((v: any) => `${v.version} (${v.status}${v.sunset ? `, sunset ${v.sunset}` : ''})`).join(', ')}</dd>
        <dt>Clients with access</dt><dd>{d.clients?.map((c: any) => c.name).join(', ') || '—'}</dd></dl>
      <Note>{d.auth}</Note></div>} />;
}

function KeyButton({ d }: { d: any }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [key, setKey] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  if (d.status !== 'active') return null;
  return <>
    <Button size="sm" loading={busy} onClick={async () => {
      if (d.key && !window.confirm('Issue a new key? The current key stops working immediately.')) return;
      setBusy(true);
      try { setKey(await api.post(`api-clients/${d.id}/key`)); refresh(); } catch (e) { toast(apiMessage(e)); } finally { setBusy(false); }
    }}>{d.key ? 'Rotate key' : 'Issue key'}</Button>
    {key && <Dialog title="API key — copy it now" onClose={() => setKey(null)} footer={<Button onClick={() => setKey(null)}>Done</Button>}>
      <div className="stack"><Alert tone="warning">{key.note}</Alert><pre className="mono small" style={{ wordBreak: 'break-all', whiteSpace: 'pre-wrap' }}>{key.header}</pre></div>
    </Dialog>}
  </>;
}

export function ApiClientsPage() {
  return <Reg kind="api-clients" title="API clients" desc="Who may call Click's APIs, with which scopes and how often. Partner, external, production and write access need approval; keys are shown once and stored hashed."
    extra={(d) => <div className="stack">
      {d.needsApproval?.length > 0 && d.status === 'draft' && <Alert tone="info">Needs approval: {d.needsApproval.join(', ')}. Submit it for approval.</Alert>}
      <dl className="dl"><dt>Key</dt><dd>{d.key ? <><span className="mono">{d.key.prefix}.••••</span> · last used {fmtDateTime(d.key.lastUsed)} {d.key.revoked && '· revoked'}</> : 'No key issued'}</dd>
        <dt>Last call</dt><dd>{fmtDateTime(d.lastUsed)}</dd></dl>
      <div className="row"><KeyButton d={d} /></div><Note>{d.note}</Note></div>} />;
}

// ---------------------------------------------------------------------------------------------------------------------
// Events and webhooks
// ---------------------------------------------------------------------------------------------------------------------
export function EventTypesPage() {
  return <Reg kind="event-types" title="Event catalog" desc="Every event Click publishes, its owner, schema, version and personal-data fields. Financial events are never replayed without approval."
    extra={(d) => <div className="stack">
      <dl className="dl"><dt>Published</dt><dd>{d.published} · last {fmtDateTime(d.lastPublished)}</dd>
        <dt>Subscriptions</dt><dd>{d.subscriptions?.map((s: any) => `${s.name} → ${s.endpoint}`).join(', ') || '—'}</dd></dl>
      <Card title="Example envelope"><Json value={d.example} /></Card></div>} />;
}

export function EventStreamPage() {
  const [type, setType] = useState('');
  const q = useR('events', { type: type || undefined }, { poll: 30_000 });
  return <>{T('Event stream', 'Published events in order, with their deliveries. Personal data is masked.')}
    <Card flush><div className="toolbar"><select className="field__input" value={type} onChange={(e) => setType(e.target.value)} aria-label="Event type">
      <option value="">Any event type</option>{(q.data?.types ?? []).map((t: string) => <option key={t} value={t}>{t}</option>)}</select>
      <span className="xs muted">{q.data?.count ?? 0} events</span></div></Card>
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No events yet" columns={[
      { key: 'n', label: '#', render: (e: any) => <span className="mono xs">{e.sequence}</span> },
      { key: 't', label: 'Event', render: (e: any) => <><strong className="mono small">{e.type}</strong><div className="xs muted">v{e.version} · {e.source}</div></> },
      { key: 's', label: 'Subject', render: (e: any) => e.subject },
      { key: 'a', label: 'When', render: (e: any) => fmtDateTime(e.occurredAt) },
      { key: 'd', label: 'Deliveries', render: (e: any) => `${e.delivered}/${e.deliveries}${e.deadLettered ? ` · ${e.deadLettered} dead` : ''}` },
      { key: 'x', label: 'Data', render: (e: any) => <span className="xs mono">{Object.entries(e.data).map(([k, v]) => `${k}=${v}`).join(' ')}</span> }]} /></Card>}</Load></>;
}

export function SubscriptionsPage() {
  return <Reg kind="subscriptions" title="Subscriptions" desc="Which events are delivered to which outgoing endpoint, with an optional filter and a retry budget. Only retryable errors are retried." />;
}

function WebhookExtra({ d }: { d: any }) {
  const [res, setRes] = useState<any>(null);
  return <div className="stack">
    <div className="row"><Act label="Send a test call" path={`webhooks/${d.id}/test`} variant="primary" onDone={setRes} /></div>
    {res && <Alert tone={res.ok ? 'success' : 'error'}>{res.message}</Alert>}
    <dl className="dl">
      {d.receiveUrl && <><dt>Receive URL</dt><dd className="mono xs">{window.location.origin.replace(':5177', ':4200')}{d.receiveUrl}</dd></>}
      <dt>Signature</dt><dd className="mono xs">{d.signature}</dd>
      {d.secret && <><dt>Signing secret</dt><dd>{d.secret.number} {d.secret.name} · <span className="mono xs">{d.secret.reference}</span></dd></>}
      {d.sandboxSecret && <><dt>Sandbox test secret</dt><dd className="mono xs">{d.sandboxSecret}</dd></>}
      <dt>Failures in a row</dt><dd>{d.consecutiveFailures}{d.disabledReason && ` — ${d.disabledReason}`}</dd>
      <dt>Last delivery</dt><dd>{fmtDateTime(d.lastDelivery)} · delivered {d.delivered24h} · dead-lettered {d.deadLettered}</dd>
      <dt>Subscriptions</dt><dd>{d.subscriptions?.map((s: any) => s.event).join(', ') || '—'}</dd>
    </dl>
    {d.rules && <Note>{d.rules}</Note>}
  </div>;
}

export function WebhooksPage() {
  return <Reg kind="webhooks" title="Webhook endpoints" desc="Incoming endpoints check signature, timestamp, duplicates, rate and schema; outgoing ones are signed, retried and dead-lettered. New production destinations need approval; sandbox endpoints never leave Click."
    extra={(d) => <WebhookExtra d={d} />} />;
}

function DeliveryExtra({ d }: { d: any }) {
  const [reason, setReason] = useState('');
  return <div className="stack">
    {d.simulated && <Note>Sandbox delivery — answered by the simulated receiver.</Note>}
    <dl className="dl">
      <dt>Event</dt><dd><span className="mono small">{d.event?.type}</span> · #{d.event?.sequence} · {d.event?.subject}</dd>
      <dt>Endpoint</dt><dd><Link to={`${ROOT}/webhooks?open=${d.endpoint?.id}`}>{d.endpoint?.number} {d.endpoint?.name}</Link> ({humanize(d.endpoint?.status ?? '')})</dd>
      <dt>Attempts</dt><dd>{d.attempts} of {d.maxAttempts}{d.nextAttempt && ` · next ${fmtDateTime(d.nextAttempt)}`}</dd>
      <dt>Response</dt><dd>{d.responseCode ?? '—'} {d.latencyMs ? `· ${d.latencyMs} ms` : ''}</dd>
      {d.errorClass && <><dt>Error</dt><dd>{d.errorClass} — {d.lastError} {d.retryable ? '(retryable)' : '(not retried)'}</dd></>}
      {d.resolution && <><dt>Resolution</dt><dd>{d.resolution} {d.resolvedBy && `— ${d.resolvedBy}`}</dd></>}
      {d.replayOf && <><dt>Replay of</dt><dd>{d.replayOf.number}</dd></>}
    </dl>
    <Card title="Payload (personal data masked)"><Json value={d.event?.data} /></Card>
    {d.impact && <Alert tone={d.impact.financial ? 'warning' : 'info'}>{d.impact.financial ? 'Financial event: a replay needs approval by an Integration Approver. ' : ''}Already delivered {d.impact.alreadyDelivered} time(s). {d.impact.note}</Alert>}
    {d.actions?.length > 0 && <div className="stack">
      {d.actions.some((a: string) => a !== 'retry') && <div className="field"><label className="field__label" htmlFor="dlv-reason">Reason</label>
        <input id="dlv-reason" className="field__input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why replay, discard or resolve?" /></div>}
      <div className="row row--wrap">{d.actions.map((a: string) => <Act key={a} label={humanize(a)} path={`deliveries/${d.id}/${a}`} body={{ reason }}
        variant={a === 'replay' ? 'primary' : 'outline'} disabled={a !== 'retry' && !reason.trim()} />)}</div></div>}
  </div>;
}

export function DeliveriesPage() {
  return <Reg kind="deliveries" title="Deliveries" desc="Every outgoing delivery with response, latency, error class and retries." extra={(d) => <DeliveryExtra d={d} />}
    actions={<Act label="Process queue now" path="deliveries/process" />} />;
}

export function DeadLettersPage() {
  return <Reg kind="deliveries" base={{ status: 'dead_lettered' }} title="Dead-letter queue" desc="Deliveries that won't succeed by retrying: non-retryable errors or retries used up. Inspect, then replay, discard or resolve — always with a reason."
    extra={(d) => <DeliveryExtra d={d} />} />;
}

export function InboundPage() {
  const [st, setSt] = useState('');
  const q = useR('inbound-messages', { status: st || undefined }, { poll: 30_000 });
  return <>{T('Incoming calls', 'Every call to an incoming webhook endpoint — accepted, duplicates (acknowledged, not processed again) and rejected with the reason.')}
    <Card flush><div className="toolbar"><select className="field__input" value={st} onChange={(e) => setSt(e.target.value)} aria-label="Status">
      <option value="">Any status</option><option value="accepted">Accepted</option><option value="duplicate">Duplicate</option><option value="rejected">Rejected</option></select></div></Card>
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No incoming calls yet" columns={[
      { key: 'a', label: 'When', render: (m: any) => fmtDateTime(m.at) }, { key: 'e', label: 'Endpoint', render: (m: any) => m.endpoint },
      { key: 't', label: 'Event', render: (m: any) => <span className="mono xs">{m.type || '—'}</span> }, { key: 'i', label: 'Message ID', render: (m: any) => <span className="mono xs">{m.messageId || '—'}</span> },
      { key: 's', label: 'Result', render: (m: any) => <Status value={m.status} label={humanize(m.status)} tone={m.status === 'accepted' ? 'success' : m.status === 'duplicate' ? 'info' : 'danger'} /> },
      { key: 'r', label: 'Reason', render: (m: any) => m.reason ? `${m.errorClass ? `${m.errorClass}: ` : ''}${m.reason}` : '—' }]} /></Card>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Data integration
// ---------------------------------------------------------------------------------------------------------------------
function MappingExtra({ d }: { d: any }) {
  const [sample, setSample] = useState('');
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState('');
  const preview = async () => {
    setError('');
    try { setOut(await api.post('console/preview', { mapping: d.id, sampleJson: sample.trim() || undefined })); } catch (e) { setError(apiMessage(e)); }
  };
  return <div className="stack">
    <p className="small">{d.entity} (owned by {d.owner}) ↔ {d.external_entity ?? d.externalEntity} · version {d.version}</p>
    <DataTable rows={(d.fields ?? []).map((f: any, i: number) => ({ ...f, id: String(i) }))} columns={[
      { key: 'c', label: 'Click field', render: (f: any) => <span className="mono xs">{f.click}</span> }, { key: 'e', label: 'External field', render: (f: any) => <span className="mono xs">{f.external}</span> },
      { key: 't', label: 'Transformation', render: (f: any) => f.transform ? d.transforms?.[f.transform] ?? f.transform : '—' },
      { key: 'r', label: 'Required', render: (f: any) => (f.required ? 'Yes' : '') }, { key: 'a', label: 'Owned by', render: (f: any) => humanize(f.authority ?? '') || '—' }]} />
    {d.lastSync && <p className="small">Last sync: <Link to={`${ROOT}/syncs?open=${d.lastSync.id}`}>{d.lastSync.number}</Link> ({humanize(d.lastSync.status)})</p>}
    <div className="field"><label className="field__label" htmlFor="map-sample">Preview with a sample record (JSON, optional)</label>
      <textarea id="map-sample" className="field__input mono xs" rows={3} value={sample} onChange={(e) => setSample(e.target.value)} placeholder='{"DisplayName": " acme traders ", "GSTIN": "36aab..."}' /></div>
    <div className="row"><Button size="sm" variant="outline" onClick={() => void preview()}>Preview mapping</Button></div>
    {error && <Alert tone="error">{error}</Alert>}
    {out && <div className="grid grid--2"><Card title="External record"><Json value={out.input} /></Card><Card title="Click record"><Json value={out.output} />
      {out.errors.length > 0 && <Alert tone="error">{out.errors.join(' ')}</Alert>}{out.dedupeKey && <Note>De-duplication key: {out.dedupeKey}</Note>}</Card></div>}
    <Note>{d.note}</Note>
  </div>;
}

export function MappingsPage() {
  return <Reg kind="mappings" title="Mappings" desc="Entity and field mapping with transformations, ownership per field, conflict policy and de-duplication keys." extra={(d) => <MappingExtra d={d} />} />;
}

export function SyncsPage() {
  return <Reg kind="syncs" title="Sync jobs" desc="Synchronization runs with what happened to every record. Imports are staged; the owning module applies them."
    extra={(d) => <div className="stack">
      <div className="row row--wrap">{Object.entries(d.counts ?? {}).map(([k, v]) => <Status key={k} value={k} label={`${humanize(k === 'create' ? 'new' : k)}: ${v}`} tone={k === 'invalid' || k === 'conflict' ? 'warning' : 'neutral'} />)}</div>
      {d.error && <Alert tone="error">{d.errorClass}: {d.error}</Alert>}
      <Note>Cursor: {d.cursor?.from || 'start'} → {d.cursor?.to || '—'} · {fmtDateTime(d.started)} – {fmtDateTime(d.finished)}</Note>
      <DataTable rows={(d.records ?? []).map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No records" columns={[
        { key: 'a', label: 'Result', render: (r: any) => <Status value={r.action} label={humanize(r.action === 'create' ? 'new' : r.action)} tone={r.action === 'invalid' || r.action === 'conflict' ? 'warning' : r.action === 'duplicate' ? 'info' : 'success'} /> },
        { key: 'e', label: 'External ID', render: (r: any) => <span className="mono xs">{r.externalId}</span> },
        { key: 'd', label: 'Data', render: (r: any) => <span className="xs">{Object.entries(r.data ?? {}).map(([k, v]) => `${k}: ${v ?? '—'}`).join(' · ')}</span> },
        { key: 'x', label: 'Notes', render: (r: any) => <span className="xs">{(r.errors ?? []).join(' ')}</span> }]} />
    </div>} />;
}

function ConflictExtra({ d }: { d: any }) {
  const [value, setValue] = useState('');
  if (d.status !== 'open') return <p className="small">Resolved: {humanize(d.resolution ?? '')} → <strong>{String(d.resolved_value ?? d.resolvedValue ?? '')}</strong></p>;
  return <div className="stack">
    <div className="grid grid--2"><Card title="Click value"><p>{String(d.cells?.[3] ?? '')}</p></Card><Card title="External value"><p>{String(d.cells?.[4] ?? '')}</p></Card></div>
    <div className="row row--wrap"><Act label="Keep Click value" path={`conflicts/${d.id}/resolve`} body={{ resolution: 'click' }} />
      <Act label="Take external value" path={`conflicts/${d.id}/resolve`} body={{ resolution: 'external' }} /></div>
    <div className="row"><input className="field__input" value={value} onChange={(e) => setValue(e.target.value)} placeholder="Or type the value to keep" aria-label="Manual value" />
      <Act label="Use this value" path={`conflicts/${d.id}/resolve`} body={{ resolution: 'manual', value }} disabled={!value.trim()} /></div>
    <Note>Nothing changes until you decide. The decision is recorded in the audit trail.</Note>
  </div>;
}

export function ConflictsPage() {
  return <Reg kind="conflicts" title="Sync conflicts" desc="Fields Click owns that changed in the other system. Nothing is overwritten silently." extra={(d) => <ConflictExtra d={d} />} />;
}

export function ReconciliationPage() {
  return <Reg kind="reconciliations" title="Reconciliation" desc="Click's records against the provider's, with every amount kept apart. Finance decides the accounting treatment."
    extra={(d) => <div className="stack">
      <DataTable rows={(d.keys ?? []).map((k: string) => ({ id: k, k }))} columns={[
        { key: 'k', label: 'Amount', render: (r: any) => humanize(r.k) },
        { key: 'c', label: 'Click', render: (r: any) => fmtMoney(d.click?.[camel(r.k)] ?? d.click?.[r.k]) },
        { key: 'x', label: 'Provider', render: (r: any) => fmtMoney(d.external?.[camel(r.k)] ?? d.external?.[r.k]) }]} />
      <p className="small">Payments: Click {d.click?.count ?? 0} · provider {d.external?.count ?? 0}</p>
      {d.mismatches?.length > 0 && <Card title={`Differences (${d.mismatches.length})`}><DataTable rows={d.mismatches.map((m: any, i: number) => ({ ...m, id: String(i) }))} columns={[
        { key: 'p', label: 'Payment', render: (m: any) => <span className="mono xs">{m.paymentId}</span> }, { key: 'i', label: 'Difference', render: (m: any) => m.issue }]} /></Card>}
    </div>} />;
}
const camel = (s: string) => s.replace(/_([a-z])/g, (_m, c) => c.toUpperCase());

// ---------------------------------------------------------------------------------------------------------------------
// Monitoring, logs, console, search
// ---------------------------------------------------------------------------------------------------------------------
export function MonitoringPage() {
  const q = useR('monitoring', {}, { poll: 60_000 });
  return <>{T('Monitoring', 'Health over the last 24 hours against each integration\'s SLA. Live integrations move between active, degraded and failed automatically.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Card flush><DataTable rows={d.integrations} empty="No live integrations" columns={[
        { key: 'n', label: 'Integration', render: (i: any) => <Link to={`${ROOT}/integrations?open=${i.id}`}><strong>{i.name}</strong><div className="xs muted mono">{i.number}</div></Link> },
        { key: 'h', label: 'Health', render: (i: any) => <Health h={i.health} /> }, { key: 'c', label: 'Criticality', render: (i: any) => humanize(i.criticality) },
        { key: 'r', label: 'Requests', render: (i: any) => i.requests }, { key: 's', label: 'Success', render: (i: any) => <>{pct(i.successRate)} <span className="xs muted">(SLA {i.slaSuccessPct}%)</span></> },
        { key: 'p', label: 'p95', render: (i: any) => <>{i.p95Ms ?? '—'} ms <span className="xs muted">(SLA {i.slaLatencyMs})</span></> },
        { key: 'k', label: 'Circuit', render: (i: any) => i.circuit ? humanize(i.circuit) : '—' }, { key: 'l', label: 'Last success', render: (i: any) => fmtDateTime(i.lastSuccess) }]} /></Card>
      <div className="grid grid--2">
        <Card title="Failures by error class (24 h)">{d.errorsByClass.length ? <dl className="dl">{d.errorsByClass.map((e: any) => <Fragment key={e.key}><dt>{humanize(e.key)}</dt><dd>{e.count}</dd></Fragment>)}</dl> : <Note>No failures.</Note>}
          <Note>Only network, timeout, rate-limit and provider errors are retried; authentication, validation and business rejections need a fix first.</Note></Card>
        <Card title="Delayed scheduled syncs">{d.delayedSyncs.length ? d.delayedSyncs.map((i: any) => <p key={i.id} className="small"><Link to={`${ROOT}/integrations?open=${i.id}`}>{i.name}</Link> (every {i.every} min)</p>) : <Note>All schedules on time.</Note>}</Card>
      </div></div>; }}</Load></>;
}

export function LogsPage() {
  const [f, setF] = useState<Record<string, string>>({});
  const q = useR('logs', f, { poll: 30_000 });
  const sel = (k: string, opts: [string, string][]) => <select className="field__input" value={f[k] ?? ''} onChange={(e) => setF({ ...f, [k]: e.target.value || undefined } as any)} aria-label={humanize(k)}>
    <option value="">{`Any ${humanize(k).toLowerCase()}`}</option>{opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>;
  return <>{T('Logs', 'Requests and processing, masked. Payloads are kept only for integrations that allow it, and only administrators see them.')}
    <Card flush><div className="toolbar">
      <input className="field__input" value={f.q ?? ''} onChange={(e) => setF({ ...f, q: e.target.value })} placeholder="Search operation, summary or correlation ID" aria-label="Search logs" />
      {sel('kind', [['api', 'API call'], ['webhook', 'Webhook'], ['sync', 'Sync'], ['test', 'Test'], ['circuit', 'Circuit breaker']])}
      {sel('outcome', [['success', 'Success'], ['failure', 'Failure']])}
      {sel('error_class', [['authentication', 'Authentication'], ['authorization', 'Authorization'], ['validation', 'Validation'], ['rate_limit', 'Rate limit'], ['network', 'Network'], ['timeout', 'Timeout'], ['provider', 'Provider'], ['business', 'Business rule'], ['data', 'Data'], ['system', 'Click system']])}
    </div></Card>
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No log entries" columns={[
      { key: 'a', label: 'When', render: (x: any) => fmtDateTime(x.at) }, { key: 'k', label: 'Kind', render: (x: any) => `${x.kind} · ${x.direction}` },
      { key: 'o', label: 'Operation', render: (x: any) => <span className="mono xs">{x.operation}</span> },
      { key: 's', label: 'Result', render: (x: any) => <Status value={x.outcome} label={x.outcome === 'success' ? `OK${x.statusCode ? ` ${x.statusCode}` : ''}` : `${x.errorClass ?? 'Failed'}${x.statusCode ? ` ${x.statusCode}` : ''}`} /> },
      { key: 'l', label: 'Latency', render: (x: any) => (x.latencyMs !== null ? `${x.latencyMs} ms` : '—') },
      { key: 'w', label: 'Who / what', render: (x: any) => x.integration ?? x.client ?? x.connection ?? '—' }, { key: 'm', label: 'Summary', render: (x: any) => <span className="xs">{x.summary}</span> }]} /></Card>}</Load></>;
}

export function ConsolePage() {
  const toast = useToast();
  const refresh = useRefresh();
  const types = useR('events', {});
  const [type, setType] = useState('');
  const [data, setData] = useState('{\n  \n}');
  const [res, setRes] = useState<any>(null);
  const run = async (action: 'validate' | 'publish') => {
    let parsed: any;
    try { parsed = JSON.parse(data); } catch { toast('Data must be JSON.'); return; }
    try { setRes({ action, ...(await api.post(`console/${action}`, { type, data: parsed })) }); if (action === 'publish') refresh(); } catch (e) { setRes({ action, error: apiMessage(e) }); }
  };
  return <>{T('Test console', 'Try things safely: validate an event against its schema, publish a test event to sandbox subscribers, preview mappings (from a mapping\'s page) and test connections and webhooks (from theirs).')}
    <div className="grid grid--2">
      <Card title="Event"><div className="stack">
        <select className="field__input" value={type} onChange={(e) => setType(e.target.value)} aria-label="Event type"><option value="">Choose an event type…</option>
          {(types.data?.types ?? []).map((t: string) => <option key={t} value={t}>{t}</option>)}</select>
        <textarea className="field__input mono xs" rows={8} value={data} onChange={(e) => setData(e.target.value)} aria-label="Event data (JSON)" />
        <div className="row"><Button size="sm" variant="outline" disabled={!type} onClick={() => void run('validate')}>Validate</Button>
          <Button size="sm" disabled={!type} onClick={() => void run('publish')}>Publish test event</Button></div>
        <Note>Test events go only to sandbox subscribers in non-production environments.</Note></div></Card>
      <Card title="Result">{!res ? <Note>Nothing run yet.</Note> : res.error ? <Alert tone="error">{res.error}</Alert> : res.action === 'validate'
        ? <div className="stack"><Alert tone={res.valid ? 'success' : 'error'}>{res.valid ? `Valid for version ${res.version}.` : res.errors.join(' ')}</Alert>
          {res.masked && <><Note>As it would appear in logs:</Note><Json value={res.masked} /></>}</div>
        : <Alert tone="success">Published as event #{res.sequence} — {res.deliveries} delivery(ies) queued. <Link to={`${ROOT}/events`}>Open the stream</Link></Alert>}</Card>
    </div></>;
}

export function IntSearchPage() {
  const [q, setQ] = useState('');
  const r = useR('search', { q }, { enabled: q.trim().length >= 2 });
  return <>{T('Search', 'Find integrations, connectors, event types, APIs and recent failures — e.g. "payment failures" or "shiprocket".')}
    <Card><input className="field__input" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="What are you looking for?" aria-label="Search integrations" /></Card>
    {q.trim().length >= 2 && <Load q={r}>{() => <Card flush><DataTable rows={r.data.results.map((x: any, i: number) => ({ ...x, id: String(i) }))} empty="Nothing found" columns={[
      { key: 'k', label: 'Type', render: (x: any) => x.kind }, { key: 'l', label: 'Result', render: (x: any) => <Link to={x.to}>{x.label}</Link> },
      { key: 'd', label: '', render: (x: any) => <span className="xs muted">{x.detail}</span> }]} /></Card>}</Load>}</>;
}
