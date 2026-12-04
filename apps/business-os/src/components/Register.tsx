/* eslint-disable @typescript-eslint/no-explicit-any */
/**
 * The shared register screen. A module's backend declares a register (fields, columns, status flow, permissions) and this
 * renders it: search, filters, paging, CSV export, create / edit forms, the record drawer with its history, and the status
 * actions the signed-in person is allowed to take. Nothing here decides access — the API filters and checks every call.
 */
import { Fragment, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import type { OSModuleApi } from '@click/api';
import { fmtDate, fmtDateTime, humanize } from '../lib/format';
import { DataTable, FormDialog, type FieldSpec } from './forms';
import { DownloadButton, useAction } from './ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status } from './ui';

const camel = (s: string) => s.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase());
export const regTone = (s?: string | null) => (!s ? 'pending' : ['active', 'approved', 'accepted', 'completed', 'closed', 'effective', 'compliant', 'validated', 'verified',
  'executed', 'resolved', 'passed', 'pass', 'realized', 'done', 'green', 'published', 'signed', 'issued', 'final'].includes(s) ? 'approved'
  : ['rejected', 'cancelled', 'failed', 'fail', 'overdue', 'breached', 'ineffective', 'non_compliant', 'critical', 'red', 'expired', 'terminated', 'blocked', 'reopened',
    'declined'].includes(s) ? 'rejected' : 'pending');

function toSpec(f: any): FieldSpec {
  const type = ({ money: 'number', int: 'number', number: 'number', datetime: 'datetime-local', fk: 'select', user: 'select', list: 'textarea', json: 'textarea' } as any)[f.type] ?? f.type;
  return { name: f.name, label: f.label, type, required: f.required, half: f.half, hint: f.type === 'list' ? (f.hint || 'One per line') : f.hint, options: f.options ?? undefined };
}
function initialFrom(fields: any[], values: Record<string, any>) {
  const out: Record<string, any> = {};
  fields.forEach((f) => {
    const v = values[camel(f.name)];
    if (v === null || v === undefined) return;
    out[f.name] = f.type === 'datetime' ? String(v).slice(0, 16) : f.type === 'list' ? (v as string[]).join('\n') : f.type === 'json' ? JSON.stringify(v, null, 1) : v;
  });
  return out;
}
function shown(v: any, type: string) {
  if (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) return '—';
  if (type === 'date') return fmtDate(v);
  if (type === 'datetime') return fmtDateTime(v);
  if (type === 'checkbox') return v ? 'Yes' : 'No';
  if (Array.isArray(v)) return v.map((x) => (typeof x === 'string' ? humanize(x) : JSON.stringify(x))).join(', ');
  if (typeof v === 'object') return <span className="mono xs">{JSON.stringify(v)}</span>;
  return String(v);
}
export function cell(v: any) {
  if (v === null || v === undefined || v === '') return '—';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (Array.isArray(v)) return v.join(', ');
  if (typeof v === 'object') return v.label ?? JSON.stringify(v);
  if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(v)) return fmtDateTime(v);
  if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)) return fmtDate(v);
  return String(v);
}

