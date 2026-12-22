/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 20 — Documents & Knowledge: controlled documents (numbers, versions, classification, approval, publishing),
 * the knowledge base and SOPs, Ask Knowledge (approved sources only), policies from GRC, the business glossary, records
 * with retention, legal holds and approved disposition, permission-aware search, templates and administration.
 * Readers always see the published version; a revision stays a draft until it is approved and published. */
import { useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, useToast } from '@click/ui';
import { apiMessage, knowledgeApi } from '../../lib/api';
import { fmtDate, fmtDateTime, fmtNumber, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle, useAction } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Alert, Card, Dialog, LoadingRows, QueryError, Status } from '../../components/ui';

const api = knowledgeApi;
const K = ['os', 'knowledge'];
const ROOT = '/documents';
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Documents & Knowledge" root={ROOT} title={title} desc={desc} actions={actions} />;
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
function Reg({ kind, title, desc, extra, base, actions }: { kind: string; title: string; desc: React.ReactNode; extra?: (d: any, refresh: () => void) => React.ReactNode;
  base?: Record<string, any>; actions?: React.ReactNode }) {
  return <>{T(title, desc, actions)}<Register api={api} kind={kind} title="" qk={K} base={base} renderExtra={extra ? (d, r) => extra(flat(d), r) : undefined} /></>;
}
const CLASS_TONE: Record<string, string> = { public: 'approved', internal: 'approved', confidential: 'pending', restricted: 'rejected', highly_restricted: 'rejected' };
const Cls = ({ v }: { v: string }) => <Status value={CLASS_TONE[v] ?? 'pending'} label={humanize(v)} />;
const docLink = (id: string) => `${ROOT}/library?open=${id}`;

async function openBlob(path: string, query: Record<string, any> = {}) {
  const b = await api.blob(path, query);
  const u = URL.createObjectURL(b);
  window.open(u, '_blank', 'noopener');
  setTimeout(() => URL.revokeObjectURL(u), 60_000);
}

export function DocumentsLayout() { return <ModuleShell api={api} label="Documents & Knowledge" root={ROOT} icon="book" />; }

// ---------------------------------------------------------------------------------------------------------------------
// Home and upload
// ---------------------------------------------------------------------------------------------------------------------
function DocRows({ rows, empty }: { rows: any[]; empty: string }) {
  return <DataTable rows={rows ?? []} empty={empty} columns={[
    { key: 't', label: 'Document', render: (d: any) => <><Link to={docLink(d.id)}>{d.title}</Link><div className="xs muted">{d.number} · {d.type}{d.version ? ` · v${d.version}` : ''}</div></> },
    { key: 's', label: 'Status', render: (d: any) => <Status value={d.status === 'published' ? 'approved' : 'pending'} label={d.statusLabel} /> },
    { key: 'c', label: 'Class', render: (d: any) => <Cls v={d.classification} /> },
    { key: 'u', label: 'Updated', render: (d: any) => fmtDate(d.updatedAt ?? d.expiresOn) }]} />;
}

function UploadDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const types = useR('r/types', { status: 'active', pageSize: 200 }, open);
  const file = useRef<HTMLInputElement>(null);
  const [form, setForm] = useState<any>({ classification: '' });
  const [res, setRes] = useState<any>(null);
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  if (!open) return null;
  const submit = async () => {
    const files = Array.from(file.current?.files ?? []);
    if (!files.length || !form.doc_type_id) { toast('Choose a document type and at least one file.', 'error'); return; }
    const fd = new FormData();
    files.forEach((f) => fd.append('file', f));
    Object.entries(form).forEach(([k, v]) => { if (v) fd.append(k, String(v)); });
    setBusy(true);
    try { setRes(await api.post('upload', fd)); } catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(false); }
  };
  return <Dialog title="Upload documents" onClose={() => { setRes(null); onClose(); }}>
      {res ? <div className="stack">
        <Alert tone="success">{res.results.length} document(s) added as drafts.</Alert>
        {res.results.map((d: any) => <div key={d.id} className="small"><Link to={docLink(d.id)} onClick={onClose}>{d.number} · {d.title}</Link>
          {d.possibleDuplicates?.length > 0 && <div className="text-danger xs">Possible duplicate of {d.possibleDuplicates.map((x: any) => `${x.number} (${x.match})`).join(', ')} — nothing was removed; decide in the document.</div>}</div>)}
        {res.errors?.map((e: any) => <Alert key={e.file} tone="error">{e.file}: {e.error}</Alert>)}
        <div className="row"><Button onClick={() => { setRes(null); onClose(); }}>Done</Button></div></div>
        : <div className="stack">
          <label className="field"><span className="field__label">Document type</span>
            <select className="field__input" value={form.doc_type_id ?? ''} onChange={(e) => setForm({ ...form, doc_type_id: e.target.value })}>
              <option value="">Choose…</option>{(types.data?.results ?? []).map((t: any) => <option key={t.id} value={t.id}>{t.title} ({t.number})</option>)}</select></label>
          <label className="field"><span className="field__label">Title (single file)</span><input className="field__input" value={form.title ?? ''} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
          <label className="field"><span className="field__label">Classification</span>
            <select className="field__input" value={form.classification} onChange={(e) => setForm({ ...form, classification: e.target.value })}>
              <option value="">Type default</option>{['public', 'internal', 'confidential', 'restricted', 'highly_restricted'].map((c) => <option key={c} value={c}>{humanize(c)}</option>)}</select></label>
          <label className="field"><span className="field__label">Tags (comma separated)</span><input className="field__input" value={form.tags ?? ''} onChange={(e) => setForm({ ...form, tags: e.target.value })} /></label>
          <label className="field"><span className="field__label">Files — PDF, images, Word (.docx) or text; up to 20</span>
            <input ref={file} type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp,.docx,.txt,.md,.csv" className="field__input" /></label>
          <Note>Files are checked by their content, hashed for integrity and compared against documents you can see for duplicates. New documents start as drafts.</Note>
          <div className="row"><Button loading={busy} onClick={submit}>Upload</Button><Button variant="outline" onClick={onClose}>Cancel</Button></div>
        </div>}
    </Dialog>;
}

