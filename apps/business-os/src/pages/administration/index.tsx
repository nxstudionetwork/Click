/* eslint-disable @typescript-eslint/no-explicit-any */
/** Administration & System Settings: how Click Business OS is configured, governed, secured and maintained. Settings resolve
 * through scopes with an explanation of where each value comes from; every change is recorded with old and new values and
 * a reason, and medium / high-risk changes go through approval (never by the requester), with verification and rollback.
 * Feature flags (switching off is immediate), module enablement with dependencies, numbering, custom fields, picklists and
 * layouts, health, jobs, maintenance, credentials (references only — never secrets), diagnostics, export / import / drift. */
import { useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, useToast } from '@click/ui';
import { apiMessage, sysadminApi } from '../../lib/api';
import { fmtDateTime, humanize } from '../../lib/format';
import { DataTable } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Alert, Card, Dialog, LoadingRows, QueryError, Status } from '../../components/ui';

const api = sysadminApi;
const K = ['os', 'sysadmin'];
const ROOT = '/administration';
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Administration" root={ROOT} title={title} desc={desc} actions={actions} />;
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
function Reg({ kind, title, desc, extra, actions }: { kind: string; title: string; desc: React.ReactNode; extra?: (d: any, refresh: () => void) => React.ReactNode; actions?: React.ReactNode }) {
  return <>{T(title, undefined, actions)}<Register api={api} kind={kind} title="" desc={desc} qk={K} renderExtra={extra ? (d, r) => extra(flat(d), r) : undefined} /></>;
}
const RISK_TONE: Record<string, string> = { low: 'approved', medium: 'pending', high: 'rejected' };
const HEALTH_TONE: Record<string, string> = { ok: 'approved', warning: 'pending', error: 'rejected', not_configured: 'draft' };
export function fmtVal(v: any): string {
  if (v === null || v === undefined || v === '') return '—';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (Array.isArray(v)) return v.join(', ');
  if (typeof v === 'object') return Object.entries(v).map(([k, x]) => `${humanize(k)}: ${fmtVal(x)}`).join(' · ');
  return String(v);
}
function useRefresh() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: K });
}

export function AdminLayout() { return <ModuleShell api={api} label="Administration" root={ROOT} icon="settings" />; }

// ---------------------------------------------------------------------------------------------------------------------
// Change dialog — every configuration change goes through here
// ---------------------------------------------------------------------------------------------------------------------
type ChangeSpec = { target: 'setting' | 'flag' | 'module' | 'numbering'; key: string; title: string; setting?: any; value?: any; risk?: string };

function ValueInput({ s, value, onChange }: { s: any; value: any; onChange: (v: any) => void }) {
  if (s.type === 'select') return <select className="field__input" value={value ?? ''} onChange={(e) => onChange(e.target.value)} aria-label="New value">
    <option value="" disabled>Choose…</option>{s.options.map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>;
  if (s.type === 'bool') return <label className="row small"><input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} /> Enabled</label>;
  if (s.type === 'int') return <input className="field__input" type="number" min={s.min ?? undefined} max={s.max ?? undefined} value={value ?? ''} onChange={(e) => onChange(e.target.value)} aria-label="New value" />;
  if (s.type === 'list') return <input className="field__input" value={Array.isArray(value) ? value.join(', ') : value ?? ''} onChange={(e) => onChange(e.target.value.split(',').map((x) => x.trim()).filter(Boolean))} aria-label="New value" placeholder="Comma-separated" />;
  return <input className="field__input" value={value ?? ''} onChange={(e) => onChange(e.target.value)} aria-label="New value" />;
}

