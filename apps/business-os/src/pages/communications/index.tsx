/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 21 — Communications: unified inbox, direct and group messages, team channels with threads and mentions,
 * governed announcements (approval, acknowledgement, emergency), meetings with tasks and minutes, formal correspondence,
 * approved templates, controlled broadcasts, per-recipient delivery tracking, preferences, moderation and settings.
 * Administrators see delivery health — not message content. AI helps draft and summarise but never sends. */
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, useToast } from '@click/ui';
import { apiMessage, commsApi } from '../../lib/api';
import { fmtDateTime, fmtNumber, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, ModuleShell, ModuleTitle, useAction } from '../../components/ModuleShell';
import { Register } from '../../components/Register';
import { Alert, Card, Dialog, LoadingRows, QueryError, Status } from '../../components/ui';

const api = commsApi;
const K = ['os', 'comms'];
const ROOT = '/communications';
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Communications" root={ROOT} title={title} desc={desc} actions={actions} />;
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
  return <>{T(title, desc, actions)}<Register api={api} kind={kind} title="" qk={K} renderExtra={extra ? (d, r) => extra(flat(d), r) : undefined} /></>;
}
const DELIVERY_TONE: Record<string, string> = { delivered: 'approved', read: 'approved', sent: 'pending', queued: 'pending', failed: 'rejected', bounced: 'rejected', rejected: 'rejected', cancelled: 'rejected', expired: 'rejected' };
function DeliveryStats({ s }: { s: any }) {
  if (!s || !s.total) return <Note>Nothing delivered yet.</Note>;
  return <div className="stack small">
    <div className="row">{Object.entries(s.byStatus).map(([k, v]) => <Status key={k} value={DELIVERY_TONE[k] ?? 'pending'} label={`${humanize(k)} ${v}`} />)}
      <span className="xs muted">· read {s.read} of {s.total}</span></div>
    {Object.keys(s.failedReasons ?? {}).length > 0 && <div className="xs">Failures: {Object.entries(s.failedReasons).map(([k, v]) => `${humanize(k)} (${v})`).join(', ')}</div>}
    <Note>“Sent” means a provider accepted it; “Delivered” only when the channel confirms it.</Note></div>;
}

export function CommsLayout() { return <ModuleShell api={api} label="Communications" root={ROOT} icon="send" />; }

// ---------------------------------------------------------------------------------------------------------------------
// Inbox
// ---------------------------------------------------------------------------------------------------------------------
export function CommsHome() {
  const q = useR('home', {}, { poll: 30_000 });
  const [start, setStart] = useState(false);
  return <>{T('Communications', 'Your messages, announcements to acknowledge, replies due and today’s meetings — in one place.',
    <div className="row"><Link className="btn btn--outline" to={`${ROOT}/announcements`}>Announcements</Link>{q.data?.canMessage && <Button onClick={() => setStart(true)}>New message</Button>}</div>)}
    {start && <NewConversation onClose={() => setStart(false)} />}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Unread messages', value: d.kpis.unread }, { label: 'To acknowledge', value: d.kpis.needsAck, tone: d.kpis.needsAck ? 'warning' : undefined },
        { label: 'Replies due', value: d.kpis.responsesDue }, { label: 'Meetings today', value: d.kpis.meetingsToday },
        ...(d.pendingAnnouncements != null ? [{ label: 'Announcements to approve / publish', value: d.pendingAnnouncements }] : [])] as any} />
      <div className="grid grid--2">
        <Card title="Inbox" flush><DataTable rows={d.inbox} empty="You’re all caught up" columns={[
          { key: 's', label: 'From', render: (i: any) => <span className="xs">{i.source}</span> },
          { key: 't', label: 'Item', render: (i: any) => <Link to={i.path}>{i.title}</Link> },
          { key: 'n', label: '', render: (i: any) => i.count ? <Status value="pending" label={`${i.count} new`} /> : i.needsAck ? <Status value="pending" label="Acknowledge" /> : i.due ? `due ${i.due}` : '' },
          { key: 'a', label: 'When', render: (i: any) => fmtDateTime(i.at) }]} /></Card>
        <Card title="Upcoming meetings" flush><DataTable rows={d.meetings} empty="No meetings scheduled" columns={[
          { key: 't', label: 'Meeting', render: (m: any) => <Link to={`${ROOT}/meetings?open=${m.id}`}>{m.title}</Link> },
          { key: 's', label: 'Starts', render: (m: any) => fmtDateTime(m.startsAt) }, { key: 'l', label: 'Where', render: (m: any) => m.location || '—' }]} /></Card>
        {d.health && <Card title="Delivery health (24 h)"><Kpis items={[{ label: 'Deliveries', value: fmtNumber(d.health.deliveries24h) },
          { label: 'Failed', value: d.health.failed24h, tone: d.health.failureRate > 5 ? 'danger' : undefined }, { label: 'Queued', value: d.health.queue },
          { label: 'Open reports', value: d.health.openReports }] as any} /><Link className="small" to={`${ROOT}/health`}>Delivery health →</Link></Card>}
      </div></div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Conversations