export function DocumentsHome() {
  const q = useR('home');
  const [up, setUp] = useState(false);
  return <>{T('Documents & Knowledge', 'Authoritative documents, approved knowledge and official records — with owners, versions, classification and lifecycle.',
    <div className="row"><Link className="btn btn--outline" to={`${ROOT}/ask`}>Ask Knowledge</Link>{q.data?.canCreate && <Button onClick={() => setUp(true)}>Upload</Button>}</div>)}
    <UploadDialog open={up} onClose={() => { setUp(false); void q.refetch(); }} />
    <Load q={q}>{() => { const d = q.data; const k = d.kpis; return <div className="stack">
      <Kpis items={[{ label: 'Documents', value: fmtNumber(k.total) }, { label: 'Published', value: fmtNumber(k.published) }, { label: 'Added in 30 days', value: k.recent },
        { label: 'In review', value: k.inReview }, { label: 'Ready to publish', value: k.awaitingPublish }, { label: 'Review due', value: k.reviewDue, tone: k.reviewDue ? 'warning' : undefined },
        { label: 'Expiring', value: k.expiring, tone: k.expiring ? 'warning' : undefined }, { label: 'Expired', value: k.expired, tone: k.expired ? 'danger' : undefined },
        { label: 'Knowledge articles', value: k.articles }] as any} />
      <div className="grid grid--2">
        <Card title="My work" flush>
          <DocRows rows={[...d.myWork.drafts, ...d.myWork.expiring]} empty="No drafts or expiring documents" />
          {d.myWork.reviews.length > 0 && <div className="card__body small">Reviews for you: {d.myWork.reviews.map((r: any) => <div key={r.id}><Link to={`${ROOT}/reviews?open=${r.id}`}>{r.number}</Link> {r.document} · due {fmtDate(r.due)}</div>)}</div>}
          {d.myWork.requests.length > 0 && <div className="card__body small">Requested from you: {d.myWork.requests.map((r: any) => <div key={r.id}><Link to={`${ROOT}/requests?open=${r.id}`}>{r.number}</Link> {r.title}{r.due ? ` · due ${fmtDate(r.due)}` : ''}</div>)}</div>}
          {d.myWork.needsMetadata.length > 0 && <div className="card__body xs muted">{d.myWork.needsMetadata.length} of your documents need a description or department.</div>}
        </Card>
        <Card title="Recently published" flush><DocRows rows={d.recentlyPublished} empty="Nothing published yet" /></Card>
        <Card title="Shared with me" flush><DocRows rows={d.sharedWithMe} empty="Nothing shared with you" /></Card>
        <Card title="By classification"><dl className="kv">{Object.entries(d.byClassification).map(([c, n]) => <div key={c} style={{ display: 'contents' }}><dt><Cls v={c} /></dt><dd>{String(n)}</dd></div>)}</dl>
          {d.byType.length > 0 && <Note>Most common types: {d.byType.map((t: any) => `${t.docTypeName} (${t.n})`).join(', ')}</Note>}</Card>
        {d.records && <Card title="Records"><Kpis items={[{ label: 'Official records', value: d.records.records }, { label: 'Legal holds', value: d.records.holds },
          { label: 'Retention ending ≤ 90 days', value: d.records.retentionDue }, { label: 'Dispositions open', value: d.records.dispositions }] as any} />
          <Link className="small" to={`${ROOT}/records/dispositions`}>Dispositions →</Link></Card>}
        {d.storage && <Card title="Storage"><p className="small">{fmtNumber(d.storage.files)} files · {(d.storage.bytes / 1048576).toFixed(1)} MB</p></Card>}
      </div></div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Library with the document drawer
// ---------------------------------------------------------------------------------------------------------------------
function Preview({ d }: { d: any }) {
  const [ver, setVer] = useState<string>('');
  const p = useR(`documents/${d.id}/preview`, ver ? { version: ver } : {});
  const toast = useToast();
  return <Card title="Preview">
    {d.canSeeWorking && d.versions?.length > 1 && <select className="field__input" aria-label="Version" value={ver} onChange={(e) => setVer(e.target.value)} style={{ maxWidth: 220, marginBottom: 8 }}>
      <option value="">{d.publishedVersion ? `Published v${d.publishedVersion}` : 'Latest'}</option>
      {d.versions.map((v: any) => <option key={v.label} value={v.label}>v{v.label} · {v.stateLabel}</option>)}</select>}
    <Load q={p}>{() => { const x = p.data; if (!x.available) return <Note>{x.reason}</Note>; return <div className="stack">
      {!x.authoritative && <Alert tone="warning">This is v{x.version} ({humanize(x.state)}) — not the authoritative published version.</Alert>}
      {x.watermark && <div className="xs" style={{ color: 'var(--c-danger)', fontWeight: 600 }}>{x.watermark}</div>}
      {x.mode === 'text' && <pre className="small" style={{ whiteSpace: 'pre-wrap', maxHeight: 360, overflow: 'auto', background: 'var(--c-surface-2)', padding: 12, borderRadius: 6 }}>{x.text}</pre>}
      {x.mode !== 'text' && <Note>{x.fileName} · {x.contentType} · {fmtNumber(Math.round(x.size / 1024))} KB{x.reason ? ` — ${x.reason}` : ''}</Note>}
      <div className="row">
        {(x.mode === 'pdf' || x.mode === 'image') && <Button size="sm" variant="outline" onClick={() => openBlob(`documents/${d.id}/download`, { inline: 1, version: ver }).catch((e) => toast(apiMessage(e), 'error'))}>Open in browser</Button>}
        <Button size="sm" variant="outline" onClick={() => openBlob(`documents/${d.id}/download`, { version: ver }).catch((e) => toast(apiMessage(e), 'error'))}>Download</Button></div>
      <Note>Opening and downloading confidential documents is recorded in the audit log.</Note></div>; }}</Load></Card>;
}

function NewVersion({ d, refresh }: { d: any; refresh: () => void }) {
  const f = useRef<HTMLInputElement>(null);
  const [notes, setNotes] = useState('');
  const [major, setMajor] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  if (!d.canEdit) return null;
  const go = async () => {
    const file = f.current?.files?.[0];
    if (!file) return;
    const fd = new FormData(); fd.append('file', file); fd.append('notes', notes); if (major) fd.append('major', 'true');
    setBusy(true);
    try { const r: any = await api.post(`documents/${d.id}/upload`, fd); toast(`Version ${r.version} saved as a draft`); refresh(); }
    catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(false); }
  };
  return <Card title="New version">
    <div className="stack"><input ref={f} type="file" className="field__input" accept=".pdf,.png,.jpg,.jpeg,.webp,.docx,.txt,.md,.csv" />
      <input className="field__input" placeholder="What changed?" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={300} />
      <label className="small"><input type="checkbox" checked={major} onChange={(e) => setMajor(e.target.checked)} /> Major change (new major version)</label>
      <div className="row"><Button size="sm" loading={busy} onClick={go}>Upload version</Button></div>
      <Note>The published version stays authoritative until the new one is approved and published.</Note></div></Card>;
}

function Versions({ d }: { d: any }) {
  const [cmp, setCmp] = useState<{ a: string; b: string } | null>(null);
  const c = useR(`documents/${d.id}/compare`, cmp ?? {}, !!cmp);
  const labels = (d.versions ?? []).map((v: any) => v.label);
  return <Card title="Versions" flush>
    <DataTable rows={d.versions ?? []} empty="No versions yet" columns={[
      { key: 'v', label: 'Version', render: (v: any) => <strong>v{v.label}</strong> },
      { key: 's', label: 'State', render: (v: any) => <Status value={v.state === 'published' ? 'approved' : v.state === 'rejected' ? 'rejected' : 'pending'} label={v.stateLabel} /> },
      { key: 'a', label: 'Author / approver', render: (v: any) => <span className="xs">{v.author}{v.approvedBy ? ` · approved by ${v.approvedBy}` : ''}</span> },
      { key: 'n', label: 'Notes', render: (v: any) => <span className="xs">{v.notes}</span> },
      { key: 'h', label: 'SHA-256', render: (v: any) => <code className="xs">{v.sha256}</code> },
      { key: 't', label: 'When', render: (v: any) => fmtDateTime(v.at) }]} />
    {d.canSeeWorking && labels.length > 1 && <div className="card__body row">
      <Button size="sm" variant="outline" onClick={() => setCmp({ a: labels[1], b: labels[0] })}>Compare v{labels[1]} → v{labels[0]}</Button></div>}
    {cmp && <div className="card__body"><Load q={c}>{() => <div className="stack">
      <div className="small">+{c.data.added} / −{c.data.removed} lines{c.data.sameFile ? ' · identical file' : ''}</div>
      {Object.keys(c.data.metadata).length > 0 && <div className="xs">Metadata changed: {Object.keys(c.data.metadata).join(', ')}</div>}
      <pre className="xs" style={{ whiteSpace: 'pre-wrap', maxHeight: 260, overflow: 'auto' }}>{c.data.diff.map((l: string, i: number) =>
        <div key={i} style={{ color: l.startsWith('+') ? 'var(--c-success)' : l.startsWith('-') ? 'var(--c-danger)' : undefined }}>{l}</div>)}</pre>
      <Note>{c.data.note}</Note></div>}</Load></div>}
  </Card>;
}

function Assist({ d }: { d: any }) {
  const [on, setOn] = useState(false);
  const a = useR(`documents/${d.id}/assist`, {}, on);
  return <Card title="AI assistance">
    {!on ? <Button size="sm" variant="outline" onClick={() => setOn(true)}>Summarise and suggest metadata</Button> : <Load q={a}>{() => { const x = a.data; return <div className="stack small">
      <Alert tone="info">{x.note}</Alert>
      <div><strong>Summary:</strong> {x.summary}</div>
      {x.suggestedClassification && <div className="text-danger">Content suggests a stricter classification: {humanize(x.suggestedClassification)}.</div>}
      {x.suggestedTags.length > 0 && <div>Suggested tags: {x.suggestedTags.join(', ')}</div>}
      {x.keyDates.length > 0 && <div>Dates found: {x.keyDates.join(', ')}</div>}
      {x.missing.length > 0 && <div>Missing: {x.missing.join(', ')}</div>}
      {x.duplicates.length > 0 && <div>Possible duplicates: {x.duplicates.map((u: any) => <Link key={u.id} to={docLink(u.id)}>{u.number} ({u.match}) </Link>)}</div>}
    </div>; }}</Load>}</Card>;
}

function Share({ d, refresh }: { d: any; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  const [link, setLink] = useState<any>(null);
  const share = useAction((b: any) => api.post(`documents/${d.id}/share`, b), [K], 'Shared');
  const revoke = useAction((id: string) => api.post(`shares/${id}/revoke`), [K], 'Revoked');
  if (!d.canShare) return null;
  return <Card title="Sharing" flush>
    <DataTable rows={d.shares ?? []} empty="Not shared" columns={[
      { key: 'k', label: 'With', render: (s: any) => <>{s.to}<div className="xs muted">{s.kind}{s.download ? ' · can download' : ' · view only'}</div></> },
      { key: 'e', label: 'Expires', render: (s: any) => (s.expires ? fmtDateTime(s.expires) : '—') },
      { key: 'o', label: 'Opened', render: (s: any) => s.opened },
      { key: 'r', label: '', render: (s: any) => (s.revoked ? <span className="xs muted">Revoked</span> : <Button size="sm" variant="ghost" onClick={() => revoke.mutate(s.id, { onSuccess: refresh })}>Revoke</Button>) }]} />
    <div className="card__body row"><Button size="sm" variant="outline" onClick={() => setOpen(true)}>Share…</Button></div>
    {link && <div className="card__body"><Alert tone="warning">{link.note} <code className="xs">{window.location.origin}{link.link}</code></Alert></div>}
    {open && <FormDialog title="Share document" submitLabel="Share" onClose={() => setOpen(false)} fields={[
      { name: 'kind', label: 'With', type: 'select', required: true, options: [{ value: 'user', label: 'A person' }, { value: 'department', label: 'A department' },
        { value: 'role', label: 'A role' }, { value: 'organization', label: 'Everyone in the organization' }, { value: 'external', label: 'External link (if allowed)' }] },
      { name: 'user_id', label: 'Person (user id) — for a person', type: 'text' }, { name: 'department_id', label: 'Department id — for a department', type: 'text' },
      { name: 'role_key', label: 'Role key — for a role', type: 'text' }, { name: 'recipient_label', label: 'Who an external link is for', type: 'text' },
      { name: 'expires_at', label: 'Expires on', type: 'date' }, { name: 'can_download', label: 'Allow download', type: 'checkbox' }] as any}
      onSubmit={(v: any) => share.mutateAsync(v).then((r: any) => { setOpen(false); if (r.link) setLink(r); refresh(); })} />}
    <Note>Highly restricted documents can only be shared with named people. External links need the sharing permission, expire automatically and are view-only unless you allow download.</Note>
  </Card>;
}

function DocDrawer({ d, refresh }: { d: any; refresh: () => void }) {
  const fav = useAction(() => api.post(`documents/${d.id}/favorite`, {}), [K]);
  return <div className="stack">
    <div className="row small">
      <span>{d.type}</span><Cls v={d.classification ?? d.cells?.[1]} />
      {d.publishedVersion ? <span>Published v{d.publishedVersion}{d.publishedAt ? ` · ${fmtDate(d.publishedAt)}` : ''}</span> : <span className="muted">Never published</span>}
      {d.workingVersion && <span className="muted">Working copy v{d.workingVersion}</span>}
      {d.onHold && <Status value="rejected" label="Legal hold" />}{d.isRecord && <span>Official record{d.retentionEnd ? ` · retain until ${fmtDate(d.retentionEnd)}` : ''}</span>}
      <Button size="sm" variant="ghost" onClick={() => fav.mutate(undefined as any, { onSuccess: refresh })}>{d.favorite ? '★ Favorite' : '☆ Add to favorites'}</Button>
    </div>
    {d.duplicateOf && <Alert tone="warning">Possible duplicate of <Link to={docLink(d.duplicateOf.id)}>{d.duplicateOf.number}</Link>. Nothing is removed automatically.</Alert>}
    {d.requiresApproval && d.status === 'draft' && <Note>Submitting for review sends this version to the approval engine; someone other than the author approves it.</Note>}
    <Preview d={d} />
    <Versions d={d} />
    <NewVersion d={d} refresh={refresh} />
    <Share d={d} refresh={refresh} />
    <Assist d={d} />
    {d.links?.length > 0 && <Card title="Related records"><ul className="small">{d.links.map((l: any, i: number) => <li key={i}>{l.typeLabel}: {l.label || l.id}</li>)}</ul></Card>}
    {d.articles?.length > 0 && <Card title="Used in knowledge"><ul className="small">{d.articles.map((a: any) => <li key={a.id}><Link to={`${ROOT}/knowledge?open=${a.id}`}>{a.number} · {a.title}</Link></li>)}</ul></Card>}
    {d.holds?.length > 0 && <Card title="Legal holds"><ul className="small">{d.holds.map((h: any) => <li key={h.number}>{h.number} · {h.name}</li>)}</ul></Card>}
    {d.reviews?.length > 0 && <Card title="Reviews"><ul className="small">{d.reviews.map((r: any) => <li key={r.number}>{r.number} · {r.reviewer} · due {fmtDate(r.due)} · {r.status}{r.outcome ? ` (${r.outcome})` : ''}</li>)}</ul></Card>}
    <Note>Viewed {d.views} times · downloaded {d.downloads} times.</Note>
  </div>;
}

export function Library() {
  const [sp] = useSearchParams();
  const scope = sp.get('scope');
  const [up, setUp] = useState(false);
  const l = useR('library', { scope: scope ?? 'all' }, !!scope);
  const upload = <Button onClick={() => setUp(true)}>Upload</Button>;
  if (scope) return <>{T(humanize(scope === 'mine' ? 'My documents' : scope === 'shared' ? 'Shared with me' : scope), 'Documents you can open.', upload)}
    <UploadDialog open={up} onClose={() => { setUp(false); void l.refetch(); }} />
    <Load q={l}>{() => <Card flush><DocRows rows={l.data.results} empty="Nothing here yet" /></Card>}</Load></>;
  return <><UploadDialog open={up} onClose={() => setUp(false)} />
    <Reg kind="documents" title="Document library" actions={upload}
      desc="Every controlled document you can open — find them by type, classification, folder, department, tags and related records. Readers get the published version."
      extra={(d, r) => <DocDrawer d={d} refresh={r} />} /></>;
}

export function Files() {
  const [q, setQ] = useState('');
  const f = useR('files', { q });
  const toast = useToast();
  return <>{T('Files across modules', 'Attachments on employee, contract, audit and other records. The module that owns the record decides who sees each file.')}
    <Card><input className="field__input" placeholder="Search file titles" value={q} onChange={(e) => setQ(e.target.value)} /></Card>
    <Load q={f}>{() => <Card flush><DataTable rows={f.data.results} empty="No files you can see" columns={[
      { key: 't', label: 'File', render: (x: any) => <><strong>{x.title}</strong><div className="xs muted">{humanize(x.module)} · {x.record} · v{x.version}</div></> },
      { key: 's', label: 'Sensitivity', render: (x: any) => humanize(x.sensitivity) }, { key: 'v', label: 'Verification', render: (x: any) => humanize(x.verification) },
      { key: 'e', label: 'Expires', render: (x: any) => fmtDate(x.expiresOn) },
      { key: 'd', label: '', render: (x: any) => <Button size="sm" variant="ghost" onClick={() => openBlob(`../documents/${x.id}/download`).catch((e) => toast(apiMessage(e), 'error'))}>Open</Button> }]} />
      <div className="card__body"><Note>{f.data.note}</Note></div></Card>}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Requests, reviews, templates
// ---------------------------------------------------------------------------------------------------------------------
function Fulfil({ d, refresh }: { d: any; refresh: () => void }) {
  const f = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  if (!['open', 'in_progress', 'rejected'].includes(d.status)) return d.document ? <Note>Document: {d.cells?.[5]}</Note> : null;
  const go = async () => {
    const file = f.current?.files?.[0]; if (!file) return;
    const fd = new FormData(); fd.append('file', file);
    setBusy(true);
    try { await api.post(`requests/${d.id}/fulfil`, fd); toast('Uploaded and submitted to the requester'); refresh(); } catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(false); }
  };
  return <Card title="Upload the requested document"><div className="row"><input ref={f} type="file" className="field__input" /><Button size="sm" loading={busy} onClick={go}>Upload & submit</Button></div>
    <Note>Only the person the request is assigned to can upload. The requester accepts or rejects it.</Note></Card>;
}
export const Requests = () => <Reg kind="requests" title="Document requests" desc="Ask for a document, a review, an update or missing evidence — with an owner, due date and priority."
  extra={(d, r) => <Fulfil d={d} refresh={r} />} />;
export const Reviews = () => <Reg kind="reviews" title="Document reviews" desc="Scheduled and requested reviews. Complete with an outcome: no change (next review is set), revision needed or retire." />;

function Generate({ d }: { d: any }) {
  const [vals, setVals] = useState<Record<string, string>>({});
  const [title, setTitle] = useState('');
  const go = useAction((b: any) => api.post(`templates/${d.id}/generate`, b), [K], 'Draft created');
  const [made, setMade] = useState<any>(null);
  if (!d.canUse) return <Note>{d.status === 'approved' ? 'You can’t generate documents.' : 'Only approved templates can be used.'}</Note>;
  return <Card title="Generate a document">
    <div className="stack">
      <input className="field__input" placeholder="Document title (optional)" value={title} onChange={(e) => setTitle(e.target.value)} />
      {(d.fields ?? []).map((f: any) => <label key={f.key} className="field"><span className="field__label">{f.label}{f.required ? ' *' : ''}</span>
        <textarea className="field__input" rows={2} value={vals[f.key] ?? ''} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} /></label>)}
      <div className="row"><Button size="sm" loading={go.isPending} onClick={() => go.mutate({ title, values: vals }, { onSuccess: (r: any) => setMade(r) })}>Generate draft</Button></div>
      {made && <Alert tone="success">Created <Link to={docLink(made.id)}>{made.number}</Link> as a draft — it still follows the approval rules.</Alert>}
    </div></Card>;
}
export const Templates = () => <Reg kind="templates" title="Templates" desc="Approved templates with declared {{placeholders}}. Generating creates a draft document; publishing still needs approval."
  extra={(d) => <><Card title="Template text"><pre className="xs" style={{ whiteSpace: 'pre-wrap' }}>{d.body}</pre></Card><Generate d={d} /></>} />;

// ---------------------------------------------------------------------------------------------------------------------
// Knowledge
// ---------------------------------------------------------------------------------------------------------------------
function Article({ a }: { a: any }) {
  return <div className="stack">
    {!a.authoritative && <Alert tone="warning">{a.version === 'working copy' ? 'Working copy — not yet approved and published.' : 'Not published yet.'}</Alert>}
    <div className="small muted">{a.kindLabel}{a.version && a.authoritative ? ` · v${a.version}` : ''}{a.effectiveOn ? ` · effective ${fmtDate(a.effectiveOn)}` : ''}{a.owner ? ` · owner ${a.owner}` : ''}{a.reviewOn ? ` · review ${fmtDate(a.reviewOn)}` : ''}</div>
    {a.summary && <p><strong>{a.summary}</strong></p>}
    {a.sop?.steps?.length > 0 && <Card title="Procedure">
      {a.sop.purpose && <p className="small"><strong>Purpose:</strong> {a.sop.purpose}</p>}{a.sop.scope && <p className="small"><strong>Scope:</strong> {a.sop.scope}</p>}
      <ol className="small">{a.sop.steps.map((s: any, i: number) => <li key={i}>{typeof s === 'string' ? s : <>{s.title}{s.detail ? ` — ${s.detail}` : ''}{s.path && <> · <Link to={s.path}>Open {humanize(s.module ?? 'module')}</Link></>}</>}</li>)}</ol>
      {a.sop.controls && <p className="xs"><strong>Controls:</strong> {typeof a.sop.controls === 'string' ? a.sop.controls : JSON.stringify(a.sop.controls)}</p>}</Card>}
    {a.body && <div className="small" style={{ whiteSpace: 'pre-wrap' }}>{a.body}</div>}
    {a.policy && <p className="small">Implements policy: <Link to="/documents/policies">{a.policy.title}</Link></p>}
    {a.documents?.length > 0 && <p className="small">Documents: {a.documents.map((x: any) => <Link key={x.id} to={docLink(x.id)}>{x.number} </Link>)}</p>}
    {a.translations?.length > 0 && <p className="small">Translations: {a.translations.map((t: any) => <Link key={t.id} to={`${ROOT}/knowledge?open=${t.id}`}>{t.language} </Link>)}</p>}
  </div>;
}
function Feedback({ id, refresh }: { id: string; refresh: () => void }) {
  const send = useAction((b: any) => api.post('r/feedback', { article_id: id, ...b }), [K], 'Thanks — the owner will see this');
  const [kind, setKind] = useState('');
  const [comment, setComment] = useState('');
  return <Card title="Was this helpful?"><div className="row">
    <Button size="sm" variant="outline" onClick={() => send.mutate({ kind: 'helpful' }, { onSuccess: refresh })}>Yes</Button>
    <Button size="sm" variant="outline" onClick={() => send.mutate({ kind: 'not_helpful' }, { onSuccess: refresh })}>No</Button>
    <select className="field__input" aria-label="Report" value={kind} onChange={(e) => setKind(e.target.value)} style={{ maxWidth: 200 }}>
      <option value="">Report a problem…</option><option value="missing">Missing information</option><option value="outdated">Outdated</option>
      <option value="incorrect">Incorrect</option><option value="request_update">Request an update</option></select></div>
    {kind && <div className="row" style={{ marginTop: 8 }}><input className="field__input" placeholder="What should change?" value={comment} onChange={(e) => setComment(e.target.value)} style={{ flex: 1 }} />
      <Button size="sm" onClick={() => send.mutate({ kind, comment }, { onSuccess: () => { setKind(''); setComment(''); refresh(); } })}>Send</Button></div>}
    <Note>Feedback goes to the article owner. Content changes only through a reviewed revision.</Note></Card>;
}
function ArticleDrawer({ d, refresh }: { d: any; refresh: () => void }) {
  const [working, setWorking] = useState(false);
  const r = useR(`articles/${d.id}/read`, working ? { working: 1 } : {});
  return <div className="stack">
    {d.canSeeWorking && <label className="small"><input type="checkbox" checked={working} onChange={(e) => setWorking(e.target.checked)} /> Show the working copy</label>}
    <Load q={r}>{() => <Article a={r.data} />}</Load>
    <Feedback id={d.id} refresh={refresh} />
    {d.versions?.length > 0 && <Card title="Versions" flush><DataTable rows={d.versions} columns={[{ key: 'v', label: 'Version', render: (v: any) => `v${v.label}` },
      { key: 's', label: 'State', render: (v: any) => v.state }, { key: 'a', label: 'Approved by', render: (v: any) => v.approvedBy ?? '—' }, { key: 't', label: 'When', render: (v: any) => fmtDateTime(v.at) }]} /></Card>}
    {d.feedback?.length > 0 && <Card title="Feedback"><ul className="small">{d.feedback.map((f: any, i: number) => <li key={i}>{f.kind}: {f.comment} <span className="muted">({f.status})</span></li>)}</ul></Card>}
  </div>;
}
export const Knowledge = () => <Reg kind="articles" title="Knowledge base" desc="Articles, SOPs, procedures, FAQs, playbooks and lessons learned. Only approved, published versions are authoritative — for people and for AI."
  extra={(d, r) => <ArticleDrawer d={d} refresh={r} />} />;

export function Ask() {
  const [text, setText] = useState('');
  const [out, setOut] = useState<any>(null);
  const go = useAction((q: string) => api.post('ask', { question: q }), [K]);
  return <>{T('Ask Knowledge', 'Answers come only from approved, published knowledge, policies and glossary terms you can read — with the source, version and effective date.')}
    <Card><form className="row" onSubmit={(e) => { e.preventDefault(); if (text.trim()) go.mutate(text, { onSuccess: setOut }); }}>
      <input className="field__input" aria-label="Question" placeholder="e.g. How do I onboard a new supplier?" value={text} onChange={(e) => setText(e.target.value)} maxLength={300} style={{ flex: 1 }} />
      <Button type="submit" loading={go.isPending}>Ask</Button></form>{go.error && <Alert tone="error">{errMsg(go.error)}</Alert>}</Card>
    {out && <Card title={out.answered ? 'Answer' : 'No authoritative answer'}>
      <p style={{ whiteSpace: 'pre-wrap' }}>{out.answer}</p>
      {out.sources?.length > 0 && <DataTable rows={out.sources} columns={[
        { key: 't', label: 'Source', render: (s: any) => <Link to={s.path}>{s.number ? `${s.number} · ` : ''}{s.title}</Link> },
        { key: 'k', label: 'Type', render: (s: any) => s.kind ?? humanize(s.type) }, { key: 'v', label: 'Version', render: (s: any) => s.version ? `v${s.version}` : '—' },
        { key: 'e', label: 'Effective', render: (s: any) => fmtDate(s.effectiveOn) }, { key: 'a', label: 'Applies to', render: (s: any) => s.audience ?? '—' }]} />}
      {!out.answered && <Link className="small" to={`${ROOT}/requests`}>Request an article →</Link>}
      <Note>Drafts are never used as answers. Unanswered questions are logged so knowledge owners can fill the gap.</Note></Card>}</>;
}

export function Policies() {
  const q = useR('policies');
  return <>{T('Policies', 'Policies are owned in Risk & Compliance (versions, approval, acknowledgement). Here: what applies to you and the SOPs that implement each one.')}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No policies apply to you yet" columns={[
      { key: 't', label: 'Policy', render: (p: any) => <><strong>{p.title}</strong><div className="xs muted">{p.kind} · v{p.version}{p.effectiveOn ? ` · effective ${fmtDate(p.effectiveOn)}` : ''}</div><div className="xs">{p.summary}</div></> },
      { key: 'o', label: 'Owner', render: (p: any) => p.owner ?? '—' }, { key: 'r', label: 'Review', render: (p: any) => fmtDate(p.reviewOn) },
      { key: 'a', label: 'My acknowledgement', render: (p: any) => !p.requiresAck ? '—' : p.acknowledged ? <Status value="approved" label="Acknowledged" /> : <Link to={q.data.ackLink}><Status value="pending" label="Acknowledge" /></Link> },
      { key: 's', label: 'SOPs', render: (p: any) => p.sops.map((s: any) => <div key={s.id}><Link className="xs" to={`${ROOT}/knowledge?open=${s.id}`}>{s.number}</Link></div>) }]} />
      {q.data.manageLink && <div className="card__body"><Link className="small" to={q.data.manageLink}>Manage policies in Risk & Compliance →</Link> · <Link className="small" to={`${ROOT}/graph`}>Policy → SOP → control map</Link></div>}</Card>}</Load></>;
}

