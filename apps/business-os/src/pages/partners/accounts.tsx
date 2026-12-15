/* eslint-disable @typescript-eslint/no-explicit-any */
/** Partner App oversight: every Click Partner account — review, documents, suspension, listings, team and support. */
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Button } from '@click/ui';
import { partnersOs } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, Status, Tabs } from '../../components/ui';
import { Load, RK, RT, useR } from './index';

const TONE: Record<string, any> = { success: 'approved', danger: 'rejected', warning: 'pending', info: 'pending' };
const st = (r: any) => <Status value={TONE[r.tone] ?? 'neutral'} label={r.statusLabel} />;

export function PartnerAccounts() {
  const [params, setParams] = useSearchParams();
  const status = params.get('status') ?? '';
  const [q, setQ] = useState(params.get('q') ?? '');
  const [page, setPage] = useState(1);
  const sum = useR('accounts/summary');
  const list = useR('accounts', { status, q: params.get('q') ?? '', page });
  const open = params.get('open');
  const set = (k: string, v: string) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n); setPage(1); };
  return <>{RT('Partner accounts', 'Every business on the Click Partner App. Review, verify, suspend and connect them here; partners see each decision at once.')}
    <div className="stack">
      <Load q={sum}>{() => <Kpis items={[
        { label: 'Partners', value: sum.data.total, to: '/partners/accounts' },
        { label: 'Waiting for review', value: sum.data.pendingVerification, tone: sum.data.pendingVerification ? 'alert' : undefined, to: '/partners/accounts?status=verification_pending' },
        { label: 'Documents to check', value: sum.data.pendingDocuments, tone: sum.data.pendingDocuments ? 'alert' : undefined, to: '/partners/accounts?status=attention' },
        { label: 'Open support requests', value: sum.data.openSupport, to: '/partners/support' },
        { label: 'Profile changes to inspect', value: sum.data.pendingChanges, to: '/approvals' },
        { label: 'Online now', value: sum.data.onlineNow, tone: 'good' }]} />}</Load>
      <Card flush title={<Tabs value={status} onChange={(v) => set('status', v)} items={[{ value: '', label: 'All' }, { value: 'attention', label: 'Needs attention' },
        { value: 'verification_pending', label: 'Waiting for review' }, { value: 'active', label: 'Active' }, { value: 'verified', label: 'Verified' },
        { value: 'suspended', label: 'Suspended' }, { value: 'rejected', label: 'Rejected' }, { value: 'inactive', label: 'Closed' }, { value: 'draft', label: 'Signing up' }]} />}
        actions={<form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); set('q', q.trim()); }}>
          <input className="input" type="search" aria-label="Search partners" placeholder="Name, code, city or phone" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button size="sm" type="submit">Search</Button></form>}>
        <Load q={list}>{() => <>
          <DataTable rows={list.data.results} onRow={(r: any) => set('open', r.id)} empty="No partners here" columns={[
            { key: 'n', label: 'Partner', render: (r: any) => <><strong>{r.name}</strong><div className="xs muted mono">{r.code || 'not submitted'} · {r.category}</div></> },
            { key: 't', label: 'Type', render: (r: any) => <span className="small">{r.type}</span> },
            { key: 'c', label: 'City', render: (r: any) => r.city || '—' },
            { key: 'o', label: 'Owner', render: (r: any) => <span className="small">{r.owner || '—'}</span> },
            { key: 'a', label: 'Attention', render: (r: any) => <span className="xs">{[r.pendingDocuments ? `${r.pendingDocuments} document${r.pendingDocuments > 1 ? 's' : ''}` : '',
              r.openRequests ? `${r.openRequests} request${r.openRequests > 1 ? 's' : ''}` : ''].filter(Boolean).join(' · ') || '—'}</span> },
            { key: 's', label: 'Status', render: (r: any) => <>{st(r)}{r.isAvailable && <div className="xs muted">Online</div>}</> }]} />
          {(list.data.next || page > 1) && <div className="row" style={{ gap: 8, padding: 12 }}>
            <Button size="sm" variant="ghost" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" variant="ghost" disabled={!list.data.next} onClick={() => setPage(page + 1)}>Next</Button></div>}
        </>}</Load>
      </Card>
    </div>
    {open && <PartnerAccount id={open} onClose={() => set('open', '')} />}</>;
}