// ---------------------------------------------------------------------------------------------------------------------
function PeoplePicker({ value, onChange, single }: { value: any[]; onChange: (v: any[]) => void; single?: boolean }) {
  const [q, setQ] = useState('');
  const p = useR('people', { q }, { enabled: q.length > 1 });
  return <div className="stack">
    <div className="row">{value.map((x) => <span key={x.id} className="chip">{x.name}{x.external ? ' (external)' : ''} <button type="button" aria-label={`Remove ${x.name}`} className="btn btn--ghost btn--sm" onClick={() => onChange(value.filter((y) => y.id !== x.id))}>×</button></span>)}</div>
    {(!single || !value.length) && <input className="field__input" placeholder="Search people by name or email" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search people" />}
    {q.length > 1 && (p.data?.results ?? []).filter((x: any) => !value.some((y) => y.id === x.id)).slice(0, 8).map((x: any) =>
      <button type="button" key={x.id} className="btn btn--ghost btn--sm" style={{ justifyContent: 'flex-start' }} onClick={() => { onChange(single ? [x] : [...value, x]); setQ(''); }}>
        {x.name}{x.external ? ` · ${humanize(x.kind)}` : ''}</button>)}
  </div>;
}

function NewConversation({ onClose, kind: initial = 'direct' }: { onClose: () => void; kind?: string }) {
  const [kind, setKind] = useState(initial);
  const [people, setPeople] = useState<any[]>([]);
  const [name, setName] = useState('');
  const [topic, setTopic] = useState('');
  const [vis, setVis] = useState(initial === 'channel' ? 'open' : 'private');
  const nav = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try {
      const c: any = await api.post('conversations', { kind, name, topic, visibility: vis, participants: people.map((p) => p.id) });
      void qc.invalidateQueries({ queryKey: K }); onClose(); nav(`${ROOT}/conversations/${c.id}`);
    } catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(false); }
  };
  return <Dialog title="New conversation" onClose={onClose} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={go}>Start</Button></>}>
    <div className="stack">
      <label className="field"><span className="field__label">Type</span><select className="field__input" value={kind} onChange={(e) => { setKind(e.target.value); setPeople([]); }}>
        <option value="direct">Direct message</option><option value="group">Group conversation</option><option value="channel">Team channel</option></select></label>
      {kind !== 'direct' && <label className="field"><span className="field__label">Name</span><input className="field__input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} /></label>}
      {kind !== 'direct' && <label className="field"><span className="field__label">Topic</span><input className="field__input" value={topic} onChange={(e) => setTopic(e.target.value)} maxLength={300} /></label>}
      {kind === 'channel' && <label className="field"><span className="field__label">Visibility</span><select className="field__input" value={vis} onChange={(e) => setVis(e.target.value)}>
        <option value="open">Open — anyone in the organization can find and join</option><option value="private">Members only</option>
        <option value="restricted">Restricted — notifications never include message text</option></select></label>}
      <div className="field"><span className="field__label">{kind === 'direct' ? 'Person' : 'Members'}</span><PeoplePicker value={people} onChange={setPeople} single={kind === 'direct'} /></div>
      {people.some((p) => p.external) && <Alert tone="warning">External participants see only this conversation — never internal notes. Open channels become members-only.</Alert>}
    </div></Dialog>;
}

function ConvList({ rows, empty }: { rows: any[]; empty: string }) {
  return <DataTable rows={rows} empty={empty} columns={[
    { key: 'n', label: 'Conversation', render: (c: any) => <><Link to={`${ROOT}/conversations/${c.id}`}><strong>{c.kind === 'channel' ? '# ' : ''}{c.name}</strong></Link>
      {c.external && <span className="xs muted"> · external</span>}<div className="xs muted">{c.topic || humanize(c.kind)}{c.context?.label ? ` · ${c.context.label}` : ''}</div></> },
    { key: 'u', label: '', render: (c: any) => c.unread ? <Status value="pending" label={`${c.unread} new`} /> : null },
    { key: 'l', label: 'Last message', render: (c: any) => fmtDateTime(c.lastMessageAt) }]} />;
}

export function Conversations() {
  const [q, setQ] = useState('');
  const [start, setStart] = useState(false);
  const l = useR('conversations', { q }, { poll: 30_000 });
  return <>{T('Messages', 'Direct messages, group conversations and the channels you belong to.', <Button onClick={() => setStart(true)}>New message</Button>)}
    {start && <NewConversation onClose={() => setStart(false)} />}
    <Card><input className="field__input" placeholder="Search conversations" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search conversations" /></Card>
    <Load q={l}>{() => <Card flush><ConvList rows={l.data.results} empty="No conversations yet" /></Card>}</Load></>;
}

export function Channels() {
  const mine = useR('conversations', { kind: 'channel' });
  const browse = useR('conversations', { browse: 'true' });
  const [start, setStart] = useState(false);
  return <>{T('Team channels', 'Channels for teams, departments, projects and locations. Open channels can be joined by anyone in the organization.',
    mine.data?.canCreateChannel && <Button onClick={() => setStart(true)}>New channel</Button>)}
    {start && <NewConversation kind="channel" onClose={() => setStart(false)} />}
    <div className="grid grid--2">
      <Load q={mine}>{() => <Card title="My channels" flush><ConvList rows={mine.data.results} empty="You’re not in any channel yet" /></Card>}</Load>
      <Load q={browse}>{() => <Card title="Open channels" flush><ConvList rows={browse.data.results.filter((c: any) => !c.member)} empty="No other open channels" /></Card>}</Load>
    </div></>;
}

