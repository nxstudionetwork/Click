/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 10 — Customer / CRM: the relationship layer. Customer 360 reads orders, bookings, support, payments and rewards
 *  from their own modules; CRM adds interactions, segments, health, retention, feedback, consent and data quality. */
import { Fragment, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { apiMessage, crm } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status, Tabs } from '../../components/ui';

const CK = ['os', 'crm'];
const CT = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Customer / CRM" root="/crm" title={title} desc={desc} actions={actions} />;
function useC<T = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<T>({ queryKey: [...CK, path, query], queryFn: () => crm.get<T>(path, query), enabled });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
const tone = (s: string) => (['healthy', 'stable', 'done', 'loyal', 'active', 'retained', 'completed', 'merged', 'positive', 'green', 'reactivated'].includes(s) ? 'approved'
  : ['at_risk', 'critical', 'churned', 'lost', 'rejected', 'negative', 'red', 'declined', 'suspended', 'restricted', 'deactivated'].includes(s) ? 'rejected' : 'pending');
function useOpen() {
  const [params, setParams] = useSearchParams();
  return { params, open: params.get('open'), show: (id: string) => setParams({ open: id }), close: () => setParams({}) };
}
const LIFECYCLE = ['prospect', 'new', 'active', 'loyal', 'at_risk', 'churned', 'reactivated'];

export function CrmLayout() { return <ModuleShell api={crm} label="Customer / CRM" root="/crm" icon="heart" />; }

export function CrmHome() {
  const q = useC('home');
  const run = useAction(() => crm.post('jobs'), [CK], 'Health, duplicates and segments refreshed');
  return <>{CT('Customer / CRM', 'The relationship layer: one customer, one identity. Orders, payments, support and sales stay in their modules and are shown here, never copied.',
    <Button variant="outline" loading={run.isPending} onClick={() => run.mutate(undefined)}>Recompute now</Button>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Customers', value: d.customers }, { label: 'With a health score', value: d.scored, hint: d.computedAt ? `computed ${fmtDateTime(d.computedAt)}` : 'not computed yet' },
        { label: 'At risk', value: d.lifecycle.at_risk ?? 0, tone: d.lifecycle.at_risk ? 'alert' : undefined }, { label: 'Churned', value: d.lifecycle.churned ?? 0 },
        ...(d.openRetention !== undefined ? [{ label: 'Open save / win-back cases', value: d.openRetention }] : [])]} />
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone}><a href={a.link}>{a.label}</a></Alert>)}</Card>}
      <Card title="Lifecycle" flush><DataTable rows={LIFECYCLE.map((k) => ({ id: k, k, n: d.lifecycle[k] ?? 0 }))} columns={[
        { key: 'k', label: 'Stage', render: (r: any) => <Status value={tone(r.k)} label={humanize(r.k)} /> }, { key: 'n', label: 'Customers', num: true, render: (r: any) => r.n }]} /></Card>
    </div>; }}</Load></>;
}