type Pending = { action: string; title: string; label: string; reason?: boolean; extra?: Record<string, unknown>; submit: string } | null;

export function PartnerAccount({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useR(`accounts/${id}`);
  const [dlg, setDlg] = useState<Pending>(null);
  const act = useAction(({ action, body }: { action: string; body?: Record<string, unknown> }) => partnersOs.post(`accounts/${id}/${action}`, body ?? {}), [RK], 'Saved — the partner has been told');
  const d = q.data;
  const ask = (p: NonNullable<Pending>) => setDlg(p);
  const LC: Record<string, NonNullable<Pending>> = {
    activate: { action: 'activate', title: 'Activate partner', label: 'Note (optional)', submit: 'Activate' },
    reactivate: { action: 'reactivate', title: 'Reactivate partner', label: 'Note (optional)', submit: 'Reactivate' },
    suspend: { action: 'suspend', title: 'Suspend partner', label: 'Reason (the partner sees this)', reason: true, submit: 'Suspend' },
    close: { action: 'close', title: 'Close partner account', label: 'Reason (the partner sees this)', reason: true, submit: 'Close account' },
  };
  return <Dialog wide title={d ? `${d.name}${d.code ? ` · ${d.code}` : ''}` : 'Partner'} onClose={onClose}>
    <Load q={q}>{() => <div className="stack">
      <div className="row row--wrap" style={{ gap: 8, alignItems: 'center' }}>
        {st(d)}<span className="small muted">{d.type} · {d.category}{d.city ? ` · ${d.city}` : ''} · {d.isAvailable ? 'Online' : 'Offline'}</span>
        <span style={{ flex: 1 }} />
        {d.can.verify && <Button size="sm" onClick={() => ask({ action: 'approve', title: 'Approve verification', label: 'Note (optional)', submit: 'Approve' })}>Approve</Button>}
        {d.can.reject && <Button size="sm" variant="ghost" onClick={() => ask({ action: 'reject', title: 'Reject verification', label: 'What should the partner fix?', reason: true, submit: 'Reject' })}>Reject</Button>}
        {d.can.lifecycle.filter((k: string) => LC[k]).map((k: string) => <Button key={k} size="sm" variant={k === 'suspend' || k === 'close' ? 'ghost' : undefined} onClick={() => ask(LC[k]!)}>{LC[k]!.submit}</Button>)}
        {d.can.connect && <Button size="sm" variant="outline" disabled={act.isPending} onClick={() => act.mutate({ action: 'connect' })}>Connect listing</Button>}
      </div>
      {d.status === 'verification_pending' && <Alert tone="warning">This partner submitted their business for review{d.verification ? ` on ${fmtDate(d.verification.submittedAt)}` : ''}. Check the documents below, then approve or reject.</Alert>}
      {d.status === 'suspended' && <Alert tone="error">Suspended — customers can’t see or book this partner. {d.history[0]?.note}</Alert>}
      <div className="grid grid--2">
        <Card title="Business">
          <dl className="kv small">
            <dt>Contact</dt><dd>{d.profile.contactName || '—'}{d.profile.email ? ` · ${d.profile.email}` : ''}</dd>
            <dt>Phone</dt><dd>{d.profile.businessPhone || '—'}</dd>
            <dt>Address</dt><dd>{d.address ? <>{d.address.line}{!d.address.pinned && <span className="muted"> (not pinned on map)</span>}</> : '—'}</dd>
            <dt>About</dt><dd>{d.profile.description || '—'}</dd>
            <dt>Reviews</dt><dd>{d.reviews.count ? `${d.reviews.average} ★ from ${d.reviews.count}` : 'No reviews yet'}</dd>
            <dt>Joined</dt><dd>{fmtDate(d.createdAt)}</dd>
          </dl>
        </Card>
        <Card title="Customer listings" flush>
          <DataTable rows={d.listings.map((l: any, i: number) => ({ ...l, id: String(i) }))} empty={['verified', 'active', 'suspended', 'inactive'].includes(d.status) ? (d.listingConnected ? 'Matched to customers directly — nothing to list' : 'Not connected yet') : 'Created when the verification is approved'} columns={[
            { key: 'l', label: 'Listing', render: (l: any) => <><strong className="small">{l.label}</strong>{l.hint && <div className="xs muted">{l.hint}</div>}</> },
            { key: 's', label: 'Customers', render: (l: any) => <Status value={l.visible ? 'approved' : 'pending'} label={l.visible ? 'Visible' : humanize(l.state)} /> },
            { key: 'a', label: '', render: (l: any) => l.canList && d.can.list && <Button size="sm" variant="ghost" onClick={() => ask({ action: l.state === 'listed' ? 'unlist' : 'list',
              title: l.state === 'listed' ? 'Unlist for customers' : 'List for customers', label: 'Note to the partner (optional)', extra: { kind: l.kind },
              submit: l.state === 'listed' ? 'Unlist' : 'List' })}>{l.state === 'listed' ? 'Unlist' : 'List'}</Button> }]} />
        </Card>
      </div>
      <Card title="Documents" flush><DataTable rows={d.documents.map((x: any) => ({ ...x, id: x.key }))} empty="No documents required" columns={[
        { key: 'l', label: 'Document', render: (x: any) => <><strong className="small">{x.label}</strong>{x.number && <div className="xs muted mono">{x.number}</div>}</> },
        { key: 'e', label: 'Expires', render: (x: any) => x.expiresOn ? fmtDate(x.expiresOn) : '—' },
        { key: 's', label: 'State', render: (x: any) => <><Status value={x.state === 'verified' ? 'approved' : ['rejected', 'expired', 'missing'].includes(x.state) ? 'rejected' : 'pending'} label={x.stateLabel} />
          {x.reviewNote && <div className="xs muted">{x.reviewNote}</div>}</> },
        { key: 'a', label: '', render: (x: any) => d.can.documents && x.id && x.state !== 'missing' && <span className="row" style={{ gap: 4 }}>
          {x.state !== 'verified' && <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate({ action: 'document', body: { documentId: x.id, approve: true } })}>Verify</Button>}
          {x.state !== 'rejected' && <Button size="sm" variant="ghost" onClick={() => ask({ action: 'document', title: `Reject ${x.label}`, label: 'What’s wrong with it?', reason: true,
            extra: { documentId: x.id, approve: false }, submit: 'Reject' })}>Reject</Button>}</span> }]} /></Card>
      <div className="grid grid--2">
        <Card title="Team" flush><DataTable rows={d.team} empty="No team" columns={[
          { key: 'n', label: 'Member', render: (m: any) => <>{m.name}<div className="xs muted mono">{m.phone}</div></> },
          { key: 'r', label: 'Role', render: (m: any) => <>{m.roleLabel}{!m.isActive && <div className="xs muted">Paused</div>}</> },
          { key: 's', label: 'Last sign-in', render: (m: any) => <span className="xs">{m.lastSignIn ? fmtDateTime(m.lastSignIn) : 'Never'}</span> }]} /></Card>
        <Card title="Support requests" actions={<Link className="small" to="/partners/support">All requests</Link>} flush><DataTable rows={d.support} empty="No requests"
          columns={[{ key: 's', label: 'Request', render: (t: any) => <Link to={`/partners/support?open=${t.id}`}><strong className="small">{t.subject}</strong></Link> },
            { key: 'r', label: 'Status', render: (t: any) => <Status value={t.isOpen ? 'pending' : 'approved'} label={t.statusLabel} /> }]} /></Card>
      </div>
      {d.changes.length > 0 && <Card title="Profile & payout changes" actions={<Link className="small" to="/approvals">Approvals inbox</Link>} flush><DataTable rows={d.changes} columns={[
        { key: 'k', label: 'Change', render: (c: any) => c.kind }, { key: 'a', label: 'Sent', render: (c: any) => fmtDateTime(c.at) },
        { key: 's', label: 'Status', render: (c: any) => <Status value={c.status === 'approved' ? 'approved' : c.status === 'pending' ? 'pending' : 'rejected'} label={c.statusLabel} /> }]} /></Card>}
      <Card title="Status history" flush><DataTable rows={d.history.map((h: any, i: number) => ({ ...h, id: String(i) }))} empty="No changes yet" columns={[
        { key: 't', label: 'Change', render: (h: any) => <span className="small">{humanize(h.from || 'new')} → <strong>{humanize(h.to)}</strong></span> },
        { key: 'n', label: 'Note', render: (h: any) => <span className="xs">{h.note || '—'}</span> },
        { key: 'b', label: 'When', render: (h: any) => <span className="xs">{fmtDateTime(h.at)}{h.by ? ` · ${h.by}` : ''}</span> }]} /></Card>
    </div>}</Load>
    {dlg && <FormDialog title={dlg.title} submitLabel={dlg.submit} onClose={() => setDlg(null)}
      fields={[{ name: 'note', label: dlg.label, type: 'textarea', required: !!dlg.reason }]}
      onSubmit={(v) => act.mutateAsync({ action: dlg.action, body: { ...dlg.extra, note: v.note } })} onDone={() => setDlg(null)} />}
  </Dialog>;
}