function Bubble({ m, conv, onReply, refresh }: { m: any; conv: any; onReply?: () => void; refresh: () => void }) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(m.body);
  const act = async (fn: () => Promise<unknown>) => { try { await fn(); refresh(); } catch (e) { toast(apiMessage(e), 'error'); } };
  if (m.kind === 'system') return <div className="xs muted" style={{ textAlign: 'center', margin: '6px 0' }}>{m.body} · {fmtDateTime(m.at)}</div>;
  const note = m.kind === 'note';
  return <div style={{ padding: '8px 10px', borderRadius: 8, margin: '4px 0', background: note ? 'var(--c-accent-soft)' : m.mine ? 'var(--c-brand-soft)' : 'var(--c-surface-2)' }}>
    <div className="xs"><strong>{m.author ?? 'System'}</strong> · {fmtDateTime(m.at)}{m.edited && ' · edited'}{note && ' · internal note'}{m.aiAssisted && ' · AI-assisted'}</div>
    {editing ? <div className="row"><input className="field__input" value={text} onChange={(e) => setText(e.target.value)} style={{ flex: 1 }} aria-label="Edit message" />
      <Button size="sm" onClick={() => act(() => api.patch(`messages/${m.id}`, { body: text })).then(() => setEditing(false))}>Save</Button>
      <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button></div>
      : <div className="small" style={{ whiteSpace: 'pre-wrap', fontStyle: m.removed || m.hidden ? 'italic' : undefined }}>{m.body}</div>}
    {m.flags?.includes('suspicious_link') && <div className="xs text-danger">⚠ This message has a link that looks suspicious — don’t open it unless you trust it.</div>}
    {m.flags?.some((f: string) => f.startsWith('sensitive:')) && <div className="xs text-danger">⚠ Possible sensitive data: {m.flags.filter((f: string) => f.startsWith('sensitive:')).map((f: string) => f.slice(10)).join(', ')}.</div>}
    {m.document && <div className="xs">📄 <Link to={`/documents/library?open=${m.document.id}`}>{m.document.number} · {m.document.title}</Link></div>}
    {!m.removed && <div className="row xs" style={{ marginTop: 4 }}>
      {m.reactions.map((r: any) => <button type="button" key={r.emoji} className={`btn btn--sm ${r.mine ? 'btn--outline' : 'btn--ghost'}`} onClick={() => act(() => api.post(`messages/${m.id}/react`, { emoji: r.emoji }))}>{r.emoji} {r.count}</button>)}
      <select aria-label="React" className="field__input" style={{ maxWidth: 70, padding: 2 }} value="" onChange={(e) => e.target.value && act(() => api.post(`messages/${m.id}/react`, { emoji: e.target.value }))}>
        <option value="">+ 🙂</option>{conv.reactions.map((e: string) => <option key={e} value={e}>{e}</option>)}</select>
      {onReply && <button type="button" className="btn btn--ghost btn--sm" onClick={onReply}>{m.replies ? `${m.replies} repl${m.replies === 1 ? 'y' : 'ies'}` : 'Reply'}</button>}
      {m.mine && !m.hidden && <button type="button" className="btn btn--ghost btn--sm" onClick={() => setEditing(true)}>Edit</button>}
      {(m.mine || conv.canManage) && <button type="button" className="btn btn--ghost btn--sm" onClick={() => window.confirm('Remove this message for everyone?') && act(() => api.del(`messages/${m.id}`))}>Remove</button>}
      {!m.mine && <select aria-label="Report" className="field__input" style={{ maxWidth: 110, padding: 2 }} value="" onChange={(e) => e.target.value && act(() => api.post(`messages/${m.id}/report`, { reason: e.target.value })).then(() => toast('Reported to moderators'))}>
        <option value="">Report…</option><option value="spam">Spam</option><option value="harassment">Harassment</option><option value="phishing">Phishing</option><option value="sensitive">Sensitive data</option><option value="other">Other</option></select>}
    </div>}
  </div>;
}