function ChangeDialog({ spec, onClose }: { spec: ChangeSpec; onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefresh();
  const s = spec.setting;
  const scopes = (s?.scopes ?? ['organization']).filter((x: string) => x !== 'user');
  const [scope, setScope] = useState('organization');
  const [scopeId, setScopeId] = useState('');
  const [value, setValue] = useState<any>(spec.value ?? s?.value ?? '');
  const [reason, setReason] = useState('');
  const [when, setWhen] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const opts = useR('scope-options', {}, { enabled: scope !== 'organization' });
  const submit = async () => {
    setBusy(true); setError('');
    try {
      const r: any = await api.post('changes', { target: spec.target, key: spec.key, scope, scopeId, value, reason, effectiveAt: when || undefined });
      toast(r.status === 'applied' ? 'Change applied' : r.status === 'review' ? 'Sent for approval' : r.status === 'scheduled' ? 'Change scheduled' : humanize(r.status));
      refresh(); onClose();
    } catch (e) { setError(apiMessage(e)); } finally { setBusy(false); }
  };
  const risk = spec.risk ?? s?.risk ?? 'medium';
  return <Dialog title={`Change: ${spec.title}`} onClose={onClose} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button>
    <Button loading={busy} disabled={!reason.trim()} onClick={() => void submit()}>{risk === 'low' ? 'Apply change' : 'Request change'}</Button></>}>
    <div className="stack">
      {error && <Alert tone="error">{error}</Alert>}
      <div className="row"><Status value={RISK_TONE[risk] ?? 'draft'} label={`${humanize(risk)} risk`} />
        <span className="xs muted">{risk === 'low' ? 'Low-risk changes apply at once when policy allows.' : 'Needs approval by a Change Approver — not by you.'}</span></div>
      {s && <p className="small muted">Current: <strong>{fmtVal(s.value)}</strong> · from {s.sourceLabel}</p>}
      {spec.target === 'setting' && scopes.length > 1 && <div className="grid grid--2">
        <div className="field"><label className="field__label" htmlFor="cd-scope">Applies to</label>
          <select id="cd-scope" className="field__input" value={scope} onChange={(e) => { setScope(e.target.value); setScopeId(''); }}>
            {scopes.map((x: string) => <option key={x} value={x}>{humanize(x)}</option>)}</select></div>
        {scope !== 'organization' && <div className="field"><label className="field__label" htmlFor="cd-sid">{humanize(scope)}</label>
          <select id="cd-sid" className="field__input" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
            <option value="">Choose…</option>{((opts.data as any)?.[scope] ?? []).map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></div>}
      </div>}
      {spec.target === 'setting' && <div className="field"><span className="field__label">New value</span><ValueInput s={s} value={value} onChange={setValue} /></div>}
      {spec.target === 'module' && <p className="small">This will <strong>{spec.value ? 'enable' : 'disable'}</strong> {spec.title}. {spec.value ? 'People regain access according to their roles.' : 'Everyone loses access to it — navigation, API, search and Business AI — until it is enabled again. Records are kept.'}</p>}
      {spec.target === 'numbering' && <div className="grid grid--2">
        <div className="field"><label className="field__label" htmlFor="cd-pre">Prefix</label><input id="cd-pre" className="field__input" value={value?.prefix ?? ''} onChange={(e) => setValue({ ...value, prefix: e.target.value.toUpperCase() })} /></div>
        <div className="field"><label className="field__label" htmlFor="cd-pad">Digits</label><input id="cd-pad" className="field__input" type="number" min={3} max={10} value={value?.padding ?? 6} onChange={(e) => setValue({ ...value, padding: Number(e.target.value) })} /></div>
        <Note>Example: {(value?.prefix ?? '')}{'1'.padStart(Number(value?.padding ?? 6), '0')}. Existing numbers never change and the sequence never goes backwards.</Note></div>}
      <div className="field"><label className="field__label" htmlFor="cd-reason">Reason</label>
        <textarea id="cd-reason" className="field__input" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why is this changing?" /></div>
      {spec.target !== 'module' && <div className="field"><label className="field__label" htmlFor="cd-when">Effective from (optional)</label>
        <input id="cd-when" className="field__input" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></div>}
      {s?.affects?.length > 0 && <Note>Affects: {s.affects.join(', ')}</Note>}
    </div>
  </Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Home
// ---------------------------------------------------------------------------------------------------------------------
export function AdminHome() {
  const q = useR('home', {}, { poll: 60_000 });
  return <>{T('Administration', 'How Click Business OS is configured, governed, secured and maintained. Business modules keep their own rules — this is the platform underneath.',
    <Link className="btn btn--outline" to={`${ROOT}/search`}>Search settings</Link>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <div className="row"><Status value={d.production ? 'rejected' : 'approved'} label={`Environment: ${humanize(d.environment)}`} />
        {d.production && <span className="xs muted">Production: only low-risk changes may skip approval.</span>}</div>
      <Kpis items={[
        ...(d.health ? [{ label: 'Platform health', value: humanize(d.health.status), tone: d.health.status === 'ok' ? 'good' : 'alert', to: `${ROOT}/health` }] : []),
        ...(d.changes ? [{ label: 'Changes awaiting approval', value: d.changes.review, to: `${ROOT}/changes?status=review` },
          { label: 'Scheduled changes', value: d.changes.scheduled, to: `${ROOT}/changes?status=scheduled` }] : []),
        ...(d.flags ? [{ label: 'Feature flags on', value: `${d.flags.on} of ${d.flags.active}`, to: `${ROOT}/flags` }] : []),
        ...(d.credentials ? [{ label: 'Credentials needing attention', value: d.credentials.attention, tone: d.credentials.attention ? 'alert' : undefined, to: `${ROOT}/credentials` }] : []),
        ...(d.jobs ? [{ label: 'Failed jobs (24 h)', value: d.jobs.failed24h, tone: d.jobs.failed24h ? 'alert' : undefined, to: `${ROOT}/jobs` }] : []),
        ...(d.drift ? [{ label: 'Drift from baseline', value: d.drift.baseline ? d.drift.differences : 'No baseline', to: `${ROOT}/configuration` }] : []),
      ] as any} />
      <div className="grid grid--2">
        <Card title="Needs attention" flush>{d.attention.length ? <DataTable rows={d.attention.map((a: any, i: number) => ({ ...a, id: String(i) }))} columns={[
          { key: 's', label: 'Severity', render: (a: any) => <Status value={a.severity === 'high' ? 'rejected' : a.severity === 'medium' ? 'pending' : 'draft'} label={humanize(a.severity)} /> },
          { key: 't', label: 'Item', render: (a: any) => <Link to={a.path}>{a.text}</Link> }]} /> : <div className="card__body"><Note>Nothing needs your attention.</Note></div>}</Card>
        {d.changes && <Card title="Recent configuration changes" flush><DataTable rows={d.changes.recent} empty="No changes yet" columns={[
          { key: 'n', label: 'Change', render: (c: any) => <Link to={`${ROOT}/changes?open=${c.id}`}>{c.number} · {c.title}</Link> },
          { key: 'r', label: 'Risk', render: (c: any) => <Status value={RISK_TONE[c.risk] ?? 'draft'} label={humanize(c.risk)} /> },
          { key: 's', label: 'Status', render: (c: any) => <Status value={c.status} label={humanize(c.status)} /> },
          { key: 'a', label: 'When', render: (c: any) => fmtDateTime(c.at) }]} /></Card>}
        {d.health && d.health.issues.length > 0 && <Card title="Health issues" flush><DataTable rows={d.health.issues.map((c: any) => ({ ...c, id: c.key }))} columns={[
          { key: 'l', label: 'Check', render: (c: any) => c.label }, { key: 'd', label: 'Detail', render: (c: any) => <span className="xs">{c.detail}</span> },
          { key: 's', label: 'Status', render: (c: any) => <Status value={HEALTH_TONE[c.status] ?? 'draft'} label={humanize(c.status)} /> }]} /></Card>}
        {d.maintenance && <Card title="Maintenance" flush><DataTable rows={d.maintenance} empty="No maintenance planned" columns={[
          { key: 't', label: 'Window', render: (w: any) => <Link to={`${ROOT}/maintenance?open=${w.id}`}>{w.title}</Link> },
          { key: 's', label: 'Starts', render: (w: any) => fmtDateTime(w.startsAt) },
          { key: 'r', label: '', render: (w: any) => <>{w.active && <Status value="pending" label="In progress" />} {w.readOnly && <Status value="draft" label="Read-only" />}</> }]} /></Card>}
      </div></div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------------------------------------------------
export function SettingsPage() {
  const q = useR('settings');
  const [params, setParams] = useSearchParams();
  const [change, setChange] = useState<ChangeSpec | null>(null);
  const open = params.get('key');
  return <>{T('Settings', 'Every setting shows its effective value and where it comes from: a person, department, location, region, the organization or Click’s default. More specific settings override broader ones.')}
    {change && <ChangeDialog spec={change} onClose={() => setChange(null)} />}
    {open && <SettingDetail k={open} onClose={() => setParams({})} />}
    <Load q={q}>{() => <div className="stack">
      {q.data.groups.map((g: any) => <Card key={g.key} title={g.label} flush><DataTable rows={g.settings.map((s: any) => ({ ...s, id: s.key }))} columns={[
        { key: 'l', label: 'Setting', render: (s: any) => <Link to={`${ROOT}/settings?key=${s.key}`}>{s.label}</Link> },
        { key: 'v', label: 'Effective value', render: (s: any) => <strong className="small">{s.type === 'select' ? (s.options.find((o: any) => o.value === String(s.value))?.label ?? fmtVal(s.value)) : fmtVal(s.value)}</strong> },
        { key: 'f', label: 'Source', render: (s: any) => <span className="xs muted">{s.source === 'server' ? 'Server configuration' : s.source === 'default' ? 'Click default' : s.sourceLabel}{s.overrides ? ` · ${s.overrides} override(s)` : ''}</span> },
        { key: 'r', label: 'Risk', render: (s: any) => s.editable ? <Status value={RISK_TONE[s.risk] ?? 'draft'} label={humanize(s.risk)} /> : <span className="xs muted">Read-only</span> },
        { key: 'a', label: '', render: (s: any) => s.editable && q.data.canChange ? <Button size="sm" variant="outline" onClick={() => setChange({ target: 'setting', key: s.key, title: s.label, setting: s })}>
          {s.pending ? `${s.pending} pending · Change` : 'Change'}</Button> : null }]} /></Card>)}
      <Note>Security baselines (sign-in, sessions, lockout, MFA, passwords) are set on the server so an administrator account can’t weaken them from the browser.
        Business-module settings stay in their modules — see <Link to={`${ROOT}/directory`}>Module settings</Link>.</Note>
    </div>}</Load></>;
}

function SettingDetail({ k, onClose }: { k: string; onClose: () => void }) {
  const [person, setPerson] = useState('');
  const q = useR(`settings/${k}`, person ? { user: person } : {});
  const people = useQuery({ queryKey: ['os', 'comms', 'people'], queryFn: () => import('../../lib/api').then((m) => m.commsApi.get<any>('people')), staleTime: 300_000 });
  return <Dialog title={q.data?.label ?? 'Setting'} onClose={onClose} wide>
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      {d.help && <p className="small">{d.help}</p>}
      <dl className="kv"><dt>Effective value</dt><dd><strong>{fmtVal(d.value)}</strong></dd><dt>Comes from</dt><dd>{d.sourceLabel}</dd>
        <dt>Can be set for</dt><dd>{d.scopes.map(humanize).join(', ')}</dd><dt>Default</dt><dd>{fmtVal(d.default)}</dd>
        {d.affects.length > 0 && <><dt>Affects</dt><dd>{d.affects.join(', ')}</dd></>}</dl>
      <Card title="Values set" flush><DataTable rows={d.values.map((v: any, i: number) => ({ ...v, id: String(i) }))} empty="Not set anywhere — the default applies" columns={[
        { key: 's', label: 'Scope', render: (v: any) => `${humanize(v.scope)} · ${v.scopeLabel}` }, { key: 'v', label: 'Value', render: (v: any) => fmtVal(v.value) },
        { key: 'n', label: 'Version', render: (v: any) => `v${v.version}` }, { key: 'b', label: 'Changed', render: (v: any) => `${v.changedBy ?? '—'} · ${fmtDateTime(v.changedAt)}` }]} /></Card>
      {d.scopes.length > 1 && <Card title="Explain for a person">
        <select className="field__input" value={person} onChange={(e) => setPerson(e.target.value)} aria-label="Person">
          <option value="">Choose a person…</option>{(people.data?.results ?? []).map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        {d.explain && <div className="stack" style={{ marginTop: 8 }}>
          <p className="small"><strong>{d.explain.for}</strong> gets <strong>{fmtVal(d.explain.value)}</strong> from {d.explain.sourceLabel}.</p>
          <ol className="small">{d.explain.chain.map((c: any) => <li key={`${c.scope}${c.scopeId}`}>{humanize(c.scope)} · {c.label}: {c.set ? <strong>{fmtVal(c.value)}</strong> : <span className="muted">not set</span>}</li>)}</ol>
        </div>}</Card>}
      <Card title="History" flush><DataTable rows={d.history} empty="No changes yet" columns={[
        { key: 'n', label: 'Change', render: (c: any) => <Link to={`${ROOT}/changes?open=${c.id}`}>{c.number}</Link> },
        { key: 'v', label: 'From → to', render: (c: any) => <span className="xs">{fmtVal(c.old)} → {fmtVal(c.new)} ({c.scope})</span> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={c.status} label={humanize(c.status)} /> },
        { key: 'b', label: 'By', render: (c: any) => <span className="xs">{c.by} · {fmtDateTime(c.at)}</span> }]} /></Card>
    </div>; }}</Load>
  </Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Changes
// ---------------------------------------------------------------------------------------------------------------------
function ChangeActions({ d, refresh }: { d: any; refresh: () => void }) {
  const toast = useToast();
  const all = useRefresh();
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState('');
  const act = async (a: string) => {
    setBusy(a);
    try { await api.post(`changes/${d.id}/${a}`, { reason, note: reason }); toast(a === 'rollback' ? 'Rollback requested' : humanize(a)); refresh(); all(); setReason(''); }
    catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); }
  };
  return <div className="stack">
    <dl className="kv"><dt>From</dt><dd>{fmtVal(d.oldValue)}</dd><dt>To</dt><dd><strong>{fmtVal(d.newValue)}</strong></dd>
      {d.effectiveAt && <><dt>Effective</dt><dd>{fmtDateTime(d.effectiveAt)}</dd></>}
      {d.appliedAt && <><dt>Applied</dt><dd>{fmtDateTime(d.appliedAt)} by {d.appliedBy}</dd></>}
      {d.verifiedAt && <><dt>Verified</dt><dd>{fmtDateTime(d.verifiedAt)} by {d.verifiedBy}</dd></>}
      {d.rollbackOf && <><dt>Rolls back</dt><dd><Link to={`${ROOT}/changes?open=${d.rollbackOf.id}`}>{d.rollbackOf.number}</Link></dd></>}
      {d.approval && <><dt>Approval</dt><dd><Link to={`/approvals?open=${d.approval}`}>Open approval</Link></dd></>}</dl>
    {d.error && <Alert tone="error">{d.error}</Alert>}
    {d.impact?.length > 0 && <Alert tone="warning"><ul className="small">{d.impact.map((i: string) => <li key={i}>{i}</li>)}</ul></Alert>}
    {d.changes?.length > 0 && <DataTable rows={d.changes.map((c: any, i: number) => ({ ...c, id: String(i) }))} columns={[
      { key: 't', label: 'Item', render: (c: any) => `${humanize(c.target)} · ${c.key}` }, { key: 'f', label: 'From', render: (c: any) => fmtVal(c.from) },
      { key: 'v', label: 'To', render: (c: any) => fmtVal(c.value) }]} />}
    {d.actions?.length > 0 && <>
      <input className="field__input" placeholder="Reason or verification note" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason" />
      <div className="row">{d.actions.map((a: string) => <Button key={a} size="sm" variant={a === 'cancel' || a === 'rollback' ? 'outline' : 'primary'} loading={busy === a}
        disabled={(a === 'rollback' || a === 'cancel') && !reason.trim()} onClick={() => void act(a)}>{a === 'verify' ? 'Verify & complete' : humanize(a)}</Button>)}</div></>}
  </div>;
}

export function ChangesPage() {
  return <Reg kind="changes" title="Configuration changes" desc="Draft → review → approved → scheduled / applied → verified. Rollback creates a new change that goes through the same controls."
    extra={(d, r) => <ChangeActions d={d} refresh={r} />} />;
}

// ---------------------------------------------------------------------------------------------------------------------
// Numbering, modules, flags, directory
// ---------------------------------------------------------------------------------------------------------------------
export function NumberingPage() {
  const q = useR('numbering');
  const [change, setChange] = useState<ChangeSpec | null>(null);
  const [filter, setFilter] = useState('');
  return <>{T('Numbering', 'Document number formats across Business OS. Numbers are gap-free and never reused.')}
    {change && <ChangeDialog spec={change} onClose={() => setChange(null)} />}
    <Load q={q}>{() => <div className="stack">
      <input className="field__input" placeholder="Filter series…" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter series" style={{ maxWidth: 320 }} />
      <Card flush><DataTable rows={q.data.results.filter((n: any) => !filter || n.key.includes(filter.toLowerCase()) || n.prefix.toLowerCase().includes(filter.toLowerCase())).map((n: any) => ({ ...n, id: n.key }))} columns={[
        { key: 'k', label: 'Series', render: (n: any) => <span className="mono small">{n.key}</span> },
        { key: 'e', label: 'Next number', render: (n: any) => <strong className="mono">{n.example}</strong> },
        { key: 'u', label: 'In use', render: (n: any) => n.used ? 'Yes' : 'Not yet' },
        { key: 'a', label: '', render: (n: any) => q.data.canChange ? <Button size="sm" variant="outline" onClick={() => setChange({ target: 'numbering', key: n.key, title: n.key, value: { prefix: n.prefix, padding: n.padding }, risk: 'medium' })}>Change format</Button> : null }]} /></Card>
      <Note>{q.data.note}</Note></div>}</Load></>;
}

export function ModulesPage() {
  const q = useR('modules');
  const [change, setChange] = useState<ChangeSpec | null>(null);
  return <>{T('Modules', 'Switch business modules on or off for the organization. Disabling removes a module for everyone — navigation, API, search and Business AI — and always needs approval. Records are kept.')}
    {change && <ChangeDialog spec={change} onClose={() => setChange(null)} />}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results.map((m: any) => ({ ...m, id: m.key }))} columns={[
      { key: 'n', label: 'Module', render: (m: any) => m.path && m.enabled ? <Link to={m.path}>{m.name}</Link> : m.name },
      { key: 's', label: 'Status', render: (m: any) => <Status value={m.enabled ? 'approved' : 'rejected'} label={m.core ? 'Core — always on' : m.enabled ? 'Enabled' : 'Disabled'} /> },
      { key: 'd', label: 'Depends on', render: (m: any) => <span className="xs">{m.dependsOn.join(', ') || '—'}</span> },
      { key: 'u', label: 'Used by', render: (m: any) => <span className="xs">{m.usedBy.join(', ') || '—'}</span> },
      { key: 'r', label: 'Last change', render: (m: any) => m.changedAt ? <span className="xs">{m.reason} · {m.changedBy}</span> : '' },
      { key: 'a', label: '', render: (m: any) => m.core ? null : m.pending ? <Status value="pending" label="Change pending" /> : q.data.canManage ?
        <Button size="sm" variant="outline" onClick={() => setChange({ target: 'module', key: m.key, title: m.name, value: !m.enabled, risk: 'high' })}>{m.enabled ? 'Disable' : 'Enable'}</Button> : null }]} /></Card>}</Load></>;
}

function FlagToggle({ d, refresh }: { d: any; refresh: () => void }) {
  const toast = useToast();
  const all = useRefresh();
  const [rollout, setRollout] = useState<number>(d.rollout ?? 100);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const send = async (enabled: boolean) => {
    setBusy(true);
    try {
      const r: any = await api.post(`flags/${d.id}/toggle`, { enabled, rollout, reason });
      toast(r.status === 'applied' ? (enabled ? 'Flag updated' : 'Flag switched off') : 'Sent for approval'); refresh(); all(); setReason('');
    } catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(false); }
  };
  if (d.status !== 'active') return null;
  return <div className="stack">
    <p className="small">Currently <strong>{d.enabled ? `on for ${d.rollout}%` : 'off'}</strong>{d.expired && <> · <Status value="pending" label="Past its removal date" /></>}</p>
    <div className="grid grid--2">
      <div className="field"><label className="field__label" htmlFor="fl-roll">Rollout %</label>
        <input id="fl-roll" className="field__input" type="number" min={0} max={100} value={rollout} onChange={(e) => setRollout(Number(e.target.value))} /></div>
      <div className="field"><label className="field__label" htmlFor="fl-reason">Reason</label>
        <input id="fl-reason" className="field__input" value={reason} onChange={(e) => setReason(e.target.value)} /></div></div>
    <div className="row"><Button size="sm" loading={busy} disabled={!reason.trim()} onClick={() => void send(true)}>{d.enabled ? 'Update rollout' : 'Turn on'}</Button>
      {d.enabled && <Button size="sm" variant="outline" loading={busy} disabled={!reason.trim()} onClick={() => void send(false)}>Turn off now</Button>}</div>
    <Note>{d.note}</Note></div>;
}