export function PartnerSupport() {
  const [params, setParams] = useSearchParams();
  const status = params.get('status') ?? 'open';
  const open = params.get('open');
  const list = useR('support', { status });
  return <>{RT('Partner support requests', 'Questions partners raise from the Partner App. Your reply appears in their app and as a notification.')}
    <Card flush title={<Tabs value={status} onChange={(v) => setParams({ status: v })} items={[{ value: 'open', label: 'Open' }, { value: 'resolved', label: 'Resolved' }, { value: 'all', label: 'All' }]} />}>
      <Load q={list}>{() => <DataTable rows={list.data.results} onRow={(t: any) => setParams({ status, open: t.id })} empty="No requests" columns={[
        { key: 's', label: 'Request', render: (t: any) => <><strong className="small">{t.subject}</strong><div className="xs muted mono">{t.reference} · {t.categoryLabel}</div></> },
        { key: 'p', label: 'Partner', render: (t: any) => <Link to={`/partners/accounts?open=${t.partnerId}`} onClick={(e) => e.stopPropagation()}>{t.partner}</Link> },
        { key: 'u', label: 'Updated', render: (t: any) => <span className="xs">{fmtDateTime(t.updatedAt)}</span> },
        { key: 'r', label: 'Status', render: (t: any) => <Status value={t.isOpen ? 'pending' : 'approved'} label={t.statusLabel} /> }]} />}</Load>
    </Card>
    {open && <SupportThread id={open} onClose={() => setParams({ status })} />}</>;
}