function Composer({ conv, parent, refresh }: { conv: any; parent?: string; refresh: () => void }) {
  const [text, setText] = useState('');
  const [note, setNote] = useState(false);
  const [confirm, setConfirm] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  if (!conv.canPost) return <Note>{conv.status !== 'active' ? 'This conversation is archived.' : 'Only owners and moderators post here.'}</Note>;
  const mentions = conv.participants.filter((p: any) => text.includes(`@${p.name.split(' ')[0]}`)).map((p: any) => p.id);
  const send = async (confirmExternal = false) => {
    if (!text.trim()) return;
    setBusy(true);
    try { await api.post(`conversations/${conv.id}/messages`, { body: text, parent, mentions, kind: note ? 'note' : 'message', confirm_external: confirmExternal }); setText(''); setConfirm(null); refresh(); }
    catch (e: any) { if (e?.code === 'confirm_required' || /Confirm to send/.test(apiMessage(e))) setConfirm(apiMessage(e)); else toast(apiMessage(e), 'error'); } finally { setBusy(false); }
  };
  return <div className="stack">
    {confirm && <Alert tone="warning">{confirm} <Button size="sm" variant="outline" onClick={() => send(true)}>Send anyway</Button></Alert>}
    <form className="row" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <textarea className="field__input" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder={parent ? 'Reply in thread' : 'Write a message — type @Name to mention a member'}
        aria-label="Message" style={{ flex: 1 }} maxLength={8000} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(); } }} />
      <Button type="submit" loading={busy}>Send</Button></form>
    {conv.external && conv.myRole !== 'external' && <label className="xs"><input type="checkbox" checked={note} onChange={(e) => setNote(e.target.checked)} /> Internal note (hidden from external participants)</label>}
  </div>;
}