export function Graph() {
  const q = useR('graph');
  return <>{T('Policy traceability', 'Policy → SOP and knowledge → controls → documents, for the items you can see.')}
    <Load q={q}>{() => { const byId = Object.fromEntries(q.data.nodes.map((n: any) => [n.id, n])); const roots = q.data.nodes.filter((n: any) => n.type === 'policy');
      const kids = (id: string) => q.data.edges.filter((e: any) => e.from === id).map((e: any) => byId[e.to]).filter(Boolean);
      const Node = ({ n, depth }: { n: any; depth: number }): any => <div style={{ marginLeft: depth * 18 }} className="small">
        <span className="xs muted">{humanize(n.type)}</span> {n.path ? <Link to={n.path}>{n.label}</Link> : n.label}{kids(n.id).map((c: any) => <Node key={c.id + depth} n={c} depth={depth + 1} />)}</div>;
      return <Card>{roots.length ? roots.map((r: any) => <Node key={r.id} n={r} depth={0} />) : <Note>No linked policies yet. Link SOPs to a policy in the knowledge base.</Note>}</Card>; }}</Load></>;
}

export const Glossary = () => <Reg kind="glossary" title="Business glossary" desc="One approved definition per business term. Changing an approved definition starts a new version that is approved again; earlier definitions are kept."
  extra={(d) => d.history?.length ? <Card title="Earlier definitions"><ul className="small">{d.history.map((h: any) => <li key={h.version}>v{h.version}: {h.definition}</li>)}</ul></Card> : null} />;