function SupportThread({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useR(`support/${id}`);
  const [body, setBody] = useState('');
  const send = useAction((v: { body: string; resolve?: boolean }) => partnersOs.post(`support/${id}`, v), [RK], 'Sent to the partner');
  const t = q.data;
  return <Dialog wide title={t ? `${t.reference} · ${t.subject}` : 'Support request'} onClose={onClose}>
    <Load q={q}>{() => <div className="stack">
      <div className="small muted">{t.partner} · {t.categoryLabel} · <Status value={t.isOpen ? 'pending' : 'approved'} label={t.statusLabel} /></div>
      <div className="stack" style={{ gap: 8 }}>{t.messages.map((m: any) => <div key={m.id} className="card" style={{ padding: 10, marginLeft: m.from === 'support' ? 32 : 0, marginRight: m.from === 'support' ? 0 : 32 }}>
        <div className="xs muted">{m.from === 'support' ? 'Click. Support' : t.partner} · {fmtDateTime(m.at)}</div><div className="small" style={{ whiteSpace: 'pre-wrap' }}>{m.body}</div></div>)}</div>
      {t.status !== 'closed' && <form className="stack" onSubmit={(e) => { e.preventDefault(); send.mutate({ body }, { onSuccess: () => setBody('') }); }}>
        <label className="small" htmlFor="reply">Reply</label>
        <textarea id="reply" className="input" rows={3} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} />
        <div className="row" style={{ gap: 8 }}>
          <Button type="submit" size="sm" disabled={!body.trim() || send.isPending}>Send reply</Button>
          {t.isOpen && <Button type="button" size="sm" variant="ghost" disabled={send.isPending} onClick={() => send.mutate({ body, resolve: true }, { onSuccess: () => setBody('') })}>{body.trim() ? 'Send and resolve' : 'Mark resolved'}</Button>}
        </div></form>}
    </div>}</Load>
  </Dialog>;
}