export function FlagsPage() {
  return <Reg kind="flags" title="Feature flags" desc="Roll features out gradually by percentage or to specific regions, locations, departments or people. Turning a flag off is immediate."
    extra={(d, r) => <FlagToggle d={d} refresh={r} />} />;
}

export function DirectoryPage() {
  const q = useR('settings');
  return <>{T('Module settings', 'Business modules own their settings. Administration links to them rather than copying them, so there’s one place for each rule.')}
    <Load q={q}>{() => <div className="grid grid--3">{q.data.directory.map((m: any) => <Link key={m.module} to={m.path} className="card card--link">
      <div className="card__body"><strong>{m.label}</strong><p className="xs muted">{m.description}</p></div></Link>)}</div>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Customization
// ---------------------------------------------------------------------------------------------------------------------
export function CustomFieldsPage() {
  return <Reg kind="custom-fields" title="Custom fields" desc="Extra fields on business records. Each is approved before use (never by the person who requested it) and deprecated rather than deleted, so history stays readable." />;
}

function PicklistValues({ d, refresh }: { d: any; refresh: () => void }) {
  const toast = useToast();
  const [value, setValue] = useState('');
  const [label, setLabel] = useState('');
  const run = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast(ok); refresh(); } catch (e) { toast(apiMessage(e), 'error'); } };
  return <div className="stack">
    <DataTable rows={d.values ?? []} empty="No values yet" columns={[
      { key: 'v', label: 'Value', render: (v: any) => <span className="mono small">{v.value}</span> }, { key: 'l', label: 'Label', render: (v: any) => v.label },
      { key: 's', label: 'Status', render: (v: any) => <Status value={v.active ? 'approved' : 'draft'} label={v.active ? 'Active' : 'Inactive'} /> },
      { key: 'u', label: 'In use', render: (v: any) => v.inUse ? 'Yes' : 'No' },
      { key: 'a', label: '', render: (v: any) => <div className="row">
        <Button size="sm" variant="outline" onClick={() => void run(() => api.patch(`picklist-values/${v.id}`, { active: !v.active }), v.active ? 'Deactivated' : 'Reactivated')}>{v.active ? 'Deactivate' : 'Reactivate'}</Button>
        {!v.inUse && <Button size="sm" variant="ghost" onClick={() => void run(() => api.del(`picklist-values/${v.id}`), 'Removed')}>Remove</Button>}</div> }]} />
    <div className="row">
      <input className="field__input" placeholder="value (e.g. sez)" value={value} onChange={(e) => setValue(e.target.value)} aria-label="Value" />
      <input className="field__input" placeholder="Label" value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Label" />
      <Button size="sm" disabled={!value || !label} onClick={() => void run(async () => { await api.post(`picklists/${d.id}/values`, { value, label }); setValue(''); setLabel(''); }, 'Value added')}>Add</Button></div>
    <Note>Values that records use can only be deactivated, never removed.</Note></div>;
}