export const FeedbackPage = () => <Reg kind="feedback" title="Knowledge feedback" desc="Helpful / not helpful, outdated or incorrect content and update requests. Owners respond; nobody edits authoritative content through feedback." />;

export function Quality() {
  const q = useR('quality');
  const Section = ({ title, rows }: { title: string; rows: any[] }) => <Card title={`${title} (${rows.length})`} flush><DataTable rows={rows} empty="None" columns={[
    { key: 't', label: 'Item', render: (x: any) => <>{x.number} · {x.title}<div className="xs muted">{x.type}{x.owner ? ` · ${x.owner}` : ''}</div></> },
    { key: 'r', label: 'Review', render: (x: any) => fmtDate(x.reviewOn) }]} /></Card>;
  return <>{T('Knowledge quality', 'Stale, ownerless, overdue, duplicate, unused and poorly rated knowledge — and the questions nothing answered.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack"><Alert tone="info">{d.note}</Alert><div className="grid grid--2">
      <Section title="Review overdue" rows={d.reviewOverdue} /><Section title="No active owner" rows={d.noOwner} /><Section title="Stale" rows={d.stale} />
      <Section title="Low usage" rows={d.lowUsage} /><Section title="More negative than positive feedback" rows={d.negativeFeedback} /><Section title="Broken references" rows={d.brokenReferences} />
      <Card title="Possible duplicate articles"><ul className="small">{d.duplicates.map((x: any, i: number) => <li key={i}>{x.a} ↔ {x.b} — {x.title}</li>)}</ul>{!d.duplicates.length && <Note>None</Note>}</Card>
      <Card title="Knowledge gaps" flush><DataTable rows={d.unanswered} empty="Every question found an answer" columns={[
        { key: 'q', label: 'Unanswered question', render: (g: any) => g.query }, { key: 'n', label: 'Times', num: true, render: (g: any) => g.count },
        { key: 'a', label: '', render: (g: any) => g.count >= 2 ? <Link className="xs" to={`${ROOT}/knowledge?new=1`}>Create article</Link> : null }]} /></Card>
    </div></div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Records
// ---------------------------------------------------------------------------------------------------------------------
export const Records = () => <Reg kind="documents" title="Official records" base={{ is_record: true }}
  desc="Documents kept as official business records, with their retention policy, retention end and any legal hold." extra={(d, r) => <DocDrawer d={d} refresh={r} />} />;
export const Retention = () => <Reg kind="retention" title="Retention policies" desc="Periods are configured by your organization for its laws and jurisdictions — the installed ones are drafts to confirm. Nothing is ever disposed of without an approved disposition." />;
function Release({ d, refresh }: { d: any; refresh: () => void }) {
  const [reason, setReason] = useState('');
  const go = useAction((r: string) => api.post(`holds/${d.id}/release`, { reason: r }), [K], 'Hold released');
  return <div className="stack">
    <Card title="Records under this hold"><ul className="small">{(d.documents ?? []).map((x: any) => <li key={x.id}><Link to={docLink(x.id)}>{x.number} · {x.title}</Link></li>)}</ul></Card>
    {d.status === 'active' ? <Card title="Release"><div className="row"><input className="field__input" placeholder="Why is the hold no longer needed?" value={reason} onChange={(e) => setReason(e.target.value)} style={{ flex: 1 }} />
      <Button size="sm" variant="outline" loading={go.isPending} onClick={() => go.mutate(reason, { onSuccess: refresh })}>Release hold</Button></div></Card>
      : <Note>Released by {d.releasedBy}: {d.releaseReason}</Note>}</div>;
}
export const Holds = () => <Reg kind="holds" title="Legal holds" desc="A hold preserves records for a matter: it blocks disposition and notifies owners until released with a reason." extra={(d, r) => <Release d={d} refresh={r} />} />;
function Execute({ d, refresh }: { d: any; refresh: () => void }) {
  const go = useAction(() => api.post(`dispositions/${d.id}/execute`, {}), [K], 'Disposition carried out');
  return <div className="stack">
    {d.onHold && <Alert tone="error">A legal hold applies — this record can't be disposed of.</Alert>}
    {d.status === 'approved' && <Card title="Carry out"><Button size="sm" loading={go.isPending} onClick={() => go.mutate(undefined as any, { onSuccess: refresh })}>Carry out the approved disposition</Button>
      <Note>Secure deletion removes the files and keeps the record's metadata, hashes and this certificate.</Note></Card>}
    {d.certificate && Object.keys(d.certificate).length > 0 && <Card title="Disposition certificate"><pre className="xs" style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(d.certificate, null, 2)}</pre></Card>}
  </div>;
}
export const Dispositions = () => <Reg kind="dispositions" title="Disposition" desc="End-of-retention decisions: proposed, approved through the approval engine, blocked by legal holds and carried out with a certificate." extra={(d, r) => <Execute d={d} refresh={r} />} />;

// ---------------------------------------------------------------------------------------------------------------------
// Search and administration
// ---------------------------------------------------------------------------------------------------------------------
export function Search() {
  const [sp, setSp] = useSearchParams();
  const [text, setText] = useState(sp.get('q') ?? '');
  const [cls, setCls] = useState(sp.get('classification') ?? '');
  const q = sp.get('q') ?? '';
  const r = useR('search', { q, classification: cls }, q.length > 1);
  const save = useAction(() => api.post('r/saved', { name: q.slice(0, 80), query: q, filters: cls ? { classification: cls } : {} }), [K], 'Search saved');
  const saved = useR('r/saved', { pageSize: 20 });
  return <>{T('Search', 'Searches titles, numbers, tags and published content of everything you can open. Restricted items you can’t open never appear.')}
    <Card><form className="row" onSubmit={(e) => { e.preventDefault(); setSp(text ? { q: text, ...(cls ? { classification: cls } : {}) } : {}); }}>
      <input className="field__input" aria-label="Search" placeholder="Title, number (DOC-000012), tag or words in the content" value={text} onChange={(e) => setText(e.target.value)} style={{ flex: 1 }} />
      <select className="field__input" aria-label="Classification" value={cls} onChange={(e) => setCls(e.target.value)} style={{ maxWidth: 180 }}>
        <option value="">Any classification</option>{['public', 'internal', 'confidential', 'restricted', 'highly_restricted'].map((c) => <option key={c} value={c}>{humanize(c)}</option>)}</select>
      <Button type="submit">Search</Button>{q && <Button variant="outline" onClick={() => save.mutate(undefined as any)}>Save search</Button>}</form>
      {(saved.data?.results ?? []).length > 0 && <div className="xs" style={{ marginTop: 8 }}>Saved: {saved.data.results.map((s: any) => <Link key={s.id} to={`${ROOT}/search?q=${encodeURIComponent(s.cells?.[0] ?? s.title)}`} style={{ marginRight: 8 }}>{s.title}</Link>)}</div>}</Card>
    {q.length > 1 && <Load q={r}>{() => <div className="stack">
      <Card title={`Documents (${r.data.documents.length})`} flush><DataTable rows={r.data.documents} empty="No documents" columns={[
        { key: 't', label: 'Document', render: (d: any) => <><Link to={docLink(d.id)}>{d.number} · {d.title}</Link><div className="xs muted">{d.snippet}</div></> },
        { key: 'y', label: 'Type', render: (d: any) => d.type }, { key: 'c', label: 'Class', render: (d: any) => <Cls v={d.classification} /> },
        { key: 'v', label: 'Version', render: (d: any) => d.version ? `v${d.version}` : d.statusLabel }]} /></Card>
      <Card title={`Knowledge (${r.data.articles.length})`} flush><DataTable rows={r.data.articles} empty="No articles" columns={[
        { key: 't', label: 'Article', render: (a: any) => <><Link to={`${ROOT}/knowledge?open=${a.id}`}>{a.number} · {a.title}</Link><div className="xs muted">{a.snippet}</div></> },
        { key: 'k', label: 'Type', render: (a: any) => a.kind }, { key: 'v', label: 'Version', render: (a: any) => a.authoritative ? `v${a.version}` : 'Draft' }]} /></Card>
      {r.data.terms.length > 0 && <Card title="Glossary"><ul className="small">{r.data.terms.map((t: any) => <li key={t.id}><strong>{t.term}</strong> — {t.definition}</li>)}</ul></Card>}
    </div>}</Load>}</>;
}

export const Types = () => <Reg kind="types" title="Document types" desc="Identifier prefix, approval, review cycle, expiry tracking, default classification, retention and extra metadata per type." />;
export const Taxonomy = () => <Reg kind="taxonomy" title="Taxonomy" desc="The controlled knowledge taxonomy." />;
export const Shares = () => <Reg kind="shares" title="Shares & external links" desc="Every share and external link, its expiry and how often it was opened. Revoke from the document." />;

export function Usage() {
  const q = useR('usage');
  return <>{T('Usage', 'What is read, downloaded and searched — and what people could not find (last 90 days).')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Searches', value: d.searches }, { label: 'Unanswered', value: d.unanswered, tone: d.unanswered ? 'warning' : undefined },
        ...Object.entries(d.feedback).map(([k, v]) => ({ label: humanize(k), value: v }))] as any} />
      <div className="grid grid--2">
        <Card title="Most viewed documents" flush><DataTable rows={d.mostViewed} columns={[{ key: 't', label: 'Document', render: (x: any) => <Link to={docLink(x.id)}>{x.number} · {x.title}</Link> },
          { key: 'v', label: 'Views', num: true, render: (x: any) => x.views }, { key: 'd', label: 'Downloads', num: true, render: (x: any) => x.downloads }]} /></Card>
        <Card title="Top articles" flush><DataTable rows={d.topArticles} columns={[{ key: 't', label: 'Article', render: (x: any) => `${x.number} · ${x.title}` },
          { key: 'v', label: 'Views', num: true, render: (x: any) => x.views }, { key: 'h', label: '👍 / 👎', render: (x: any) => `${x.helpful} / ${x.notHelpful}` }]} /></Card>
        <Card title="Top searches" flush><DataTable rows={d.topQueries} columns={[{ key: 'q', label: 'Search', render: (x: any) => x.query }, { key: 'n', label: 'Times', num: true, render: (x: any) => x.n }]} /></Card>
        <Card title="Failed searches" flush><DataTable rows={d.failedQueries} empty="None" columns={[{ key: 'q', label: 'Search', render: (x: any) => x.query }, { key: 'n', label: 'Times', num: true, render: (x: any) => x.n }]} /></Card>
      </div></div>; }}</Load></>;
}

export function Settings() {
  const q = useR('settings');
  const save = useAction((b: any) => api.patch('settings', b), [K], 'Settings saved');
  const jobs = useAction(() => api.post('jobs', {}), [K], 'Daily checks run');
  const [form, setForm] = useState<any>(null);
  return <>{T('Settings', 'Expiry alerts, upload limits, external sharing, review cycles and watermarking.')}
    <Load q={q}>{() => { const s = form ?? { ...q.data, expiry_thresholds: (q.data.expiryThresholds ?? []).join(', ') }; const set = (k: string, v: any) => setForm({ ...s, [k]: v });
      const dis = !q.data.canConfigure; return <Card><div className="stack">
        <label className="field"><span className="field__label">Expiry alerts (days before)</span><input className="field__input" disabled={dis} value={s.expiry_thresholds} onChange={(e) => set('expiry_thresholds', e.target.value)} /></label>
        <label className="field"><span className="field__label">Largest upload (MB)</span><input className="field__input" type="number" disabled={dis} value={s.maxUploadMb} onChange={(e) => set('maxUploadMb', e.target.value)} /></label>
        <label className="field"><span className="field__label">Default review cycle (months)</span><input className="field__input" type="number" disabled={dis} value={s.defaultReviewMonths} onChange={(e) => set('defaultReviewMonths', e.target.value)} /></label>
        <label className="field"><span className="field__label">Flag knowledge as stale after (days)</span><input className="field__input" type="number" disabled={dis} value={s.staleAfterDays} onChange={(e) => set('staleAfterDays', e.target.value)} /></label>
        <label className="small"><input type="checkbox" disabled={dis} checked={!!s.allowExternalSharing} onChange={(e) => set('allowExternalSharing', e.target.checked)} /> Allow expiring external links (public and internal documents only)</label>
        <label className="field"><span className="field__label">External links expire after at most (days)</span><input className="field__input" type="number" disabled={dis} value={s.externalLinkMaxDays} onChange={(e) => set('externalLinkMaxDays', e.target.value)} /></label>
        <label className="small"><input type="checkbox" disabled={dis} checked={!!s.watermarkConfidential} onChange={(e) => set('watermarkConfidential', e.target.checked)} /> Watermark confidential text previews with the viewer’s name and time</label>
        {!dis && <div className="row"><Button loading={save.isPending} onClick={() => save.mutate({ expiry_thresholds: String(s.expiry_thresholds).split(/[,\s]+/).filter(Boolean).map(Number),
          max_upload_mb: s.maxUploadMb, default_review_months: s.defaultReviewMonths, stale_after_days: s.staleAfterDays, allow_external_sharing: s.allowExternalSharing,
          external_link_max_days: s.externalLinkMaxDays, watermark_confidential: s.watermarkConfidential }, { onSuccess: () => setForm(null) })}>Save</Button>
          <Button variant="outline" loading={jobs.isPending} onClick={() => jobs.mutate(undefined as any)}>Run daily checks now</Button></div>}
        <Note>Watermarks help but are not the security control — permissions and classification are.</Note></div></Card>; }}</Load></>;
}