export function Conversation() {
  const { id } = useParams();
  const [thread, setThread] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [add, setAdd] = useState<any[]>([]);
  const [ai, setAi] = useState<any>(null);
  const q = useR(`conversations/${id}`, {}, { poll: 8_000 });
  const t = useR(`conversations/${id}`, { thread }, { enabled: !!thread, poll: 8_000 });
  const toast = useToast();
  const end = useRef<HTMLDivElement>(null);
  const n = q.data?.messages?.length;
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [n]);
  const refresh = () => { void q.refetch(); if (thread) void t.refetch(); };
  const run = async (fn: () => Promise<unknown>, msg?: string) => { try { await fn(); if (msg) toast(msg); refresh(); } catch (e) { toast(apiMessage(e), 'error'); } };
  return <Load q={q}>{() => { const c = q.data; return <>
    {T(`${c.kind === 'channel' ? '# ' : ''}${c.name}`, <>{c.topic}{c.context?.label && <> · about {c.context.label}</>}{c.external && ' · includes external participants'}{c.legalHold && ' · under legal hold'}</>,
      <div className="row">
        <Button size="sm" variant="outline" onClick={() => run(() => api.get(`conversations/${id}/summary`).then(setAi))}>Summarise</Button>
        {c.myRole && <Button size="sm" variant="ghost" onClick={() => run(() => api.post(`conversations/${id}/mute`, {}), c.muted ? 'Unmuted' : 'Muted')}>{c.muted ? 'Unmute' : 'Mute'}</Button>}
        {c.canManage && c.kind !== 'direct' && <Button size="sm" variant="ghost" onClick={() => setAddOpen(true)}>Add people</Button>}
        {c.myRole && c.kind !== 'direct' && <Button size="sm" variant="ghost" onClick={() => window.confirm('Leave this conversation?') && run(() => api.del(`conversations/${id}/participants/${c.participants.find((p: any) => p.role === c.myRole)?.id ?? ''}`))}>Leave</Button>}
      </div>)}
    {c.reviewing && <Alert tone="warning">You’re reviewing a conversation you’re not part of. This access is recorded in the audit log.</Alert>}
    {ai && <Card title="AI summary"><Alert tone="info">{ai.note}</Alert>
      {ai.keyPoints?.length > 0 && <><strong className="small">Key points</strong><ul className="small">{ai.keyPoints.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul></>}
      {ai.decisions?.length > 0 && <><strong className="small">Decisions</strong><ul className="small">{ai.decisions.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul></>}
      {ai.actions?.length > 0 && <><strong className="small">Possible action items</strong><ul className="small">{ai.actions.map((x: any, i: number) => <li key={i}>{x.owner}: {x.action}{x.due ? ` (by ${x.due})` : ''}</li>)}</ul></>}
      {ai.questions?.length > 0 && <><strong className="small">Open questions</strong><ul className="small">{ai.questions.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul></>}
      <Button size="sm" variant="ghost" onClick={() => setAi(null)}>Close</Button></Card>}
    {addOpen && <Dialog title="Add people" onClose={() => setAddOpen(false)} footer={<Button onClick={async () => { for (const p of add) await run(() => api.post(`conversations/${id}/participants`, { user_id: p.id })); setAdd([]); setAddOpen(false); }}>Add</Button>}>
      <PeoplePicker value={add} onChange={setAdd} /></Dialog>}
    <div className={thread ? 'grid grid--2' : undefined}>
      <Card>
        <div style={{ maxHeight: '58vh', overflow: 'auto' }}>
          {c.messages.length === 0 && <Note>No messages yet — say hello.</Note>}
          {c.messages.map((m: any) => <Bubble key={m.id} m={m} conv={c} refresh={refresh} onReply={() => setThread(m.id)} />)}
          <div ref={end} /></div>
        <Composer conv={c} refresh={refresh} />
        <DraftHelper id={id!} />
      </Card>
      {thread && <Card title="Thread"><Load q={t}>{() => <>
        {c.messages.filter((m: any) => m.id === thread).map((m: any) => <Bubble key={m.id} m={m} conv={c} refresh={refresh} />)}
        <div style={{ marginLeft: 16 }}>{t.data.messages.map((m: any) => <Bubble key={m.id} m={m} conv={c} refresh={refresh} />)}</div>
        <Composer conv={c} parent={thread} refresh={refresh} />
        <Button size="sm" variant="ghost" onClick={() => setThread(null)}>Close thread</Button></>}</Load></Card>}
    </div>
    <Card title="Members"><div className="row small">{c.participants.map((p: any) => <span key={p.id} className="chip">{p.name}{p.role !== 'member' ? ` · ${p.role}` : ''}</span>)}</div></Card>
  </>; }}</Load>;
}

function DraftHelper({ id }: { id: string }) {
  const [d, setD] = useState<any>(null);
  const toast = useToast();
  return <div style={{ marginTop: 6 }}>
    {!d ? <Button size="sm" variant="ghost" onClick={() => api.get(`conversations/${id}/draft`).then(setD).catch((e) => toast(apiMessage(e), 'error'))}>Suggest a reply</Button>
      : <Alert tone="info">{d.draft || d.note} {d.draft && <><Button size="sm" variant="ghost" onClick={() => { void navigator.clipboard?.writeText(d.draft); toast('Copied — paste, edit and send it yourself'); }}>Copy</Button></>}
        <Button size="sm" variant="ghost" onClick={() => setD(null)}>Dismiss</Button><div className="xs muted">{d.note}</div></Alert>}
  </div>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Announcements
// ---------------------------------------------------------------------------------------------------------------------
export function Announcements() {
  const [st, setSt] = useState('');
  const q = useR('announcements', st ? { status: st } : {});
  const [open, setOpen] = useState<null | 'normal' | 'emergency'>(null);
  const act = useAction(({ id, action, reason }: any) => api.post(`announcements/${id}/${action}`, { reason }), [K], 'Done');
  const create = useAction((b: any) => api.post('announcements', b), [K], 'Announcement saved');
  const go = (id: string, action: string, needReason = false) => {
    const reason = needReason ? window.prompt('Reason') : undefined;
    if (needReason && !reason) return;
    act.mutate({ id, action, reason });
  };
  return <>{T('Announcements', 'Official announcements go draft → approval → published, with audience, acknowledgement and delivery tracking. Emergency messages go out at once with a recorded reason.',
    <div className="row">{q.data?.canEmergency && <Button variant="outline" onClick={() => setOpen('emergency')}>Emergency message</Button>}{q.data?.canCreate && <Button onClick={() => setOpen('normal')}>New announcement</Button>}</div>)}
    {open && <FormDialog title={open === 'emergency' ? 'Emergency message' : 'New announcement'} submitLabel={open === 'emergency' ? 'Send now' : 'Save draft'} onClose={() => setOpen(null)}
      intro={open === 'emergency' ? <Alert tone="error">Goes to everyone in the audience immediately, on every configured channel, overriding ordinary preferences and quiet hours. Recipients must acknowledge it. Your reason is audited.</Alert> : undefined}
      fields={[{ name: 'title', label: 'Title', required: true }, { name: 'body', label: 'Message', type: 'textarea', required: true },
        ...(open === 'normal' ? [{ name: 'level', label: 'Level', type: 'select', options: (q.data?.levels ?? []).filter((l: any) => l.value !== 'emergency') },
          { name: 'category', label: 'Category', type: 'select', options: ['company', 'policy', 'maintenance', 'operational', 'security', 'feature'].map((v) => ({ value: v, label: humanize(v) })) },
          { name: 'priority', label: 'Priority', type: 'select', options: ['normal', 'important', 'critical'].map((v) => ({ value: v, label: humanize(v) })) },
          { name: 'requires_ack', label: 'Requires acknowledgement', type: 'checkbox' }, { name: 'starts_at', label: 'Show from', type: 'datetime' }, { name: 'ends_at', label: 'Show until', type: 'datetime' }]
          : [{ name: 'reason', label: 'Why does this go out without approval?', required: true }]),
        { name: 'channels', label: 'Also send by', type: 'multiselect', options: ['email', 'sms', 'push', 'whatsapp'].map((v) => ({ value: v, label: humanize(v) })) }] as any}
      onSubmit={(v: any) => create.mutateAsync(open === 'emergency' ? { ...v, level: 'emergency', publish_now: true } : v).then(() => setOpen(null))} />}
    <Card><div className="row">{['', 'draft', 'review', 'approved', 'published', 'withdrawn'].map((s) => <Button key={s} size="sm" variant={st === s ? 'primary' : 'ghost'} onClick={() => setSt(s)}>{s ? humanize(s) : 'All'}</Button>)}</div></Card>
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="No announcements" columns={[
      { key: 't', label: 'Announcement', render: (a: any) => <><strong>{a.title}</strong><div className="xs muted">{a.number} · {a.levelLabel} · {humanize(a.priority)}{a.requiresAck ? ' · acknowledgement required' : ''}{a.author ? ` · by ${a.author}` : ''}</div><div className="xs">{a.body.slice(0, 160)}</div></> },
      { key: 's', label: 'Status', render: (a: any) => <Status value={a.status === 'published' ? 'approved' : a.status === 'withdrawn' ? 'rejected' : 'pending'} label={a.statusLabel} /> },
      { key: 'd', label: 'Reach', render: (a: any) => a.status === 'published' || a.status === 'withdrawn' ? <span className="xs">{a.recipients} people · {a.viewed} read{a.requiresAck ? ` · ${a.acknowledged} acknowledged` : ''}{a.overdueAck ? ` · ${a.overdueAck} overdue` : ''}{a.failed ? ` · ${a.failed} failed` : ''}</span> : '—' },
      { key: 'a', label: '', render: (a: any) => <div className="row">
        {a.status === 'draft' && <Button size="sm" variant="outline" onClick={() => go(a.id, 'submit')}>Submit for approval</Button>}
        {a.status === 'review' && <Link className="btn btn--ghost btn--sm" to="/approvals">In approvals</Link>}
        {a.status === 'approved' && q.data.canApprove && <Button size="sm" onClick={() => go(a.id, 'publish')}>Publish</Button>}
        {a.status === 'published' && q.data.canApprove && <Button size="sm" variant="ghost" onClick={() => go(a.id, 'withdraw', true)}>Withdraw</Button>}</div> }]} /></Card>}</Load>
    <Note>Announcements you publish here appear on everyone’s Business OS home page. Authors can’t approve their own.</Note></>;
}

// ---------------------------------------------------------------------------------------------------------------------
// Registers with extras
// ---------------------------------------------------------------------------------------------------------------------
function MeetingExtra({ d, refresh }: { d: any; refresh: () => void }) {
  const tasks = useAction(() => api.post(`meetings/${d.id}/tasks`, {}), [K], 'Tasks created for attendees');
  const sum = useAction(() => api.post(`meetings/${d.id}/summary`, {}), [K], 'Summary drafted — review it before sharing');
  const reviewed = useAction(() => api.post(`meetings/${d.id}/review-summary`, {}), [K], 'Marked as reviewed');
  const file = useAction(() => api.post(`meetings/${d.id}/file`, {}), [K], 'Minutes filed to Documents as a draft');
  return <div className="stack">
    {d.virtualLink && <a className="small" href={d.virtualLink} target="_blank" rel="noreferrer noopener">Join video call ↗</a>}
    <Card title="Action items">{(d.actionItems ?? []).length ? <ul className="small">{d.actionItems.map((a: any, i: number) => <li key={i}>{a.text}{a.due ? ` · due ${a.due}` : ''} {a.taskId || a.task_id ? <Status value="approved" label="Task created" /> : null}</li>)}</ul> : <Note>Add action items (with an attendee as owner) when you edit the meeting.</Note>}
      {d.canManage && <div className="row"><Button size="sm" variant="outline" loading={tasks.isPending} onClick={() => tasks.mutate(undefined as any, { onSuccess: refresh })}>Create tasks</Button></div>}</Card>
    {d.canManage && <Card title="Minutes & summary">
      {d.aiSummary && <><pre className="xs" style={{ whiteSpace: 'pre-wrap' }}>{d.aiSummary}</pre>{!d.aiSummaryReviewed && <Alert tone="info">AI-assisted draft — check it, then mark it as reviewed. <Button size="sm" variant="ghost" onClick={() => reviewed.mutate(undefined as any, { onSuccess: refresh })}>Mark reviewed</Button></Alert>}</>}
      <div className="row"><Button size="sm" variant="outline" onClick={() => sum.mutate(undefined as any, { onSuccess: refresh })}>Summarise notes</Button>
        {d.notesDocument ? <Link className="small" to={`/documents/library?open=${d.notesDocument.id}`}>Minutes: {d.notesDocument.number}</Link>
          : <Button size="sm" variant="outline" onClick={() => file.mutate(undefined as any, { onSuccess: refresh })}>File minutes to Documents</Button>}</div></Card>}
    <Card title="Invitations"><DeliveryStats s={d.deliveries} /></Card>
  </div>;
}
export const Meetings = () => <Reg kind="meetings" title="Meetings" desc="Agenda, notes, decisions and action items. Action items become tasks for attendees; formal minutes are filed to Documents & Knowledge." extra={(d, r) => <MeetingExtra d={d} refresh={r} />} />;
export const Correspondence = () => <Reg kind="correspondence" title="Correspondence" desc="Formal letters, notices and official responses. Outgoing correspondence is approved before it’s sent; responses are tracked against a due date."
  extra={(d) => <Card title="Delivery"><DeliveryStats s={d.deliveries} /></Card>} />;

function TemplatePreview({ d }: { d: any }) {
  const [vals, setVals] = useState<Record<string, string>>({});
  const [out, setOut] = useState<any>(null);
  const toast = useToast();
  return <Card title="Preview">
    {(d.variables ?? []).map((v: string) => <label key={v} className="field"><span className="field__label">{d.safeVariables?.[v] ?? v}</span>
      <input className="field__input" value={vals[v] ?? ''} onChange={(e) => setVals({ ...vals, [v]: e.target.value })} /></label>)}
    <Button size="sm" variant="outline" onClick={() => api.post(`templates/${d.id}/preview`, { values: vals }).then(setOut).catch((e) => toast(apiMessage(e), 'error'))}>Preview</Button>
    {out && <div className="small" style={{ marginTop: 8 }}>{out.subject && <strong>{out.subject}<br /></strong>}<span style={{ whiteSpace: 'pre-wrap' }}>{out.body}</span><div className="xs muted">{out.length} characters</div></div>}
  </Card>;
}
export const Templates = () => <Reg kind="templates" title="Templates" desc="Templates per channel and language, approved before use. Only safe, declared variables are allowed." extra={(d) => <TemplatePreview d={d} />} />;
export const Broadcasts = () => <Reg kind="broadcasts" title="Broadcasts" desc="Controlled bulk communication for internal, operational, service and emergency messages. Large audiences and external channels need approval; marketing campaigns belong in Marketing."
  extra={(d) => <div className="stack"><Card title="Audience"><p className="small">About {d.estimatedRecipients} people{d.needsApproval ? ' — needs approval before sending.' : '.'}</p></Card><Card title="Delivery"><DeliveryStats s={d.deliveries} /></Card></div>} />;
export const Deliveries = () => <Reg kind="deliveries" title="Delivery log" desc="Every delivery attempt per recipient and channel, with the real outcome and failure reason." />;
export const Providers = () => <Reg kind="providers" title="Channels & providers" desc="In-app delivery is always on. Email, SMS, WhatsApp, push and webhooks stay off until a provider is connected and activated — credentials live in server settings, never here." />;
export const AdminConversations = () => <Reg kind="conversations" title="All conversations" desc="Administration: members, legal hold and archive. Message content is not shown here." />;
export const Moderation = () => <Reg kind="reports" title="Moderation" desc="Reported messages. Actioning hides the message from others; the original stays for audit."
  extra={(d) => <Card title="Reported message"><div className="small"><strong>{d.message?.author}</strong> · {fmtDateTime(d.message?.at)}</div><p className="small" style={{ whiteSpace: 'pre-wrap' }}>{d.message?.body}</p>
    {d.message?.flags?.length > 0 && <div className="xs">Flags: {d.message.flags.join(', ')}</div>}<Link className="xs" to={`${ROOT}/conversations/${d.conversation?.id}`}>Conversation {d.conversation?.number}</Link></Card>} />;

// ---------------------------------------------------------------------------------------------------------------------
// Preferences, health, settings
// ---------------------------------------------------------------------------------------------------------------------
export function Preferences() {
  const q = useR('preferences');
  const save = useAction((b: any) => api.patch('preferences', b), [K], 'Preferences saved');
  const [f, setF] = useState<any>(null);
  return <>{T('My preferences', 'How you hear about ordinary messages. Emergency and security messages, approvals and mandatory notices always reach you.')}
    <Load q={q}>{() => { const s = f ?? q.data; const set = (k: string, v: any) => setF({ ...s, [k]: v }); return <Card><div className="stack">
      <Alert tone="info">{q.data.note}</Alert>
      {['email', 'sms', 'push', 'whatsapp'].map((ch) => <label key={ch} className="small"><input type="checkbox" checked={!!s[ch]} onChange={(e) => set(ch, e.target.checked)} /> {humanize(ch)}</label>)}
      <label className="field"><span className="field__label">Digest</span><select className="field__input" value={s.digest} onChange={(e) => set('digest', e.target.value)}>
        <option value="off">Off — notify me as things happen</option><option value="daily">Daily digest</option><option value="weekly">Weekly digest</option></select></label>
      <div className="row"><label className="field"><span className="field__label">Quiet hours from</span><input type="time" className="field__input" value={s.quietStart ?? ''} onChange={(e) => set('quietStart', e.target.value)} /></label>
        <label className="field"><span className="field__label">to</span><input type="time" className="field__input" value={s.quietEnd ?? ''} onChange={(e) => set('quietEnd', e.target.value)} /></label></div>
      <Note>During quiet hours, ordinary messages to email, SMS, push and WhatsApp wait until they end. In-app messages still arrive silently.</Note>
      {q.data.mutedTypes?.length > 0 && <Note>Muted notification types: {q.data.mutedTypes.map(humanize).join(', ')} — change them in your profile.</Note>}
      <div className="row"><Button loading={save.isPending} onClick={() => save.mutate({ email: s.email, sms: s.sms, push: s.push, whatsapp: s.whatsapp, digest: s.digest, quiet_start: s.quietStart || '', quiet_end: s.quietEnd || '' }, { onSuccess: () => setF(null) })}>Save</Button></div>
    </div></Card>; }}</Load></>;
}

export function Health() {
  const q = useR('health', {}, { poll: 60_000 });
  return <>{T('Delivery health', 'Providers, queue, failures and latency over the last 24 hours. Volumes and outcomes only — never message content.')}
    <Load q={q}>{() => { const h = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Deliveries (24 h)', value: fmtNumber(h.deliveries24h) }, { label: 'Failure rate', value: `${h.failureRate}%`, tone: h.failureRate > 5 ? 'danger' : undefined },
        { label: 'Queued', value: h.queue }, { label: 'Avg. time to send', value: h.avgLatencySeconds != null ? `${h.avgLatencySeconds}s` : '—' },
        { label: 'Rate-limited', value: h.rateLimited24h }, { label: 'Flagged messages', value: h.flagged24h }, { label: 'Open reports', value: h.openReports },
        { label: 'Replies overdue', value: h.responsesOverdue }] as any} />
      <div className="grid grid--2">
        <Card title="Channels" flush><DataTable rows={h.providers} columns={[{ key: 'c', label: 'Channel', render: (p: any) => <><strong>{p.channel}</strong><div className="xs muted">{p.name}{p.provider ? ` · ${p.provider}` : ''}</div></> },
          { key: 's', label: 'Status', render: (p: any) => <Status value={p.status === 'active' ? 'approved' : p.status === 'not_configured' || p.status === 'disabled' ? 'pending' : 'rejected'} label={humanize(p.status)} /> },
          { key: 'r', label: 'Delivery receipts', render: (p: any) => (p.receipts ? 'Yes' : 'Submission only') }]} /></Card>
        <Card title="Failures by reason">{Object.keys(h.failures).length ? <ul className="small">{Object.entries(h.failures).map(([k, v]) => <li key={k}>{humanize(k)}: {String(v)}</li>)}</ul> : <Note>No failures.</Note>}
          <strong className="small">By channel</strong><ul className="small">{Object.entries(h.byChannel).map(([k, v]) => <li key={k}>{humanize(k)}: {String(v)}</li>)}</ul></Card>
        <Card title="Recent broadcasts" flush><DataTable rows={h.recentBroadcasts} empty="None" columns={[{ key: 't', label: 'Broadcast', render: (b: any) => <Link to={`${ROOT}/broadcasts?open=${b.id}`}>{b.number} · {b.title}</Link> },
          { key: 's', label: 'Status', render: (b: any) => humanize(b.status) }, { key: 'd', label: 'Delivered', render: (b: any) => `${b.deliveries.byStatus.delivered ?? 0} / ${b.deliveries.total}` }]} /></Card>
        <Card title="Active conversations"><ul className="small">{Object.entries(h.conversations).map(([k, v]) => <li key={k}>{humanize(k)}: {String(v)}</li>)}</ul></Card>
      </div><Note>{h.note}</Note></div>; }}</Load></>;
}