export function Customers() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', lifecycle: o.params.get('lifecycle') ?? '', band: '', page: 1, sort: '' });
  const q = useC('customers', { q: f.q || undefined, lifecycle: f.lifecycle || undefined, band: f.band || undefined, page: f.page, sort: f.sort || undefined });
  return <>{CT('Customers', 'Contact details are masked unless your role allows them; every reveal and export is recorded.',
    <DownloadButton api={crm} path="customers" query={{ lifecycle: f.lifecycle || undefined }} filename="customers.csv" />)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Name, CL-CU- code, email or phone" aria-label="Search customers" /></div>
      <select className="field__input" aria-label="Lifecycle" value={f.lifecycle} onChange={(e) => setF({ ...f, lifecycle: e.target.value, page: 1 })}><option value="">Any lifecycle</option>
        {LIFECYCLE.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      <select className="field__input" aria-label="Health" value={f.band} onChange={(e) => setF({ ...f, band: e.target.value, page: 1 })}><option value="">Any health</option>
        {['healthy', 'stable', 'attention', 'at_risk', 'critical', 'unknown'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
      <select className="field__input" aria-label="Sort" value={f.sort} onChange={(e) => setF({ ...f, sort: e.target.value })}><option value="">Newest</option><option value="value">Highest value</option></select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(c: any) => o.show(c.code)} empty="No customers" columns={[
        { key: 'n', label: 'Customer', render: (c: any) => <><strong>{c.name}</strong><div className="xs muted mono">{c.code} · {c.email || c.phone}</div></> },
        { key: 'l', label: 'Lifecycle', render: (c: any) => (c.lifecycle ? <Status value={tone(c.lifecycle)} label={humanize(c.lifecycle)} /> : <span className="xs muted">not computed</span>) },
        { key: 'h', label: 'Health', num: true, render: (c: any) => c.health ?? '—' }, { key: 'v', label: 'Lifetime value', num: true, render: (c: any) => money(c.lifetimeValue) },
        { key: 'j', label: 'Joined', render: (c: any) => fmtDate(c.joined) }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <Customer360 code={o.open} onClose={o.close} />}</>;
}

function Customer360({ code, onClose }: { code: string; onClose: () => void }) {
  const q = useC(`customers/${code}`);
  const [tab, setTab] = useState('overview');
  const [dlg, setDlg] = useState('');
  const [rev, setRev] = useState<any>(null);
  const recompute = useAction(() => crm.post(`customers/${code}/recompute`), [CK], 'Health recomputed');
  const d = q.data;
  const reveal = async () => { try { setRev(await crm.post(`customers/${code}/reveal`, { reason: 'Customer contact' })); } catch (e) { setRev({ error: apiMessage(e) }); } };
  return <Dialog title={d ? `${d.name} · ${d.code}` : 'Customer 360'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap">{d.lifecycle && <Status value={tone(d.lifecycle)} label={humanize(d.lifecycle)} />}<Status value={tone(d.band)} label={`Health ${d.health ?? '—'}`} />
      <span className="small muted">{rev && !rev.error ? `${rev.email} · ${rev.phone}` : `${d.email} · ${d.phone}`} · joined {fmtDate(d.joined)} · {d.language}</span>
      {d.masked && !rev && <Button size="sm" variant="ghost" onClick={() => void reveal()}>Reveal contact</Button>}
      {d.types.map((t: string) => <span key={t} className="chip">{humanize(t)}</span>)}
      {d.relationshipStatus !== 'active' && <Status value="rejected" label={`${humanize(d.relationshipStatus)}${d.statusReason ? ` — ${d.statusReason}` : ''}`} />}
      {d.mergedInto && <span className="chip">Merged into {d.mergedInto}</span>}{d.linkedProfiles.length > 0 && <span className="chip">Linked: {d.linkedProfiles.join(', ')}</span>}</div>
    {rev?.error && <Alert tone="error">{rev.error}</Alert>}
    <Kpis items={[{ label: 'Orders', value: d.commerce.orders, hint: `${d.commerce.cancelled} cancelled · ${d.commerce.returns} returns` }, { label: 'Lifetime value', value: money(d.commerce.lifetimeValue) },
      { label: 'Last order', value: fmtDate(d.commerce.lastOrderAt) }, { label: 'Open support tickets', value: d.support.open ?? '—' }, { label: 'Reward points', value: d.rewards.points }]} />
    <Tabs value={tab} onChange={setTab} items={[{ value: 'overview', label: 'Overview' }, { value: 'timeline', label: 'Timeline' }, { value: 'relationship', label: 'Interactions & feedback' },
      { value: 'work', label: `Tasks & notes (${d.tasks.length})` }, ...(d.consent ? [{ value: 'privacy', label: 'Consent & privacy' }] : [])]} />
    {tab === 'overview' && <div className="stack">
      <Card title={`Onboarding · ${d.onboarding.done} / ${d.onboarding.total}`}><div className="row row--wrap">{d.onboarding.steps.map((s: any) => <span key={s.key} className="chip"
        style={{ opacity: s.done ? 1 : 0.55 }}>{s.done ? '✓' : '○'} {s.label}</span>)}</div>{d.onboarding.dropOff && <p className="xs muted">Next step: {d.onboarding.dropOff}</p>}</Card>
      <Card title="Why this health score" actions={<Button size="sm" variant="ghost" loading={recompute.isPending} onClick={() => recompute.mutate(undefined)}>Recompute</Button>}>
        {d.healthDetail ? (d.healthDetail.factors.length ? <ul className="small">{d.healthDetail.factors.map((f: any) => <li key={f.factor}>{f.points > 0 ? '+' : ''}{f.points} {f.reason} <span className="xs muted">({f.source})</span></li>)}</ul>
          : <p className="small muted">Not enough data for a score.</p>) : <p className="small muted">Not computed yet.</p>}</Card>
      <div className="grid grid--2">
        <Card title="Recent orders" flush><DataTable rows={d.commerce.recent.map((x: any) => ({ ...x, id: x.number }))} empty="No orders" columns={[
          { key: 'n', label: 'Order', render: (x: any) => <><span className="mono">{x.number}</span><div className="xs muted">{x.store}</div></> }, { key: 't', label: 'Total', num: true, render: (x: any) => money(x.total) },
          { key: 's', label: 'Status', render: (x: any) => humanize(x.status) }]} /></Card>
        <Card title="Across Click"><dl className="kv">{Object.entries(d.services).map(([k, v]) => <Fragment key={k}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></Fragment>)}
          <dt>Payments</dt><dd>{d.payments.count} captured · {d.payments.methods.join(', ') || '—'}</dd><dt>Reviews</dt><dd>{d.reviews.count} (avg {d.reviews.avgRating ? Number(d.reviews.avgRating).toFixed(1) : '—'})</dd>
          <dt>Cities</dt><dd>{[...new Set(d.addresses.map((a: any) => a.city))].join(', ') || '—'}</dd>
          {d.subscriptions && <><dt>Subscriptions</dt><dd>{d.subscriptions.map((s: any) => `${s.plan} (${s.status})`).join(', ') || 'None'}</dd></>}
          <dt>Segments</dt><dd>{d.segments.map((s: any) => s.name).join(', ') || '—'}</dd></dl></Card></div>
      {d.support.recent && <Card title="Support (Customer Support)" flush><DataTable rows={d.support.recent.map((t: any) => ({ ...t, id: t.reference }))} empty="No tickets" columns={[
        { key: 'r', label: 'Ticket', render: (t: any) => <><span className="mono">{t.reference}</span> {t.subject}</> }, { key: 's', label: 'Status', render: (t: any) => humanize(t.status) },
        { key: 'a', label: 'Opened', render: (t: any) => fmtDate(t.at) }]} /></Card>}
    </div>}
    {tab === 'work' && <div className="stack">
      <div className="row row--wrap"><Button size="sm" onClick={() => setDlg('task')}>New task</Button><Button size="sm" variant="outline" onClick={() => setDlg('note')}>Add note</Button>
        <Button size="sm" variant="outline" onClick={() => setDlg('owner')}>Assign owner</Button><Button size="sm" variant="ghost" onClick={() => setDlg('status')}>Change relationship status</Button></div>
      {d.owners.length > 0 && <p className="small">Owners: {d.owners.map((o: any) => `${o.roleLabel}: ${o.user}`).join(' · ')}</p>}
      <Card title="Open tasks" flush><DataTable rows={d.tasks} empty="No open tasks" columns={[{ key: 't', label: 'Task', render: (t: any) => <><strong>{t.title}</strong><div className="xs muted">{t.kindLabel}</div></> },
        { key: 'd', label: 'Due', render: (t: any) => <span style={{ color: t.overdue ? 'var(--c-danger)' : undefined }}>{fmtDateTime(t.dueAt)}</span> }, { key: 'o', label: 'Owner', render: (t: any) => t.owner }]} /></Card>
      <Card title="Notes" flush><DataTable rows={d.notes} empty="No notes" columns={[{ key: 'b', label: 'Note', render: (n: any) => <span className="small">{n.body}</span> },
        { key: 'c', label: '', render: (n: any) => n.confidentiality === 'confidential' && <span className="chip">Confidential</span> },
        { key: 'a', label: 'By', render: (n: any) => <span className="xs">{n.author} · {fmtDateTime(n.at)}</span> }]} /></Card></div>}
    {tab === 'timeline' && <Card flush><DataTable rows={d.timeline.map((e: any, i: number) => ({ ...e, id: String(i) }))} empty="Nothing yet" columns={[
      { key: 'a', label: 'When', render: (e: any) => <span className="xs">{fmtDateTime(e.at)}</span> }, { key: 'k', label: 'Type', render: (e: any) => <span className="chip">{e.kind}</span> },
      { key: 't', label: 'What', render: (e: any) => <>{e.title}<div className="xs muted">{e.detail}</div></> }]} /></Card>}
    {tab === 'relationship' && <div className="stack">
      <div className="row row--wrap"><Button size="sm" onClick={() => setDlg('interaction')}>Log interaction</Button><Button size="sm" variant="outline" onClick={() => setDlg('feedback')}>Record feedback</Button>
        <Button size="sm" variant="outline" onClick={() => setDlg('retention')}>Open save / win-back case</Button></div>
      <Card title="Interactions" flush><DataTable rows={d.interactions} empty="No interactions" columns={[
        { key: 'c', label: 'Interaction', render: (i: any) => <><strong>{humanize(i.channel)}</strong> · {i.subject}<div className="xs muted">{i.summary}</div></> },
        { key: 'o', label: 'Outcome', render: (i: any) => <span className="xs">{i.outcome}</span> }, { key: 'b', label: 'By', render: (i: any) => <span className="xs">{i.by} · {fmtDateTime(i.at)}</span> }]} /></Card>
      <Card title="Feedback" flush><DataTable rows={d.feedback} empty="No feedback" columns={[
        { key: 's', label: 'Source', render: (f: any) => `${humanize(f.source)}${f.score !== null ? ` · ${f.score}` : ''}` }, { key: 'c', label: 'Comment', render: (f: any) => <span className="xs">{f.comment}</span> },
        { key: 'x', label: 'Sentiment', render: (f: any) => <Status value={tone(f.sentiment)} label={f.sentiment || '—'} /> }, { key: 't', label: 'Ticket', render: (f: any) => <span className="mono xs">{f.ticket}</span> }]} /></Card>
      {d.retention.length > 0 && <Card title="Retention cases" flush><DataTable rows={d.retention} columns={[{ key: 'k', label: 'Case', render: (r: any) => `${humanize(r.kind)}: ${r.reason}` },
        { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={humanize(r.status)} /> }, { key: 'o', label: 'Outcome', render: (r: any) => <span className="xs">{r.outcome}</span> }]} /></Card>}
    </div>}
    {tab === 'privacy' && d.consent && <div className="stack">
      <div className="row"><Button size="sm" onClick={() => setDlg('consent')}>Record consent change</Button><Button size="sm" variant="outline" onClick={() => setDlg('privacy')}>Log privacy request</Button></div>
      <Card title="Consent (latest record per purpose)" flush><DataTable rows={Object.entries(d.consent.purposes).map(([k, v]: any) => ({ id: k, k, v }))} columns={[
        { key: 'p', label: 'Purpose', render: (r: any) => humanize(r.k) }, { key: 's', label: 'State', render: (r: any) => (r.v ? <Status value={r.v.granted ? 'approved' : 'rejected'} label={r.v.granted ? 'Granted' : 'Withdrawn'} /> : <span className="xs muted">No record</span>) },
        { key: 'e', label: 'Evidence', render: (r: any) => <span className="xs">{r.v ? `${r.v.evidence} · ${fmtDateTime(r.v.at)}` : ''}</span> }]} /></Card>
      <p className="xs muted">App settings: personalised {d.consent.personalized ? 'on' : 'off'}{d.consent.appPreferences.whatsappOffers !== undefined ? ` · WhatsApp offers ${d.consent.appPreferences.whatsappOffers ? 'on' : 'off'}` : ''}.</p>
      {d.privacy?.length > 0 && <Card title="Privacy requests" flush><DataTable rows={d.privacy.map((p: any) => ({ ...p, id: p.number }))} columns={[
        { key: 'n', label: 'Request', render: (p: any) => <><span className="mono">{p.number}</span> {humanize(p.kind)}</> }, { key: 's', label: 'Status', render: (p: any) => humanize(p.status) },
        { key: 'd', label: 'Due', render: (p: any) => fmtDate(p.dueOn) }]} /></Card>}</div>}
    {dlg === 'task' && <TaskForm path={`customers/${code}/tasks`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'note' && <NoteForm path={`customers/${code}/notes`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'owner' && <OwnerForm path={`customers/${code}/owners`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'status' && <FormDialog title="Relationship status" onClose={() => setDlg('')} initial={{ status: d.relationshipStatus }}
      intro={<p className="small muted">This is the CRM relationship status, not the customer's login. A reason is required and the change is recorded.</p>} fields={[
        { name: 'status', label: 'Status', type: 'select', options: ['active', 'inactive', 'suspended', 'restricted', 'deactivated'].map((v) => ({ value: v, label: humanize(v) })) },
        { name: 'reason', label: 'Reason', required: true }]} onSubmit={(v) => crm.post(`customers/${code}/status`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'interaction' && <FormDialog title="Log interaction" onClose={() => setDlg('')} initial={{ channel: 'call', direction: 'outbound' }} fields={[
      { name: 'channel', label: 'Channel', type: 'select', half: true, options: ['call', 'email', 'chat', 'whatsapp', 'sms', 'visit', 'app', 'meeting', 'social', 'other'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'direction', label: 'Direction', type: 'select', half: true, options: [{ value: 'outbound', label: 'Outbound' }, { value: 'inbound', label: 'Inbound' }] },
      { name: 'subject', label: 'Subject', required: true }, { name: 'summary', label: 'Summary', type: 'textarea' }, { name: 'outcome', label: 'Outcome', half: true },
      { name: 'sentiment', label: 'Sentiment', type: 'select', half: true, options: ['positive', 'neutral', 'negative'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'follow_up_at', label: 'Follow up', type: 'datetime-local' }]} onSubmit={(v) => crm.post(`customers/${code}/interactions`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'feedback' && <FormDialog title="Record feedback" onClose={() => setDlg('')} initial={{ source: 'nps' }} fields={[
      { name: 'source', label: 'Source', type: 'select', half: true, options: ['nps', 'csat', 'survey', 'call', 'social', 'email', 'visit', 'other'].map((v) => ({ value: v, label: v.toUpperCase().length <= 4 ? v.toUpperCase() : humanize(v) })) },
      { name: 'score', label: 'Score (NPS 0–10, CSAT 1–5)', type: 'number', half: true }, { name: 'comment', label: 'Comment', type: 'textarea' }, { name: 'order_number', label: 'Order number', half: true },
      { name: 'route_to_support', label: 'Open a Customer Support ticket for this', type: 'checkbox' }]} onSubmit={(v) => crm.post(`customers/${code}/feedback`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'retention' && <FormDialog title="Open retention case" onClose={() => setDlg('')} initial={{ kind: d.lifecycle === 'churned' ? 'winback' : 'save' }} fields={[
      { name: 'kind', label: 'Kind', type: 'select', options: [{ value: 'save', label: 'Save (at risk)' }, { value: 'winback', label: 'Win-back' }, { value: 'renewal', label: 'Renewal' }] },
      { name: 'reason', label: 'Reason', required: true }]} onSubmit={(v) => crm.post(`customers/${code}/retention`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'consent' && <FormDialog title="Record consent change" onClose={() => setDlg('')} initial={{ purpose: 'marketing_email', granted: true }} fields={[
      { name: 'purpose', label: 'Purpose', type: 'select', options: Object.keys(d.consent.purposes).map((k) => ({ value: k, label: humanize(k) })) },
      { name: 'granted', label: 'Consent given (untick for withdrawal)', type: 'checkbox' }, { name: 'evidence', label: 'Evidence (how it was given / withdrawn)', required: true }]}
      onSubmit={(v) => crm.post(`customers/${code}/consent`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'privacy' && <FormDialog title="Log privacy request" onClose={() => setDlg('')} initial={{ kind: 'access' }} fields={[
      { name: 'kind', label: 'Request', type: 'select', options: ['access', 'export', 'correction', 'deletion', 'restriction', 'objection'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'details', label: 'Details', type: 'textarea' }]} onSubmit={(v) => crm.post(`customers/${code}/privacy`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

export function Accounts() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', page: 1 });
  const q = useC('accounts', { q: f.q || undefined, page: f.page });
  return <>{CT('Business accounts', 'Relationship view of business customers: contacts and roles, interactions, account plans, feedback. Commercial terms live in Sales.')}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ q: e.target.value, page: 1 })} placeholder="Account name or ACC- number" aria-label="Search accounts" /></div></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(a: any) => o.show(a.id)} empty="No business accounts" columns={[
        { key: 'n', label: 'Account', render: (a: any) => <><strong>{a.name}</strong><div className="xs muted mono">{a.number}{a.city ? ` · ${a.city}` : ''}</div></> },
        { key: 'c', label: 'Contacts', num: true, render: (a: any) => a.contacts }, { key: 'p', label: 'Plans', num: true, render: (a: any) => a.plans }, { key: 'o', label: 'Owner', render: (a: any) => a.owner }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <Account360 id={o.open} onClose={o.close} />}</>;
}

function Account360({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useC(`accounts/${id}`);
  const [dlg, setDlg] = useState('');
  const d = q.data;
  return <Dialog title={d ? `${d.name} · ${d.number}` : 'Account'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><span className="small muted">{humanize(d.segment)} · {d.owner} · {d.city}</span>{d.relationships.map((r: any) => <span key={r.kind} className="chip">{r.kind}</span>)}</div>
    {d.orders && <Kpis items={[{ label: 'Sales orders', value: d.orders.count }, { label: 'Order value', value: money(d.orders.value) }, { label: 'Open opportunities', value: d.opportunities?.filter((x: any) => x.status === 'open').length ?? '—' }]} />}
    <div className="row row--wrap"><Button size="sm" onClick={() => setDlg('interaction')}>Log interaction</Button><Button size="sm" variant="outline" onClick={() => setDlg('plan')}>New account plan</Button>
      <Button size="sm" variant="outline" onClick={() => setDlg('task')}>New task</Button><Button size="sm" variant="outline" onClick={() => setDlg('note')}>Add note</Button>
      <Button size="sm" variant="outline" onClick={() => setDlg('owner')}>Assign owner</Button></div>
    <Card title="Relationship owners" flush><DataTable rows={[...d.owners, ...d.ownerHistory]} empty="No owners assigned" columns={[{ key: 'r', label: 'Role', render: (o: any) => o.roleLabel },
      { key: 'u', label: 'Person', render: (o: any) => o.user }, { key: 's', label: 'Period', render: (o: any) => <span className="xs">{fmtDate(o.since)} – {o.until ? fmtDate(o.until) : 'now'}</span> }]} /></Card>
    {d.tasks.length > 0 && <Card title="Open tasks" flush><DataTable rows={d.tasks} columns={[{ key: 't', label: 'Task', render: (t: any) => t.title }, { key: 'd', label: 'Due', render: (t: any) => fmtDateTime(t.dueAt) }]} /></Card>}
    {d.notes.length > 0 && <Card title="Notes" flush><DataTable rows={d.notes} columns={[{ key: 'b', label: 'Note', render: (n: any) => <span className="small">{n.body}</span> },
      { key: 'a', label: 'By', render: (n: any) => <span className="xs">{n.author}{n.confidentiality === 'confidential' ? ' · confidential' : ''}</span> }]} /></Card>}
    {dlg === 'task' && <TaskForm path={`accounts/${id}/tasks`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'note' && <NoteForm path={`accounts/${id}/notes`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'owner' && <OwnerForm path={`accounts/${id}/owners`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    <Card title="Contacts & buying roles" flush><DataTable rows={d.contacts} empty="No contacts on the organization record" columns={[{ key: 'n', label: 'Name', render: (c: any) => <>{c.name}<div className="xs muted">{c.designation}</div></> },
      { key: 'r', label: 'Roles', render: (c: any) => <span className="xs">{c.roles.join(', ') || '—'}</span> }, { key: 'c', label: 'Contact', render: (c: any) => <span className="xs">{c.email} {c.phone}</span> }]} /></Card>
    <Card title="Account plans" flush><DataTable rows={d.plans} empty="No account plan" columns={[{ key: 't', label: 'Plan', render: (p: any) => <><strong>{p.title}</strong><div className="xs muted">{p.objectives.length} objectives</div></> },
      { key: 'h', label: 'Health', render: (p: any) => <Status value={tone(p.health)} label={humanize(p.health)} /> }, { key: 'r', label: 'Renewal', render: (p: any) => fmtDate(p.renewalOn) },
      { key: 'n', label: 'Next review', render: (p: any) => fmtDate(p.nextReviewOn) }]} /></Card>
    <Card title="Interactions" flush><DataTable rows={d.interactions.map((i: any, n: number) => ({ ...i, id: String(n) }))} empty="No interactions" columns={[
      { key: 'c', label: 'Interaction', render: (i: any) => `${humanize(i.channel)} · ${i.subject}` }, { key: 'o', label: 'Outcome', render: (i: any) => <span className="xs">{i.outcome}</span> },
      { key: 'b', label: 'By', render: (i: any) => <span className="xs">{i.by} · {fmtDateTime(i.at)}</span> }]} /></Card>
    {dlg === 'interaction' && <FormDialog title="Log interaction" onClose={() => setDlg('')} initial={{ channel: 'meeting' }} fields={[
      { name: 'channel', label: 'Channel', type: 'select', options: ['meeting', 'call', 'email', 'visit', 'chat', 'other'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'subject', label: 'Subject', required: true }, { name: 'summary', label: 'Summary', type: 'textarea' }, { name: 'outcome', label: 'Outcome' }]}
      onSubmit={(v) => crm.post(`accounts/${id}/interactions`, v)} onDone={() => void q.refetch()} />}
    {dlg === 'plan' && <FormDialog title="New account plan" onClose={() => setDlg('')} initial={{ health: 'green' }} fields={[
      { name: 'title', label: 'Title', required: true }, { name: 'risks', label: 'Risks', type: 'textarea' },
      { name: 'health', label: 'Health', type: 'select', half: true, options: [{ value: 'green', label: 'On track' }, { value: 'amber', label: 'Needs attention' }, { value: 'red', label: 'At risk' }] },
      { name: 'renewal_on', label: 'Renewal', type: 'date', half: true }, { name: 'next_review_on', label: 'Next review', type: 'date', half: true }]}
      onSubmit={(v) => crm.post(`accounts/${id}/plans`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

export function Segments() {
  const q = useC('segments');
  const [open, setOpen] = useState<any>(null);
  const [dlg, setDlg] = useState(false);
  const [rules, setRules] = useState<any[]>([{ field: 'lifetime_value', op: 'gte', value: '' }]);
  const refresh = useAction((id: string) => crm.post(`segments/${id}/refresh`), [CK], 'Segment refreshed');
  const fields = q.data?.fields ?? [];
  return <>{CT('Segments', 'Dynamic segments use a fixed list of fields evaluated in the database; static segments are hand-picked. Using a segment for marketing needs consent.',
    <Button onClick={() => setDlg(true)}>New segment</Button>)}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} onRow={(s: any) => setOpen(s)} empty="No segments" columns={[
      { key: 'n', label: 'Segment', render: (s: any) => <><strong>{s.name}</strong><div className="xs muted">{s.code} · {s.kind}{s.purpose ? ` · ${s.purpose}` : ''}</div></> },
      { key: 'r', label: 'Rules', render: (s: any) => <span className="xs">{s.rules.map((r: any) => `${humanize(r.field)} ${r.op} ${r.value}`).join(s.match === 'all' ? ' AND ' : ' OR ') || 'Members'}</span> },
      { key: 's', label: 'Size', num: true, render: (s: any) => s.size }, { key: 'c', label: 'Computed', render: (s: any) => <span className="xs">{fmtDateTime(s.computedAt)}</span> },
      { key: 'a', label: '', render: (s: any) => <Button size="sm" variant="ghost" onClick={(e: any) => { e.stopPropagation(); refresh.mutate(s.id); }}>Refresh</Button> }]} /></Card>}</Load>
    {open && <SegmentMembers seg={open} onClose={() => setOpen(null)} />}
    {dlg && <FormDialog title="New segment" wide onClose={() => setDlg(false)} initial={{ kind: 'dynamic', match: 'all' }}
      intro={<div className="stack"><strong className="small">Rules (dynamic)</strong>{rules.map((r, i) => { const fd = fields.find((x: any) => x.key === r.field); return <div key={i} className="row">
        <select className="field__input" aria-label="Field" value={r.field} onChange={(e) => setRules(rules.map((x, j) => (j === i ? { ...x, field: e.target.value, op: fields.find((y: any) => y.key === e.target.value)?.ops[0] } : x)))}>
          {fields.map((x: any) => <option key={x.key} value={x.key}>{x.label}</option>)}</select>
        <select className="field__input" aria-label="Operator" value={r.op} onChange={(e) => setRules(rules.map((x, j) => (j === i ? { ...x, op: e.target.value } : x)))}>
          {(fd?.ops ?? []).map((op: string) => <option key={op} value={op}>{op}</option>)}</select>
        <input className="field__input" aria-label="Value" value={r.value} onChange={(e) => setRules(rules.map((x, j) => (j === i ? { ...x, value: fd?.type === 'bool' ? e.target.value === 'true' : e.target.value } : x)))} placeholder={fd?.type === 'bool' ? 'true / false' : 'value'} />
        <Button size="sm" variant="ghost" onClick={() => setRules(rules.filter((_, j) => j !== i))}>✕</Button></div>; })}
        <Button size="sm" variant="ghost" onClick={() => setRules([...rules, { field: 'orders_count', op: 'gte', value: '' }])}>Add rule</Button></div>}
      fields={[{ name: 'name', label: 'Name', required: true }, { name: 'kind', label: 'Kind', type: 'select', half: true, options: [{ value: 'dynamic', label: 'Dynamic (rules)' }, { value: 'static', label: 'Static (hand-picked)' }] },
        { name: 'match', label: 'Match', type: 'select', half: true, options: [{ value: 'all', label: 'All rules' }, { value: 'any', label: 'Any rule' }] }, { name: 'purpose', label: 'Purpose' }]}
      onSubmit={(v: any) => crm.post('segments', { ...v, rules: v.kind === 'dynamic' ? rules : [] })} onDone={() => void q.refetch()} />}</>;
}

function SegmentMembers({ seg, onClose }: { seg: any; onClose: () => void }) {
  const [page, setPage] = useState(1);
  const q = useC(`segments/${seg.id}`, { page });
  const [code, setCode] = useState('');
  const add = useAction(() => crm.post(`segments/${seg.id}/members`, { customer: code }), [CK], 'Added');
  return <Dialog title={`${seg.name} · ${seg.size} customers`} wide onClose={onClose}><div className="stack">
    {seg.kind === 'static' && <div className="row"><input className="field__input" aria-label="Customer code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="CL-CU-…" />
      <Button size="sm" onClick={() => add.mutate(undefined)}>Add member</Button></div>}
    <Load q={q}>{() => <><DataTable rows={q.data.results} empty="No members" columns={[{ key: 'n', label: 'Customer', render: (c: any) => <><strong>{c.name}</strong><div className="xs muted mono">{c.code}</div></> },
      { key: 'l', label: 'Lifecycle', render: (c: any) => humanize(c.lifecycle ?? '—') }, { key: 'v', label: 'Lifetime value', num: true, render: (c: any) => money(c.lifetimeValue) }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></div></Dialog>;
}

export function Retention() {
  const [tab, setTab] = useState<'cases' | 'suggestions'>(new URLSearchParams(window.location.search).get('tab') === 'suggestions' ? 'suggestions' : 'cases');
  const [page, setPage] = useState(1);
  const q = useC('retention', { tab: tab === 'suggestions' ? 'suggestions' : undefined, page });
  const [dlg, setDlg] = useState<any>(null);
  return <>{CT('Retention & win-back', 'At-risk and churned customers come from the explainable health score. Offers must be approved Sales promotions.')}
    <Tabs value={tab} onChange={(v) => { setTab(v); setPage(1); }} items={[{ value: 'cases', label: 'Cases' }, { value: 'suggestions', label: 'Suggested (no case yet)' }]} />
    <Card flush><Load q={q}>{() => <>{tab === 'cases' && q.data.retainedRatePct !== undefined && <p className="small" style={{ padding: 8 }}>Retained / won back: {q.data.retainedRatePct ?? '—'}% of closed cases</p>}
      <DataTable rows={q.data.results} empty="Nothing here" columns={tab === 'cases' ? [
        { key: 'c', label: 'Customer', render: (r: any) => <><a href={`/crm/customers?open=${r.customer}`}>{r.customer ?? r.account}</a><div className="xs muted">{humanize(r.kind)}</div></> },
        { key: 'r', label: 'Reason', render: (r: any) => <span className="xs">{r.reason}</span> }, { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={humanize(r.status)} /> },
        { key: 'o', label: 'Outcome', render: (r: any) => <span className="xs">{r.outcome}</span> },
        { key: 'a', label: '', render: (r: any) => ['open', 'contacted'].includes(r.status) && <Button size="sm" variant="ghost" onClick={() => setDlg(r)}>Update</Button> }]
        : [{ key: 'c', label: 'Customer', render: (r: any) => <><a href={`/crm/customers?open=${r.code}`}>{r.name || r.code}</a><div className="xs muted mono">{r.code}</div></> },
          { key: 'l', label: 'Lifecycle', render: (r: any) => <Status value={tone(r.lifecycle)} label={humanize(r.lifecycle)} /> }, { key: 'v', label: 'Lifetime value', num: true, render: (r: any) => money(r.lifetimeValue) },
          { key: 'w', label: 'Why', render: (r: any) => <span className="xs">{r.factors.filter((f: any) => f.points < 0).map((f: any) => f.reason).join('; ')}</span> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {dlg && <FormDialog title="Update case" onClose={() => setDlg(null)} initial={{ to: 'contacted' }} fields={[
      { name: 'to', label: 'Status', type: 'select', options: ['contacted', 'retained', 'lost', 'closed'].map((v) => ({ value: v, label: humanize(v) })) }, { name: 'outcome', label: 'Outcome' }]}
      onSubmit={(v: any) => crm.post(`retention/${dlg.id}/${v.to}`, { outcome: v.outcome })} onDone={() => void q.refetch()} />}</>;
}

export function Feedback() {
  const [f, setF] = useState({ sentiment: new URLSearchParams(window.location.search).get('sentiment') ?? '', status: '', page: 1 });
  const q = useC('feedback', { sentiment: f.sentiment || undefined, status: f.status || undefined, page: f.page });
  const [dlg, setDlg] = useState<any>(null);
  return <>{CT('Feedback & voice of the customer', 'Surveys, calls and other feedback recorded in CRM, plus app ratings from order reviews. Complaints can be routed to Customer Support.')}
    <Load q={q}>{() => { const s = q.data.summary; return <div className="stack">
      <Kpis items={[{ label: 'NPS', value: s.nps ?? '—', hint: `${s.npsResponses} responses` }, { label: 'CSAT', value: s.csatAvg ?? '—' },
        { label: 'App ratings (90 d)', value: s.appReviews90d.avg ?? '—', hint: `${s.appReviews90d.count} reviews · ${s.appReviews90d.low} ≤ 2★` }]} />
      <div className="toolbar"><select className="field__input" aria-label="Sentiment" value={f.sentiment} onChange={(e) => setF({ ...f, sentiment: e.target.value, page: 1 })}><option value="">Any sentiment</option>
        {['positive', 'neutral', 'negative'].map((v) => <option key={v} value={v}>{humanize(v)}</option>)}</select>
        <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">Any status</option>
          {['new', 'reviewed', 'actioned', 'closed'].map((v) => <option key={v} value={v}>{humanize(v)}</option>)}</select></div>
      <Card flush><DataTable rows={q.data.results} onRow={(x: any) => setDlg(x)} empty="No feedback" columns={[
        { key: 's', label: 'Source', render: (x: any) => <>{humanize(x.source)}{x.score !== null ? ` · ${x.score}` : ''}<div className="xs muted mono">{x.customer ?? x.account}</div></> },
        { key: 'c', label: 'Comment', render: (x: any) => <span className="xs">{x.comment}</span> }, { key: 'x', label: 'Sentiment', render: (x: any) => <Status value={tone(x.sentiment)} label={x.sentiment || '—'} /> },
        { key: 't', label: 'Ticket', render: (x: any) => <span className="mono xs">{x.ticket}</span> }, { key: 'st', label: 'Status', render: (x: any) => humanize(x.status) }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></Card>
      <p className="xs muted">{s.note}</p></div>; }}</Load>
    {dlg && <FormDialog title="Review feedback" onClose={() => setDlg(null)} initial={{ status: 'reviewed', response: dlg.response }} fields={[
      { name: 'status', label: 'Status', type: 'select', options: ['reviewed', 'actioned', 'closed'].map((v) => ({ value: v, label: humanize(v) })) }, { name: 'response', label: 'Response / action', type: 'textarea' }]}
      onSubmit={(v) => crm.patch(`feedback/${dlg.id}`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Success() {
  const [page, setPage] = useState(1);
  const q = useC('plans', { page });
  return <>{CT('Customer success & account plans', 'Plans for business accounts: objectives, stakeholders, risks, renewal and the next review.')}
    <Card flush><Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(p: any) => { window.location.href = `/crm/accounts?open=${p.accountId}`; }} empty="No account plans" columns={[
      { key: 't', label: 'Plan', render: (p: any) => <><strong>{p.title}</strong><div className="xs muted">{p.account}</div></> }, { key: 'h', label: 'Health', render: (p: any) => <Status value={tone(p.health)} label={humanize(p.health)} /> },
      { key: 'r', label: 'Renewal', render: (p: any) => fmtDate(p.renewalOn) }, { key: 'n', label: 'Next review', render: (p: any) => fmtDate(p.nextReviewOn) }, { key: 'o', label: 'Owner', render: (p: any) => p.owner }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card></>;
}

export function Privacy() {
  const [st, setSt] = useState('');
  const [page, setPage] = useState(1);
  const q = useC('privacy', { status: st || undefined, page });
  const [dlg, setDlg] = useState<any>(null);
  return <>{CT('Consent & privacy', 'Consent is append-only history (the latest record per purpose applies). Privacy requests are tracked to their deadline; the owning modules carry them out.')}
    <Load q={q}>{() => <div className="stack">
      <Card title="Consent across customers (latest per purpose)" flush><DataTable rows={q.data.consentSummary.map((r: any) => ({ ...r, id: r.purpose }))} empty="No consent records yet" columns={[
        { key: 'p', label: 'Purpose', render: (r: any) => r.label }, { key: 'g', label: 'Granted', num: true, render: (r: any) => r.granted }, { key: 'w', label: 'Withdrawn', num: true, render: (r: any) => r.withdrawn }]} /></Card>
      <div className="toolbar"><select className="field__input" aria-label="Status" value={st} onChange={(e) => { setSt(e.target.value); setPage(1); }}><option value="">All requests</option>
        {['received', 'verifying', 'in_progress', 'completed', 'rejected'].map((v) => <option key={v} value={v}>{humanize(v)}</option>)}</select></div>
      <Card title="Privacy requests" flush><DataTable rows={q.data.results} onRow={(p: any) => setDlg(p)} empty="No privacy requests" columns={[
        { key: 'n', label: 'Request', render: (p: any) => <><span className="mono">{p.number}</span> {humanize(p.kind)}<div className="xs muted mono">{p.customer}</div></> },
        { key: 's', label: 'Status', render: (p: any) => <Status value={tone(p.status)} label={humanize(p.status)} /> },
        { key: 'd', label: 'Due', render: (p: any) => <span style={{ color: p.overdue ? 'var(--c-danger)' : undefined }}>{fmtDate(p.dueOn)}{p.overdue ? ' (overdue)' : ''}</span> },
        { key: 'h', label: 'Handled by', render: (p: any) => p.handledBy ?? '—' }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></Card></div>}</Load>
    {dlg && !['completed', 'rejected'].includes(dlg.status) && <FormDialog title={`Update ${dlg.number}`} onClose={() => setDlg(null)} initial={{ to: 'in_progress' }}
      intro={<p className="small">{dlg.details}</p>} fields={[{ name: 'to', label: 'Move to', type: 'select', options: ['verifying', 'in_progress', 'completed', 'rejected'].map((v) => ({ value: v, label: humanize(v) })) },
        { name: 'resolution', label: 'What was done / why rejected', type: 'textarea' }]}
      onSubmit={(v: any) => crm.post(`privacy/${dlg.id}/${v.to}`, { resolution: v.resolution })} onDone={() => void q.refetch()} />}</>;
}

export function Quality() {
  const [st, setSt] = useState('open');
  const q = useC('quality', { status: st });
  const detect = useAction(() => crm.post('quality'), [CK], 'Duplicate check run');
  const act = useAction((v: any) => crm.post(`quality/${v.id}/${v.a}`, { note: v.note ?? '' }), [CK], 'Done');
  return <>{CT('Duplicates & data quality', 'Possible duplicates are reviewed by a person. An approved merge links the profiles in CRM — identities, orders and payments are never rewritten.',
    <Button variant="outline" loading={detect.isPending} onClick={() => detect.mutate(undefined)}>Find duplicates</Button>)}
    <Load q={q}>{() => <div className="stack">
      <Card title={`Data quality · ${q.data.customers} customers`} flush><DataTable rows={q.data.rows.map((r: any) => ({ ...r, id: r.key }))} columns={[
        { key: 'l', label: 'Check', render: (r: any) => r.label }, { key: 'n', label: 'Count', num: true, render: (r: any) => r.count }]} /></Card>
      <div className="toolbar"><select className="field__input" aria-label="Status" value={st} onChange={(e) => setSt(e.target.value)}>
        {['open', 'pending_approval', 'merged', 'not_duplicate', 'declined'].map((v) => <option key={v} value={v}>{humanize(v)}</option>)}</select></div>
      <Card title="Possible duplicates" flush><DataTable rows={q.data.duplicates} empty="No possible duplicates" columns={[
        { key: 'p', label: 'Keep', render: (x: any) => <><strong>{x.primary.name}</strong><div className="xs muted mono">{x.primary.code} · {x.primary.phone}</div></> },
        { key: 's', label: 'Link into it', render: (x: any) => <><strong>{x.secondary.name}</strong><div className="xs muted mono">{x.secondary.code} · {x.secondary.phone}</div></> },
        { key: 'w', label: 'Why', render: (x: any) => <span className="xs">{x.reasons.join(', ')} · {x.confidence}%</span> },
        { key: 'a', label: '', render: (x: any) => x.status === 'open' && <span className="row" style={{ gap: 4 }}><Button size="sm" variant="outline" onClick={() => act.mutate({ id: x.id, a: 'merge' })}>Request merge</Button>
          <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: x.id, a: 'not-duplicate' })}>Not a duplicate</Button></span> }]} /></Card></div>}</Load></>;
}

export function Analytics() {
  const q = useC('analytics');
  return <>{CT('CRM analytics', 'Lifecycle, health, churn, retention outcomes, segments and interactions — computed from live records.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Churn (of customers with orders)', value: d.churnPct === null ? '—' : `${d.churnPct}%` }, { label: 'Average health', value: d.avgHealth ? Math.round(d.avgHealth) : '—' },
        { label: 'Total lifetime value', value: money(d.ltv.total) }, { label: 'Average LTV (buyers)', value: money(d.ltv.avg) }]} />
      <div className="grid grid--2">
        <Card title="Lifecycle" flush><DataTable rows={d.lifecycle.map((r: any) => ({ ...r, id: r.lifecycle }))} empty="Not computed" columns={[{ key: 'l', label: 'Stage', render: (r: any) => humanize(r.lifecycle) }, { key: 'n', label: 'Customers', num: true, render: (r: any) => r.n }]} /></Card>
        <Card title="Health" flush><DataTable rows={d.bands.map((r: any) => ({ ...r, id: r.band }))} empty="Not computed" columns={[{ key: 'b', label: 'Band', render: (r: any) => humanize(r.band) }, { key: 'n', label: 'Customers', num: true, render: (r: any) => r.n }]} /></Card>
        <Card title="Retention outcomes" flush><DataTable rows={d.retention.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No cases" columns={[{ key: 'k', label: 'Kind', render: (r: any) => humanize(r.kind) },
          { key: 's', label: 'Status', render: (r: any) => humanize(r.status) }, { key: 'n', label: 'Cases', num: true, render: (r: any) => r.n }]} /></Card>
        <Card title="Interactions (30 days)" flush><DataTable rows={d.interactions30d.map((r: any) => ({ ...r, id: r.channel }))} empty="None" columns={[{ key: 'c', label: 'Channel', render: (r: any) => humanize(r.channel) }, { key: 'n', label: 'Count', num: true, render: (r: any) => r.n }]} /></Card></div>
      <Card title="Where customers struggle (30 days)" flush><DataTable rows={d.friction.map((r: any) => ({ ...r, id: r.key }))} columns={[{ key: 'l', label: 'Signal', render: (r: any) => r.label },
        { key: 'n', label: 'Count', num: true, render: (r: any) => r.count }]} /></Card>
      <Card title={`Health score definition (${d.scoreDefinition.version})`}><p className="small">Inputs: {d.scoreDefinition.inputs.join(', ')}.</p>
        <p className="xs muted">Bands: {Object.entries(d.scoreDefinition.bands).map(([k, v]) => `${humanize(k)} ${v}`).join(' · ')}. {d.scoreDefinition.note}</p></Card>
      <p className="xs muted">{d.note}</p></div>; }}</Load></>;
}

function TaskForm({ path, onClose, onDone }: { path: string; onClose: () => void; onDone: () => void }) {
  return <FormDialog title="New task" onClose={onClose} initial={{ kind: 'follow_up', priority: 'medium' }} fields={[
    { name: 'kind', label: 'Kind', type: 'select', half: true, options: [['follow_up', 'Follow-up'], ['review', 'Customer review'], ['renewal', 'Renewal reminder'], ['risk_review', 'Risk review'],
      ['account_review', 'Account review'], ['feedback', 'Feedback follow-up'], ['recovery', 'Service recovery'], ['onboarding', 'Onboarding']].map(([v, l]) => ({ value: v!, label: l! })) },
    { name: 'priority', label: 'Priority', type: 'select', half: true, options: ['low', 'medium', 'high'].map((v) => ({ value: v, label: humanize(v) })) },
    { name: 'title', label: 'Title', required: true }, { name: 'due_at', label: 'Due', type: 'datetime-local', required: true }]} onSubmit={(v) => crm.post(path, v)} onDone={onDone} />;
}

function NoteForm({ path, onClose, onDone }: { path: string; onClose: () => void; onDone: () => void }) {
  return <FormDialog title="Add note" onClose={onClose} initial={{ confidentiality: 'normal' }} fields={[{ name: 'body', label: 'Note', type: 'textarea', required: true },
    { name: 'confidentiality', label: 'Visibility', type: 'select', options: [{ value: 'normal', label: 'Normal' }, { value: 'confidential', label: 'Confidential (restricted)' }] }]}
    onSubmit={(v) => crm.post(path, v)} onDone={onDone} />;
}

function OwnerForm({ path, onClose, onDone }: { path: string; onClose: () => void; onDone: () => void }) {
  const people = useQuery<any>({ queryKey: ['os', 'people-picker'], queryFn: () => crm.get('owners-picker') });
  return <FormDialog title="Assign owner" onClose={onClose} initial={{ role: 'primary' }}
    intro={<p className="small muted">The previous owner in this role is ended (kept in history), not overwritten.</p>} fields={[
      { name: 'role', label: 'Role', type: 'select', half: true, options: [['primary', 'Primary owner'], ['backup', 'Backup owner'], ['sales', 'Sales owner'], ['success', 'Customer success owner'], ['support', 'Support owner']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'user_id', label: 'Person', type: 'select', required: true, half: true, options: (people.data?.results ?? []).map((u: any) => ({ value: u.id, label: u.name })) },
      { name: 'reason', label: 'Reason' }]} onSubmit={(v) => crm.post(path, v)} onDone={onDone} />;
}

export function Tasks() {
  const [f, setF] = useState({ status: 'open', mine: '', page: 1 });
  const q = useC('tasks', { status: f.status, mine: f.mine || undefined, page: f.page });
  const act = useAction((v: any) => crm.post(`tasks/${v.id}/${v.a}`, { outcome: v.outcome ?? '' }), [CK], 'Done');
  return <>{CT('Follow-ups & calendar', 'Follow-ups, reviews, renewals and recovery tasks, in due-date order.')}
    <div className="toolbar"><Tabs value={f.status} onChange={(v) => setF({ ...f, status: v, page: 1 })} items={[{ value: 'open', label: 'Open' }, { value: 'done', label: 'Done' }, { value: 'cancelled', label: 'Cancelled' }]} />
      <label className="row small"><input type="checkbox" checked={!!f.mine} onChange={(e) => setF({ ...f, mine: e.target.checked ? '1' : '', page: 1 })} /> Mine only</label></div>
    <Card flush><Load q={q}>{() => <><DataTable rows={q.data.results} empty="No tasks" columns={[
      { key: 't', label: 'Task', render: (t: any) => <><strong>{t.title}</strong><div className="xs muted">{t.kindLabel} · {t.customer ?? t.account ?? ''}</div></> },
      { key: 'd', label: 'Due', render: (t: any) => <span style={{ color: t.overdue ? 'var(--c-danger)' : undefined }}>{fmtDateTime(t.dueAt)}{t.overdue ? ' (overdue)' : ''}</span> },
      { key: 'p', label: 'Priority', render: (t: any) => humanize(t.priority) }, { key: 'o', label: 'Owner', render: (t: any) => t.owner },
      { key: 'a', label: '', render: (t: any) => t.status === 'open' && <span className="row" style={{ gap: 4 }}><Button size="sm" variant="outline" onClick={() => act.mutate({ id: t.id, a: 'done' })}>Done</Button>
        <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: t.id, a: 'cancel' })}>Cancel</Button></span> }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card></>;
}

export function Settings() {
  const q = useC('settings');
  const [dlg, setDlg] = useState(false);
  return <>{CT('CRM settings', 'Lifecycle thresholds, export cap and privacy deadline. Changes are recorded.', <Button onClick={() => setDlg(true)}>Edit</Button>)}
    <Load q={q}>{() => <Card><dl className="kv"><dt>New customer</dt><dd>first order within {q.data.newDays} days</dd><dt>At risk</dt><dd>no order for {q.data.atRiskDays} days</dd>
      <dt>Churned</dt><dd>no order for {q.data.churnedDays} days</dd><dt>Loyal</dt><dd>{q.data.loyalOrders}+ orders in 180 days</dd><dt>Export cap</dt><dd>{q.data.exportMaxRows} rows</dd>
      <dt>Privacy deadline</dt><dd>{q.data.privacyDueDays} days</dd></dl></Card>}</Load>
    {dlg && q.data && <FormDialog title="CRM settings" onClose={() => setDlg(false)} initial={{ new_days: q.data.newDays, at_risk_days: q.data.atRiskDays, churned_days: q.data.churnedDays, loyal_orders: q.data.loyalOrders,
      export_max_rows: q.data.exportMaxRows, privacy_due_days: q.data.privacyDueDays }} fields={[
      { name: 'new_days', label: 'New (days)', type: 'number', half: true }, { name: 'at_risk_days', label: 'At risk (days)', type: 'number', half: true },
      { name: 'churned_days', label: 'Churned (days)', type: 'number', half: true }, { name: 'loyal_orders', label: 'Loyal (orders / 180 d)', type: 'number', half: true },
      { name: 'export_max_rows', label: 'Export cap (rows)', type: 'number', half: true }, { name: 'privacy_due_days', label: 'Privacy deadline (days)', type: 'number', half: true }]}
      onSubmit={(v) => crm.patch('settings', v)} onDone={() => void q.refetch()} />}</>;
}