export function Register({ api, kind, title, desc, base = {}, qk, actions, renderExtra, initial }: {
  api: OSModuleApi; kind: string; title?: string; desc?: React.ReactNode; base?: Record<string, any>; qk: unknown[]; actions?: React.ReactNode;
  renderExtra?: (d: any, refresh: () => void) => React.ReactNode; initial?: Record<string, any>;
}) {
  const [params, setParams] = useSearchParams();
  const open = params.get('open');
  const [f, setF] = useState<Record<string, any>>({ q: '', page: 1 });
  const meta = useQuery<any>({ queryKey: [...qk, 'meta', kind], queryFn: () => api.get(`r/${kind}/meta`), staleTime: 60_000 });
  const list = useQuery<any>({ queryKey: [...qk, 'list', kind, base, f], queryFn: () => api.get(`r/${kind}`, { ...base, ...f, q: f.q || undefined }) });
  const [creating, setCreating] = useState(false);
  if (meta.isPending) return <Card><LoadingRows /></Card>;
  if (meta.error) return <QueryError error={meta.error} onRetry={() => void meta.refetch()} />;
  const m = meta.data;
  const createFields = m.fields.filter((x: any) => x.create && !(x.name in base));
  return <div className="stack">
    {title !== undefined && <div className="row row--between row--wrap"><div><h3>{title || m.label}</h3>{(desc || m.description) && <p className="small muted">{desc || m.description}</p>}</div>
      <div className="row">{actions}<DownloadButton api={api} path={`r/${kind}`} query={base} filename={`${kind}.csv`} />
        {m.canCreate && <Button onClick={() => setCreating(true)}><Icon name="plus" size={16} />New</Button>}</div></div>}
    {title === undefined && m.canCreate && <div className="row">{actions}<Button size="sm" onClick={() => setCreating(true)}><Icon name="plus" size={16} />Add {m.label.toLowerCase()}</Button></div>}
    <Card flush>
      <div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Search number or title" aria-label={`Search ${m.label}`} /></div>
        {m.filters.map((fl: any) => <select key={fl.name} className="field__input" aria-label={fl.label} value={f[fl.name] ?? ''} onChange={(e) => setF({ ...f, [fl.name]: e.target.value || undefined, page: 1 })}>
          <option value="">{`Any ${fl.label.toLowerCase()}`}</option>{fl.options.map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>)}</div>
      {list.isPending ? <LoadingRows /> : list.error ? <QueryError error={list.error} onRetry={() => void list.refetch()} /> : <>
        <DataTable rows={list.data.results} onRow={(r: any) => setParams({ ...Object.fromEntries(params), open: r.id })} empty={`No ${m.label.toLowerCase()} yet`}
          emptyMessage={f.q ? 'No results for this search.' : undefined} columns={[
            { key: 'n', label: 'Record', render: (r: any) => <><strong>{r.title}</strong>{r.number && <div className="xs muted mono">{r.number}</div>}</> },
            ...m.columns.map((c: any, i: number) => ({ key: c.key, label: c.label, render: (r: any) => cell(r.cells[i]) })),
            ...(list.data.results.some((r: any) => r.status) ? [{ key: 'st', label: 'Status', render: (r: any) => <Status value={regTone(r.status)} label={r.statusLabel} /> }] : [])]} />
        <Pager page={list.data.page} hasNext={list.data.hasNext} count={list.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}
    </Card>
    {open && <RecordDrawer api={api} kind={kind} id={open} qk={qk} meta={m} renderExtra={renderExtra} onClose={() => { const n = Object.fromEntries(params); delete n.open; setParams(n); }} />}
    {creating && <FormDialog title={`New ${m.label.toLowerCase()}`} wide={createFields.length > 6} initial={initial} fields={createFields.map(toSpec)} onClose={() => setCreating(false)}
      onSubmit={(v) => api.post(`r/${kind}`, { ...base, ...v })} onDone={(r: any) => { void list.refetch(); setParams({ ...Object.fromEntries(params), open: r.id }); }} />}
  </div>;
}

export function RecordDrawer({ api, kind, id, qk, meta, onClose, renderExtra }: {
  api: OSModuleApi; kind: string; id: string; qk: unknown[]; meta: any; onClose: () => void; renderExtra?: (d: any, refresh: () => void) => React.ReactNode;
}) {
  const q = useQuery<any>({ queryKey: [...qk, 'rec', kind, id], queryFn: () => api.get(`r/${kind}/${id}`) });
  const [editing, setEditing] = useState(false);
  const [move, setMove] = useState<any>(null);
  const go = useAction((v: { to: string; reason?: string }) => api.post(`r/${kind}/${id}/to/${v.to}`, { reason: v.reason }), [qk], 'Updated');
  const d = q.data;
  return <Dialog title={d ? `${d.title}${d.number ? ` · ${d.number}` : ''}` : meta.label} wide onClose={onClose}>
    {q.isPending ? <LoadingRows /> : q.error ? <QueryError error={q.error} onRetry={() => void q.refetch()} /> : <div className="stack">
      <div className="row row--wrap">{d.status && <Status value={regTone(d.status)} label={d.statusLabel} />}
        {d.next.map((n: any) => <Button key={n.to} size="sm" variant="outline" loading={go.isPending}
          onClick={() => (n.reason ? setMove(n) : go.mutate({ to: n.to }))}>{n.label}</Button>)}
        {d.canEdit && <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>Edit</Button>}</div>
      {go.error && <Alert tone="error">Couldn’t change the status.</Alert>}
      <Card title="Details"><dl className="kv">{d.display.map((x: any) => <Fragment key={x.label}><dt>{x.label}</dt><dd>{shown(x.value, x.type)}</dd></Fragment>)}</dl></Card>
      {renderExtra?.(d, () => void q.refetch())}
      {d.history.length > 0 && <Card title="History" flush><DataTable rows={d.history.map((h: any, i: number) => ({ ...h, id: String(i) }))} columns={[
        { key: 'a', label: 'When', render: (h: any) => <span className="xs">{fmtDateTime(h.at)}</span> }, { key: 'b', label: 'By', render: (h: any) => h.by },
        { key: 'c', label: 'What', render: (h: any) => h.kind === 'status' ? `${humanize(h.from || 'new')} → ${humanize(h.to)}` : humanize(h.kind) },
        { key: 'd', label: 'Reason / change', render: (h: any) => <span className="xs">{h.reason || '—'}</span> }]} /></Card>}
    </div>}
    {editing && d && <FormDialog title={`Edit ${meta.label.toLowerCase()}`} wide fields={meta.fields.filter((x: any) => x.edit).map(toSpec)} initial={initialFrom(meta.fields, d.values)}
      onClose={() => setEditing(false)} onSubmit={(v) => api.patch(`r/${kind}/${id}`, v)} onDone={() => void q.refetch()} />}
    {move && <FormDialog title={move.label} fields={[{ name: 'reason', label: 'Reason', type: 'textarea', required: true }]} onClose={() => setMove(null)}
      onSubmit={(v: any) => api.post(`r/${kind}/${id}/to/${move.to}`, { reason: v.reason })} onDone={() => void q.refetch()} />}
  </Dialog>;
}