export function Settings() {
  const q = useR('settings');
  const save = useAction((b: any) => api.patch('settings', b), [K], 'Settings saved');
  const jobs = useAction(() => api.post('jobs', {}), [K], 'Queue processed');
  const [f, setF] = useState<any>(null);
  const NUM: [string, string][] = [['messagesPerMinute', 'Messages per person per minute'], ['bulkApprovalThreshold', 'Broadcasts above this many people need approval'],
    ['maxBroadcastRecipients', 'Largest broadcast audience'], ['orgSendsPerHour', 'Organization-wide deliveries per hour'], ['editWindowMinutes', 'Messages can be edited for (minutes)'],
    ['messageRetentionDays', 'Keep message text for (days, blank = keep)'], ['retryLimit', 'Delivery retries']];
  const snake = (k: string) => k.replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`);
  return <>{T('Settings', 'Rate limits, approval thresholds, edit window, retention, organization quiet hours and external participants.')}
    <Load q={q}>{() => { const s = f ?? q.data; const dis = !q.data.canConfigure; return <Card><div className="stack">
      {NUM.map(([k, label]) => <label key={k} className="field"><span className="field__label">{label}</span><input type="number" className="field__input" disabled={dis} value={s[k] ?? ''} onChange={(e) => setF({ ...s, [k]: e.target.value })} /></label>)}
      <div className="row"><label className="field"><span className="field__label">Organization quiet hours from</span><input type="time" className="field__input" disabled={dis} value={s.quietStart ?? ''} onChange={(e) => setF({ ...s, quietStart: e.target.value })} /></label>
        <label className="field"><span className="field__label">to</span><input type="time" className="field__input" disabled={dis} value={s.quietEnd ?? ''} onChange={(e) => setF({ ...s, quietEnd: e.target.value })} /></label></div>
      <label className="small"><input type="checkbox" disabled={dis} checked={!!s.allowExternalParticipants} onChange={(e) => setF({ ...s, allowExternalParticipants: e.target.checked })} /> Allow partner and external participants in conversations</label>
      <Note>Retention never removes messages in conversations under legal hold. Set the period your policy requires.</Note>
      {!dis && <div className="row"><Button loading={save.isPending} onClick={() => save.mutate(Object.fromEntries([...NUM.map(([k]) => [snake(k), s[k] === '' ? null : s[k]]), ['quiet_start', s.quietStart || ''], ['quiet_end', s.quietEnd || ''], ['allow_external_participants', s.allowExternalParticipants]]), { onSuccess: () => setF(null) })}>Save</Button>
        <Button variant="outline" loading={jobs.isPending} onClick={() => jobs.mutate(undefined as any)}>Process queue now</Button></div>}
    </div></Card>; }}</Load></>;
}

export function ConversationRedirect() {
  const [sp] = useSearchParams();
  const nav = useNavigate();
  useEffect(() => { const id = sp.get('open'); if (id) nav(`${ROOT}/conversations/${id}`, { replace: true }); }, [sp, nav]);
  return <AdminConversations />;
}