export function PicklistsPage() {
  return <Reg kind="picklists" title="Picklists" desc="Governed lists of values used by custom fields." extra={(d, r) => <PicklistValues d={d} refresh={r} />} />;
}

export function LayoutsPage() {
  return <Reg kind="layouts" title="Form layouts" desc="Sections and field order for record forms. Layouts only arrange known fields — they never change who can see what." />;
}

// ---------------------------------------------------------------------------------------------------------------------
// Platform
// ---------------------------------------------------------------------------------------------------------------------
export function HealthPage() {
  const q = useR('health', {}, { poll: 60_000 });
  return <>{T('System health', 'Live checks of the platform, storage, cache, queues and scheduled jobs.', <Button variant="outline" size="sm" loading={q.isFetching} onClick={() => void q.refetch()}>Re-check</Button>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Overall', value: humanize(d.status), tone: d.status === 'ok' ? 'good' : 'alert' }, { label: 'Environment', value: humanize(d.environment) },
        ...(d.disk?.freeGb != null ? [{ label: 'Storage free', value: `${d.disk.freeGb} GB`, hint: `${d.disk.freePct}% of ${d.disk.totalGb} GB`, tone: d.disk.freeGb < 5 ? 'alert' : undefined }] : []),
        { label: 'Active sessions', value: d.activeSessions }] as any} />
      <Card title="Checks" flush foot={<span className="muted">Checked {fmtDateTime(d.checkedAt)}</span>}><DataTable rows={d.checks.map((c: any) => ({ ...c, id: c.key }))} columns={[
        { key: 'l', label: 'Check', render: (c: any) => <strong>{c.label}</strong> }, { key: 'd', label: 'Detail', render: (c: any) => <span className="small muted">{c.detail}</span> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={HEALTH_TONE[c.status] ?? 'draft'} label={humanize(c.status)} /> }]} /></Card>
      <Card title="Queues" flush><DataTable rows={d.queues.map((x: any) => ({ ...x, id: x.key }))} empty="No queues" columns={[
        { key: 'l', label: 'Queue', render: (x: any) => <Link to={x.link}>{x.label}</Link> }, { key: 'w', label: 'Waiting', render: (x: any) => x.waiting }]} /></Card>
    </div>; }}</Load></>;
}

export function JobsPage() {
  const q = useR('jobs');
  const toast = useToast();
  const [busy, setBusy] = useState('');
  const run = async (name: string) => {
    setBusy(name);
    try { const r: any = await api.post(`jobs/${name}/run`); toast(r.status === 'succeeded' ? `${name} finished` : `${name} failed`, r.status === 'succeeded' ? undefined : 'error'); void q.refetch(); }
    catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); }
  };
  return <>{T('Jobs & queues', 'Scheduled background jobs: when they last ran and how it went. Run one now when you need to.', <Link className="btn btn--outline" to={`${ROOT}/job-runs`}>Run history</Link>)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.jobs.map((j: any) => ({ ...j, id: j.job }))} columns={[
      { key: 'j', label: 'Job', render: (j: any) => <span className="mono small">{j.job}</span> },
      { key: 'l', label: 'Last run', render: (j: any) => j.lastRun ? fmtDateTime(j.lastRun) : 'Not recorded' },
      { key: 's', label: 'Result', render: (j: any) => j.status ? <Status value={j.status === 'succeeded' ? 'approved' : j.status === 'failed' ? 'rejected' : 'pending'} label={humanize(j.status)} /> : '' },
      { key: 'd', label: 'Duration', render: (j: any) => j.durationSeconds != null ? `${j.durationSeconds}s` : '' },
      { key: 'm', label: 'Summary', render: (j: any) => <span className="xs">{j.summary}</span> },
      { key: 'a', label: '', render: (j: any) => q.data.canRun ? <Button size="sm" variant="outline" loading={busy === j.job} onClick={() => void run(j.job)}>Run now</Button> : null }]} /></Card>}</Load></>;
}

export function JobRunsPage() { return <Reg kind="job-runs" title="Job run history" desc="Every recorded run of a scheduled or manual job." />; }
export function MaintenancePage() {
  return <Reg kind="maintenance" title="Maintenance" desc="Planned and emergency maintenance. People see the message ahead of time; read-only windows pause changes for everyone except maintenance administrators." />;
}
export function CredentialsPage() {
  return <Reg kind="credentials" title="Certificates & credentials" desc="Where each secret lives, who owns it, when it expires and when it’s due for rotation. Secrets themselves stay in the server’s secret store — never here."
    extra={(d) => d.daysToExpiry != null || d.rotationDueIn != null ? <p className="small">{d.daysToExpiry != null && <>{d.daysToExpiry < 0 ? `Expired ${-d.daysToExpiry} day(s) ago` : `Expires in ${d.daysToExpiry} day(s)`}. </>}
      {d.rotationDueIn != null && (d.rotationDueIn <= 0 ? 'Rotation is overdue.' : `Rotation due in ${d.rotationDueIn} day(s).`)}</p> : null} />;
}

export function DiagnosticsPage() {
  const q = useR('diagnostics');
  return <>{T('Diagnostics', 'Versions, environment and migrations — safe to share with support. Never includes secrets, keys or connection details.')}
    <Load q={q}>{() => { const d = q.data; return <Card><dl className="kv">
      <dt>Environment</dt><dd>{humanize(d.environment)}{d.debug && ' · debug on'}</dd><dt>Python / Django</dt><dd>{d.python} / {d.django}</dd>
      <dt>Database</dt><dd>{d.database}</dd><dt>Server time</dt><dd>{fmtDateTime(d.serverTime)} ({d.timeZone})</dd>
      <dt>Pending migrations</dt><dd>{d.pendingMigrations.length ? d.pendingMigrations.join(', ') : 'None'}</dd>
      <dt>Modules</dt><dd>{d.modules.live} live{d.modules.disabled.length ? ` · disabled: ${d.modules.disabled.join(', ')}` : ''}</dd>
      <dt>Permissions</dt><dd>{d.permissions}</dd><dt>Cache / email</dt><dd>{d.cache} / {d.emailBackend}</dd>
      {d.storage?.freeGb != null && <><dt>Storage</dt><dd>{d.storage.freeGb} GB free of {d.storage.totalGb} GB</dd></>}
      <dt>Jobs</dt><dd className="xs mono">{d.jobs.join(' · ')}</dd></dl></Card>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Governance: export / import / drift, history, search
// ---------------------------------------------------------------------------------------------------------------------
export function ConfigurationPage() {
  const toast = useToast();
  const drift = useR('configuration/drift');
  const [text, setText] = useState('');
  const [check, setCheck] = useState<any>(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState('');
  const refresh = useRefresh();
  const download = async (id: string, number: string) => {
    const b: any = await api.blob(`snapshots/${id}/download`);
    const url = URL.createObjectURL(b); const a = document.createElement('a'); a.href = url; a.download = `${number}.json`; a.click(); URL.revokeObjectURL(url);
  };
  const exp = async (baseline: boolean) => {
    setBusy(baseline ? 'baseline' : 'export');
    try { const r: any = await api.post('configuration/export', { baseline }); toast(baseline ? 'Baseline saved' : `Exported ${r.number}`); if (!baseline) await download(r.id, r.number); refresh(); }
    catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); }
  };
  const parsed = useMemo(() => { try { return text.trim() ? JSON.parse(text) : null; } catch { return undefined; } }, [text]);
  const validate = async () => { setBusy('validate'); try { setCheck(await api.post('configuration/import/validate', { data: parsed })); } catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); } };
  const submit = async () => {
    setBusy('submit');
    try { await api.post('configuration/import/submit', { data: parsed, reason }); toast('Import sent for approval'); setText(''); setCheck(null); setReason(''); refresh(); }
    catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); }
  };
  return <>{T('Export, import & drift', 'Move configuration between environments safely. Exports never contain secrets; imports are validated first and always need approval.',
    <div className="row"><Button variant="outline" loading={busy === 'baseline'} onClick={() => void exp(true)}>Save as baseline</Button>
      <Button loading={busy === 'export'} onClick={() => void exp(false)}>Export configuration</Button></div>)}
    <div className="stack">
      <Load q={drift}>{() => <Card title="Drift from baseline" flush foot={drift.data.baseline ? <span className="muted">Baseline {drift.data.baseline.number} · {drift.data.baseline.name} · {fmtDateTime(drift.data.baseline.createdAt)}</span> : undefined}>
        {!drift.data.baseline ? <div className="card__body"><Note>No baseline yet. Save one to detect configuration drift.</Note></div> :
          <DataTable rows={drift.data.differences.map((x: any, i: number) => ({ ...x, id: String(i) }))} empty="No drift — configuration matches the baseline" columns={[
            { key: 's', label: 'Area', render: (x: any) => humanize(x.section) }, { key: 'i', label: 'Item', render: (x: any) => <span className="mono small">{x.item}</span> },
            { key: 'c', label: 'Change', render: (x: any) => <Status value={x.change === 'changed' ? 'pending' : x.change === 'added' ? 'approved' : 'rejected'} label={humanize(x.change)} /> },
            { key: 'b', label: 'Baseline', render: (x: any) => <span className="xs">{fmtVal(x.baseline)}</span> }, { key: 'n', label: 'Now', render: (x: any) => <span className="xs">{fmtVal(x.current)}</span> }]} />}</Card>}</Load>
      <Card title="Import configuration">
        <div className="stack">
          <textarea className="field__input mono" rows={6} value={text} onChange={(e) => { setText(e.target.value); setCheck(null); }} placeholder="Paste an exported configuration (JSON)" aria-label="Configuration JSON" />
          {parsed === undefined && <Alert tone="error">That isn’t valid JSON.</Alert>}
          <div><Button variant="outline" disabled={!parsed} loading={busy === 'validate'} onClick={() => void validate()}>Validate (dry run)</Button></div>
          {check && <>{check.errors.length > 0 && <Alert tone="error"><ul className="small">{check.errors.map((e: string) => <li key={e}>{e}</li>)}</ul></Alert>}
            <DataTable rows={check.changes.map((c: any, i: number) => ({ ...c, id: String(i) }))} empty="Nothing would change" columns={[
              { key: 't', label: 'Item', render: (c: any) => `${humanize(c.target)} · ${c.key}` }, { key: 'f', label: 'Now', render: (c: any) => fmtVal(c.from) },
              { key: 'v', label: 'After import', render: (c: any) => <strong>{fmtVal(c.value)}</strong> }]} />
            {check.valid && check.changes.length > 0 && <div className="row">
              <input className="field__input" placeholder="Reason" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason" />
              <Button disabled={!reason.trim()} loading={busy === 'submit'} onClick={() => void submit()}>Submit for approval</Button></div>}</>}
          <Note>Only organization-level settings, feature flags and numbering formats are imported. Values scoped to regions, locations or people refer to records of the source environment and are skipped.</Note>
        </div></Card>
      <Card title="Snapshots"><Register api={api} kind="snapshots" title="" qk={K} /></Card>
    </div></>;
}

export function HistoryPage() {
  const q = useR('history');
  return <>{T('Change history', 'Every administrative action on configuration records.', q.data?.auditPath ? <Link className="btn btn--outline" to={q.data.auditPath}>Full audit log</Link> : undefined)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results.map((e: any, i: number) => ({ ...e, id: String(i) }))} empty="Nothing recorded yet" columns={[
      { key: 'a', label: 'When', render: (e: any) => fmtDateTime(e.at) }, { key: 't', label: 'Record', render: (e: any) => humanize(e.type) },
      { key: 'k', label: 'What', render: (e: any) => <>{humanize(e.kind)}{e.to && <> → <Status value={e.to} label={humanize(e.to)} /></>}</> },
      { key: 'r', label: 'Reason', render: (e: any) => <span className="xs">{e.reason}</span> }, { key: 'b', label: 'By', render: (e: any) => e.by }]} /></Card>}</Load></>;
}

export function SearchPage() {
  const [params, setParams] = useSearchParams();
  const qs = params.get('q') ?? '';
  const [text, setText] = useState(qs);
  const q = useR('search', { q: qs }, { enabled: qs.length >= 2 });
  const nav = useNavigate();
  return <>{T('Search settings', 'Find any setting, feature flag, module setting or administration page.')}
    <form className="row" onSubmit={(e) => { e.preventDefault(); setParams({ q: text }); }}>
      <input className="field__input" autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. fiscal, currency, maintenance" aria-label="Search settings" style={{ maxWidth: 420 }} />
      <Button type="submit">Search</Button></form>
    {qs.length >= 2 && <Load q={q}>{() => <Card flush><DataTable rows={q.data.results.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No matches" onRow={(r: any) => nav(r.path)} columns={[
      { key: 't', label: 'Result', render: (r: any) => <Link to={r.path}>{r.title}</Link> }, { key: 's', label: '', render: (r: any) => <span className="xs muted">{r.subtitle}</span> },
      { key: 'k', label: 'Type', render: (r: any) => humanize(r.type) }]} /></Card>}</Load>}</>;
}
