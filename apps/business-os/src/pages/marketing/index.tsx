/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 11 — Marketing: home, calendar, programmes, campaigns (brief → approval → launch → results), audiences,
 *  content & brand, journeys, sponsored placements, referrals / affiliates / events / lead forms, analytics, settings. */
import { Fragment, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { mktApi as api } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status, Tabs } from '../../components/ui';

const K = ['os', 'marketing'];
const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Marketing" root="/marketing" title={title} desc={desc} actions={actions} />;
function useM<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled });
}
function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
const tone = (s: string) => (['active', 'approved', 'published', 'sent', 'deployed', 'completed', 'confirmed'].includes(s) ? 'approved'
  : ['rejected', 'cancelled', 'failed', 'paused', 'suppressed', 'open'].includes(s) ? 'rejected' : 'pending');

export function MktLayout() { return <ModuleShell api={api} label="Marketing" root="/marketing" icon="tag" />; }

export function MktHome() {
  const q = useM('home');
  return <>{T('Marketing', 'Who to reach, with what, through which channel and when — and what it produced. Consent is never overridden; attributed value is analytical, not Finance revenue.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Active campaigns', value: d.active }, { label: 'Scheduled / approved', value: d.scheduled }, { label: 'Awaiting approval', value: d.pendingApproval },
        { label: 'Spend reported', value: money(d.spend), hint: `of ${money(d.budget)} budget` }, { label: 'Messages sent (30 d)', value: d.sent30d, hint: `${d.suppressed30d} suppressed` },
        { label: 'Leads (30 d)', value: d.leads30d }, { label: 'Conversions (30 d)', value: d.conversions30d, hint: money(d.attributedValue30d) }]} />
      <p className="xs muted">{d.label}</p>
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone}><a href={a.link}>{a.label}</a></Alert>)}</Card>}</div>; }}</Load></>;
}

export function Calendar() {
  const q = useM('campaigns', { calendar: 1 });
  return <>{T('Marketing calendar', 'Campaigns and scheduled content in date order.')}
    <Load q={q}>{() => <div className="stack">
      <Card title="Campaigns" flush><DataTable rows={q.data.campaigns} empty="Nothing scheduled" columns={[{ key: 'd', label: 'When', render: (c: any) => <span className="xs">{fmtDate(c.startsAt)} – {fmtDate(c.endsAt)}</span> },
        { key: 'n', label: 'Campaign', render: (c: any) => <a href={`/marketing/campaigns?open=${c.id}`}>{c.name}</a> }, { key: 'c', label: 'Channels', render: (c: any) => <span className="xs">{c.channels.map(humanize).join(', ')}</span> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={humanize(c.status)} /> }]} /></Card>
      <Card title="Content" flush><DataTable rows={q.data.content} empty="No scheduled content" columns={[{ key: 'd', label: 'Publish', render: (x: any) => fmtDateTime(x.publishOn) },
        { key: 't', label: 'Content', render: (x: any) => x.title }, { key: 'c', label: 'Channel', render: (x: any) => humanize(x.channel || '—') },
        { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> }]} /></Card></div>}</Load></>;
}

export function Programs() {
  const q = useM('programs');
  const [dlg, setDlg] = useState(false);
  const act = useAction((id: string) => api.post(`programs/${id}/submit`), [K], 'Sent for approval');
  return <>{T('Plans & programmes', 'Annual, quarterly and monthly plans and programmes that group campaigns, with budget and KPIs.', <Button onClick={() => setDlg(true)}>New</Button>)}
    <Card flush><Load q={q}>{() => <DataTable rows={q.data.results} empty="No plans" columns={[{ key: 'n', label: 'Plan', render: (p: any) => <><strong>{p.name}</strong><div className="xs muted">{humanize(p.kind)} · {p.number}</div></> },
      { key: 'd', label: 'Period', render: (p: any) => <span className="xs">{fmtDate(p.startsOn)} – {fmtDate(p.endsOn)}</span> }, { key: 'b', label: 'Budget / spent', num: true, render: (p: any) => `${money(p.budget)} / ${money(p.spent)}` },
      { key: 'c', label: 'Campaigns', num: true, render: (p: any) => p.campaigns }, { key: 's', label: 'Status', render: (p: any) => <Status value={tone(p.status)} label={humanize(p.status)} /> },
      { key: 'a', label: '', render: (p: any) => p.status === 'draft' && <Button size="sm" variant="ghost" onClick={() => act.mutate(p.id)}>Submit</Button> }]} />}</Load></Card>
    {dlg && <FormDialog title="Plan / programme" onClose={() => setDlg(false)} initial={{ kind: 'program' }} fields={[
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: ['annual', 'quarterly', 'monthly', 'program'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'name', label: 'Name', required: true, half: true }, { name: 'business_objective', label: 'Business objective' }, { name: 'objective', label: 'Marketing objective', type: 'textarea' },
      { name: 'starts_on', label: 'From', type: 'date', required: true, half: true }, { name: 'ends_on', label: 'To', type: 'date', required: true, half: true }, { name: 'budget', label: 'Budget (₹)', type: 'number' }]}
      onSubmit={(v) => api.post('programs', v)} onDone={() => void q.refetch()} />}</>;
}

export function Campaigns() {
  const [params, setParams] = useSearchParams();
  const open = params.get('open');
  const [f, setF] = useState({ q: '', status: params.get('status') ?? '', page: 1 });
  const q = useM('campaigns', { q: f.q || undefined, status: f.status || undefined, page: f.page });
  const lk = useM('lookups');
  return <>{T('Campaigns', 'Brief → audience → creative → budget → approval by someone else → launch → results. Offers come from approved Sales promotions; Marketing never prices.',
    <><DownloadButton api={api} path="campaigns" filename="campaigns.csv" /><Button onClick={() => setParams({ new: '1' })}><Icon name="plus" size={16} />New campaign</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="CMP- number or name" aria-label="Search campaigns" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">Any status</option>
        {['draft', 'planning', 'pending_approval', 'approved', 'scheduled', 'active', 'paused', 'completed', 'rejected'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(c: any) => setParams({ open: c.id })} empty="No campaigns" columns={[
        { key: 'n', label: 'Campaign', render: (c: any) => <><strong>{c.name}</strong><div className="xs muted mono">{c.number} · {c.kindLabel}</div></> },
        { key: 'c', label: 'Channels', render: (c: any) => <span className="xs">{c.channels.map(humanize).join(', ')}</span> }, { key: 'a', label: 'Audience', render: (c: any) => c.audience ?? '—' },
        { key: 'b', label: 'Budget / spent', num: true, render: (c: any) => `${money(c.budget)} / ${money(c.spent)}` }, { key: 'd', label: 'Runs', render: (c: any) => <span className="xs">{fmtDate(c.startsAt)} – {fmtDate(c.endsAt)}</span> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={c.emergencyStopped ? 'Stopped' : humanize(c.status)} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {open && <CampaignDrawer id={open} onClose={() => setParams({})} />}
    {params.get('new') === '1' && <FormDialog title="New campaign" wide onClose={() => setParams({})} initial={{ kind: 'retention', channels: ['in_app'] }} fields={[
      { name: 'name', label: 'Name', required: true }, { name: 'kind', label: 'Type', type: 'select', half: true, options: lk.data?.types ?? [] },
      { name: 'objective', label: 'Objective', required: true, half: true }, { name: 'channels', label: 'Channels', type: 'multiselect', options: lk.data?.channels ?? [] },
      { name: 'audience_id', label: 'Audience', type: 'select', half: true, options: (lk.data?.audiences ?? []).map((a: any) => ({ value: a.id, label: a.name })) },
      { name: 'program_id', label: 'Programme', type: 'select', half: true, options: (lk.data?.programs ?? []).map((a: any) => ({ value: a.id, label: a.name })) },
      { name: 'promotion_id', label: 'Offer (approved Sales promotion)', type: 'select', half: true, options: (lk.data?.promotions ?? []).map((a: any) => ({ value: a.id, label: a.name })) },
      { name: 'partner_id', label: 'Partner (partner / co-marketing)', type: 'select', half: true, options: (lk.data?.partners ?? []).map((a: any) => ({ value: a.id, label: a.name })) },
      { name: 'budget', label: 'Budget (₹)', type: 'number', half: true }, { name: 'partner_contribution', label: 'Partner contribution (₹)', type: 'number', half: true },
      { name: 'click_contribution', label: 'Click contribution (₹)', type: 'number', half: true }, { name: 'service', label: 'Service promoted', half: true },
      { name: 'starts_at', label: 'Starts', type: 'datetime-local', required: true, half: true }, { name: 'ends_at', label: 'Ends', type: 'datetime-local', required: true, half: true }]}
      onSubmit={(v) => api.post('campaigns', v)} onDone={(r: any) => setParams({ open: r.id })} />}</>;
}

function CampaignDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useM(`campaigns/${id}`);
  const lk = useM('lookups');
  const [dlg, setDlg] = useState('');
  const step = useAction((to: string) => api.post(`campaigns/${id}/step`, { to }), [K], 'Updated');
  const submit = useAction(() => api.post(`campaigns/${id}/submit`), [K], 'Sent for approval');
  const run = useAction(() => api.post(`campaigns/${id}/run`), [K], 'Sent');
  const d = q.data;
  return <Dialog title={d ? `${d.name} · ${d.number}` : 'Campaign'} wide onClose={onClose}><Load q={q}>{() => { const m = d.metrics; return <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={humanize(d.status)} />{d.emergencyStopped && <Status value="rejected" label={`Emergency-stopped: ${d.stopReason}`} />}
      <span className="small muted">{d.kindLabel} · {d.channels.map(humanize).join(', ')} · {d.audience ?? 'no audience'}{d.promotion ? ` · offer ${d.promotion}` : ''}</span></div>
    <Kpis items={[{ label: 'Sent', value: m.sent, hint: `${m.suppressed} suppressed · ${m.notSent} not sent` }, { label: 'Clicks', value: m.clicks, hint: m.ctrPct !== null ? `${m.ctrPct}% CTR` : undefined },
      { label: 'Leads', value: m.leads }, { label: 'Conversions', value: m.conversions, hint: `${money(m.attributedValue)} attributed` }, { label: 'Spent', value: money(m.spent), hint: m.budgetUsedPct !== null ? `${m.budgetUsedPct}% of budget` : undefined },
      { label: 'ROAS', value: m.roas ?? '—' }]} />
    <div className="row row--wrap">
      {['draft', 'planning', 'rejected'].includes(d.status) && <><Button size="sm" variant="outline" onClick={() => setDlg('brief')}>Edit brief & message</Button>
        <Button size="sm" loading={submit.isPending} onClick={() => submit.mutate(undefined)}>Submit for approval</Button></>}
      {d.next.filter((s: string) => !['pending_approval', 'planning', 'draft'].includes(s) || d.status === 'draft').map((s: string) => <Button key={s} size="sm" variant="outline" onClick={() => step.mutate(s)}>{humanize(s)}</Button>)}
      {d.status === 'active' && <Button size="sm" loading={run.isPending} onClick={() => run.mutate(undefined)}>Send now (owned channels)</Button>}
      {d.status === 'active' && <Button size="sm" variant="ghost" onClick={() => setDlg('experiment')}>A/B test</Button>}
      {!d.emergencyStopped && ['active', 'scheduled', 'paused'].includes(d.status) && <Button size="sm" variant="ghost" onClick={() => setDlg('stop')}>Emergency stop</Button>}</div>
    <Card title="Brief"><dl className="kv">{Object.entries(d.brief).map(([k, v]) => <Fragment key={k}><dt>{humanize(k)}</dt><dd>{String(v)}</dd></Fragment>)}
      <dt>Message</dt><dd>{d.message.title} — {d.message.body}</dd><dt>Creative</dt><dd>{d.content ?? '—'}</dd><dt>Budget split</dt><dd>Click {money(d.clickContribution)} · partner {money(d.partnerContribution)}</dd>
      <dt>Tracking</dt><dd className="mono xs">{Object.entries(d.utm).map(([k, v]) => `utm_${k}=${v}`).join('&')}</dd></dl></Card>
    {m.sponsored && <Card title="Sponsored placement"><p className="small">{Object.entries(m.sponsored).map(([k, v]: any) => `${humanize(k)}: ${v.count} (₹${v.cost ?? 0})`).join(' · ')}</p></Card>}
    {d.experiments.map((e: any) => <Card key={e.id} title={`A/B: ${e.name} (${humanize(e.status)})`} flush><DataTable rows={e.results.map((r: any) => ({ ...r, id: r.variant }))} columns={[
      { key: 'v', label: 'Variant', render: (r: any) => r.variant }, { key: 's', label: 'Sent', num: true, render: (r: any) => r.sent }, { key: 'c', label: 'Click %', num: true, render: (r: any) => r.clickRate ?? '—' },
      { key: 'x', label: 'Conversion %', num: true, render: (r: any) => r.conversionRate ?? '—' },
      { key: 'w', label: '', render: (r: any) => e.status === 'running' && <Button size="sm" variant="ghost" onClick={() => void api.post(`campaigns/${id}/winner`, { experiment_id: e.id, winner: r.variant }).then(() => q.refetch())}>Propose winner</Button> }]} />
      {e.significance && <p className="xs muted" style={{ padding: 8 }}>{e.significance.leader} leads {e.significance.runnerUp} with {e.significance.confidencePct}% confidence (n={e.significance.sample}). Deploying a winner needs approval.</p>}</Card>)}
    {dlg === 'brief' && <FormDialog title="Brief & message" wide onClose={() => setDlg('')} initial={{ ...d.brief, title: d.message.title, body: d.message.body, link_path: d.message.linkPath, content_id: '' }} fields={[
      { name: 'business_problem', label: 'Business problem' }, { name: 'insight', label: 'Customer insight' }, { name: 'key_message', label: 'Key message', required: true }, { name: 'cta', label: 'Call to action', half: true },
      { name: 'legal_requirements', label: 'Legal / compliance requirements', half: true }, { name: 'title', label: 'Message title', half: true }, { name: 'body', label: 'Message body', half: true },
      { name: 'link_path', label: 'In-app link (e.g. /food)', half: true }, { name: 'content_id', label: 'Approved creative', type: 'select', half: true, options: (lk.data?.content ?? []).map((c: any) => ({ value: c.id, label: c.name })) }]}
      onSubmit={(v: any) => api.patch(`campaigns/${id}`, { brief: { business_problem: v.business_problem, insight: v.insight, key_message: v.key_message, cta: v.cta, legal_requirements: v.legal_requirements },
        message: { title: v.title, body: v.body, link_path: v.link_path }, ...(v.content_id ? { content_id: v.content_id } : {}) })} onDone={() => void q.refetch()} />}
    {dlg === 'experiment' && <FormDialog title="A/B test" onClose={() => setDlg('')} initial={{ tests: 'copy', metric: 'conversion' }} fields={[{ name: 'name', label: 'Name', required: true },
      { name: 'tests', label: 'Tests', type: 'select', half: true, options: ['creative', 'copy', 'offer', 'subject', 'cta', 'landing', 'push'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'metric', label: 'Metric', type: 'select', half: true, options: [{ value: 'conversion', label: 'Conversion rate' }, { value: 'click', label: 'Click rate' }] },
      { name: 'a_title', label: 'Variant A title', half: true }, { name: 'b_title', label: 'Variant B title', half: true }]}
      onSubmit={(v: any) => api.post(`campaigns/${id}/experiment`, { name: v.name, tests: v.tests, metric: v.metric, variants: [{ key: 'A', title: v.a_title }, { key: 'B', title: v.b_title }] })}
      onDone={() => void q.refetch()} />}
    {dlg === 'stop' && <FormDialog title="Emergency stop" onClose={() => setDlg('')} submitLabel="Stop campaign" intro={<Alert tone="warning">Pauses the campaign and its journeys immediately. Restarting needs a new approval.</Alert>}
      fields={[{ name: 'reason', label: 'Reason', required: true }]} onSubmit={(v) => api.post(`campaigns/${id}/stop`, v)} onDone={() => void q.refetch()} />}
  </div>; }}</Load></Dialog>;
}

export function Audiences() {
  const q = useM('audiences');
  const lk = useM('lookups');
  const [dlg, setDlg] = useState(false);
  const [est, setEst] = useState<any>(null);
  return <>{T('Audiences', 'Built on CRM segments and the same rule fields, with AND / OR / NOT, suppressions and per-channel consent. Only counts are shown — never a customer list.', <Button onClick={() => setDlg(true)}>New audience</Button>)}
    {est && <Alert tone="info">Estimated {est.total} people · reachable: {Object.entries(est.reachableByChannel).map(([k, v]) => `${humanize(k)} ${v}`).join(', ')}. {est.note}</Alert>}
    <Card flush><Load q={q}>{() => <DataTable rows={q.data.results} empty="No audiences" columns={[{ key: 'n', label: 'Audience', render: (a: any) => <><strong>{a.name}</strong><div className="xs muted">{a.segment ? `Segment ${a.segment}` : 'Rules'}{a.sensitive ? ' · sensitive' : ''}</div></> },
      { key: 's', label: 'Suppressions', render: (a: any) => <span className="xs">{a.suppressions.map(humanize).join(', ')}</span> }, { key: 'e', label: 'Size', num: true, render: (a: any) => a.estimatedSize ?? '—' },
      { key: 'a', label: '', render: (a: any) => <Button size="sm" variant="ghost" onClick={() => void api.post(`audiences/${a.id}/estimate`).then(setEst)}>Estimate</Button> }]} />}</Load></Card>
    {dlg && <FormDialog title="New audience" wide onClose={() => setDlg(false)} initial={{ suppressions: ['internal', 'contacted_recently'] }} fields={[{ name: 'name', label: 'Name', required: true },
      { name: 'segment_id', label: 'CRM segment', type: 'select', half: true, options: (lk.data?.segments ?? []).map((s: any) => ({ value: s.id, label: s.name })) }, { name: 'city', label: 'City', half: true },
      { name: 'min_value', label: 'Lifetime spend at least (₹)', type: 'number', half: true }, { name: 'inactive_days', label: 'No order for at least (days)', type: 'number', half: true },
      { name: 'suppressions', label: 'Suppress', type: 'multiselect', options: ['purchased_recently', 'subscribed', 'contacted_recently', 'active_complaint', 'internal', 'risk_restricted'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'sensitive', label: 'Sensitive audience (always needs approval)', type: 'checkbox' }]}
      onSubmit={async (v: any) => { const rules: any[] = []; if (v.min_value) rules.push({ field: 'lifetime_value', op: 'gte', value: Number(v.min_value) });
        if (v.inactive_days) rules.push({ field: 'days_since_last_order', op: 'gte', value: Number(v.inactive_days) });
        const r = await api.post('audiences', { name: v.name, segment_id: v.segment_id, city: v.city, suppressions: v.suppressions, sensitive: v.sensitive, rules: rules.length ? { op: 'and', rules } : {} }); setEst(r); return r; }}
      onDone={() => void q.refetch()} />}</>;
}

export function Content() {
  const [st, setSt] = useState('');
  const q = useM('content', { status: st || undefined });
  const [dlg, setDlg] = useState(false);
  const act = useAction((v: any) => api.post(`content/${v.id}/step`, v), [K], 'Updated');
  return <>{T('Content & brand', 'Draft → internal review → brand review → legal (when needed) → approved → published. Reviewers are never the author; expired rights can’t be published.', <Button onClick={() => setDlg(true)}>New content</Button>)}
    <div className="toolbar"><Tabs value={st} onChange={setSt} items={[{ value: '', label: 'All' }, ...['draft', 'internal_review', 'brand_review', 'legal_review', 'approved', 'published'].map((v) => ({ value: v, label: humanize(v) }))]} /></div>
    <Card flush><Load q={q}>{() => <DataTable rows={q.data.results} empty="No content" columns={[{ key: 't', label: 'Content', render: (x: any) => <><strong>{x.title}</strong><div className="xs muted">{humanize(x.kind)}{x.isBrandAsset ? ' · brand asset' : ''}{x.needsLegal ? ' · legal review' : ''} · {x.owner}</div></> },
      { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> }, { key: 'e', label: 'Rights until', render: (x: any) => fmtDate(x.expiresOn) },
      { key: 'a', label: '', render: (x: any) => <span className="row" style={{ gap: 4 }}>{x.next.map((s: string) => <Button key={s} size="sm" variant="ghost" onClick={() => act.mutate({ id: x.id, to: s })}>{humanize(s)}</Button>)}</span> }]} />}</Load></Card>
    {dlg && <FormDialog title="New content" onClose={() => setDlg(false)} initial={{ kind: 'push' }} fields={[{ name: 'kind', label: 'Kind', type: 'select', half: true, options: ['copy', 'image', 'video', 'banner', 'email', 'push', 'sms', 'social', 'landing', 'template', 'logo'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'title', label: 'Title', required: true, half: true }, { name: 'body', label: 'Body / copy', type: 'textarea' }, { name: 'publish_on', label: 'Publish on', type: 'datetime-local', half: true },
      { name: 'expires_on', label: 'Usage rights until', type: 'date', half: true }, { name: 'usage_rights', label: 'Usage rights' }, { name: 'needs_legal', label: 'Needs legal / compliance review', type: 'checkbox' },
      { name: 'is_brand_asset', label: 'Brand asset', type: 'checkbox' }]} onSubmit={(v) => api.post('content', v)} onDone={() => void q.refetch()} />}</>;
}

export function Journeys() {
  const q = useM('journeys');
  const lk = useM('lookups');
  const [dlg, setDlg] = useState(false);
  const act = useAction((v: any) => api.post(`journeys/${v.id}/${v.a}`), [K], 'Updated');
  return <>{T('Journeys & automation', 'Trigger → waits / conditions / messages → goal. Linked to an approved campaign; every message passes consent, caps and quiet hours; runs never repeat for the same person.', <Button onClick={() => setDlg(true)}>New journey</Button>)}
    <Card flush><Load q={q}>{() => <DataTable rows={q.data.results} empty="No journeys" columns={[{ key: 'n', label: 'Journey', render: (j: any) => <><strong>{j.name}</strong><div className="xs muted">{humanize(j.trigger)} · {j.campaign ?? 'no campaign'}</div></> },
      { key: 's', label: 'Steps', render: (j: any) => <span className="xs">{j.steps.map((s: any) => s.type === 'wait' ? `wait ${s.hours}h` : s.type === 'send' ? `${s.channel}: ${s.title}` : s.type).join(' → ')}</span> },
      { key: 'r', label: 'Active / goal / total', num: true, render: (j: any) => `${j.active} / ${j.goalReached} / ${j.total}` }, { key: 'st', label: 'Status', render: (j: any) => <Status value={tone(j.status)} label={humanize(j.status)} /> },
      { key: 'a', label: '', render: (j: any) => j.status === 'active' ? <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: j.id, a: 'pause' })}>Pause</Button> : <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: j.id, a: 'activate' })}>Activate</Button> }]} />}</Load></Card>
    {dlg && <FormDialog title="New journey" wide onClose={() => setDlg(false)} initial={{ trigger: 'customer_inactive', days: 30, wait_hours: 24, channel: 'in_app' }} fields={[{ name: 'name', label: 'Name', required: true },
      { name: 'trigger', label: 'Trigger', type: 'select', half: true, options: lk.data?.triggers ?? [] }, { name: 'days', label: 'Inactive days / cart hours', type: 'number', half: true },
      { name: 'campaign_id', label: 'Approved campaign', type: 'select', required: true, options: (lk.data?.campaignsReady ?? []).map((c: any) => ({ value: c.id, label: c.name })) }, { name: 'wait_hours', label: 'Wait before message (h)', type: 'number', half: true },
      { name: 'channel', label: 'Channel', type: 'select', half: true, options: ['in_app', 'push', 'email', 'sms', 'whatsapp'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'title', label: 'Message title', required: true }, { name: 'body', label: 'Message body' }]}
      onSubmit={(v: any) => api.post('journeys', { name: v.name, trigger: v.trigger, campaign_id: v.campaign_id, trigger_config: { days: Number(v.days), hours: Number(v.days) },
        steps: [{ type: 'wait', hours: Number(v.wait_hours) }, { type: 'send', channel: v.channel, title: v.title, body: v.body, link_path: '/' }, { type: 'goal' }], goal: 'order placed' })}
      onDone={() => void q.refetch()} />}</>;
}

export function Advertising() {
  const [st, setSt] = useState('in_review');
  const q = useM('advertising', { status: st });
  const [rej, setRej] = useState<any>(null);
  const act = useAction((v: any) => api.post(`advertising/${v.id}/${v.a}`, v), [K], 'Reviewed');
  return <>{T('Sponsored placements', 'Review advertisers’ sponsored placements for policy and quality. Ranking and the auction run in Discover; sponsored results are always labelled; advertising never overrides safety rules.')}
    <div className="toolbar"><Tabs value={st} onChange={setSt} items={['in_review', 'active', 'paused', 'rejected', 'ended'].map((v) => ({ value: v, label: humanize(v) }))} /></div>
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} empty="Nothing here" columns={[{ key: 'n', label: 'Ad', render: (a: any) => <><strong>{a.name}</strong><div className="xs muted">{a.advertiser} · {a.placement}</div>{a.headline && <div className="xs">“{a.headline}”</div>}</> },
      { key: 'b', label: 'Bid / budget', num: true, render: (a: any) => <span className="xs">{money(a.maxBid)} {a.pricing} · {money(a.dailyBudget)}/day</span> }, { key: 'p', label: 'Impr. / clicks / conv.', num: true, render: (a: any) => `${a.impressions} / ${a.clicks} / ${a.conversions}` },
      { key: 's', label: 'Spent', num: true, render: (a: any) => money(a.spent) }, { key: 'a', label: '', render: (a: any) => a.status === 'in_review' && <span className="row" style={{ gap: 4 }}>
        <Button size="sm" onClick={() => act.mutate({ id: a.id, a: 'approve' })}>Approve</Button><Button size="sm" variant="ghost" onClick={() => setRej(a)}>Reject</Button></span> }]} /></Card>}</Load>
    <p className="xs muted">{q.data?.note}</p>
    {rej && <FormDialog title={`Reject ${rej.name}`} onClose={() => setRej(null)} fields={[{ name: 'reason', label: 'Reason (shown to the partner)', required: true }]}
      onSubmit={(v) => api.post(`advertising/${rej.id}/reject`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Referrals() {
  const q = useM('growth');
  const lk = useM('lookups');
  const [dlg, setDlg] = useState('');
  const act = useAction((v: any) => api.post('growth', v), [K], 'Done');
  return <>{T('Referrals, affiliates, events & lead forms', 'Referral rewards stay in the referrals / rewards ledgers and affiliate payouts in Finance. Form leads become Sales leads. Abuse flags open an investigation — never an accusation.',
    <><Button variant="outline" onClick={() => setDlg('collaborator')}>Affiliate / influencer</Button><Button variant="outline" onClick={() => setDlg('event')}>Event</Button>
      <Button variant="outline" onClick={() => act.mutate({ what: 'detect' })}>Check for abuse</Button></>)}
    <Load q={q}>{() => <div className="stack">
      <Kpis items={Object.entries(q.data.referrals).map(([k, v]) => ({ label: `Referrals ${humanize(k)}`, value: String(v) }))} />
      <Card title="Affiliates & influencers" flush><DataTable rows={q.data.collaborators} empty="None" columns={[{ key: 'n', label: 'Name', render: (x: any) => <><strong>{x.name}</strong><div className="xs muted">{humanize(x.kind)} · {x.platform} · code {x.code}</div></> },
        { key: 'c', label: 'Clicks / conversions', num: true, render: (x: any) => `${x.clicks} / ${x.conversions}` }, { key: 'r', label: 'Contract / commission', render: (x: any) => <span className="xs">{x.contractReference} {x.commissionRule}</span> }]} /></Card>
      <Card title="Lead forms" flush><DataTable rows={q.data.forms} empty="No forms — create one from a campaign" columns={[{ key: 't', label: 'Form', render: (f: any) => <>{f.title}<div className="xs muted mono">{f.slug}</div></> },
        { key: 'c', label: 'Campaign', render: (f: any) => f.campaign }, { key: 's', label: 'Submissions', num: true, render: (f: any) => f.submissions }]} /></Card>
      <Card title="Events" flush><DataTable rows={q.data.events} empty="No events" columns={[{ key: 'n', label: 'Event', render: (e: any) => <>{e.name}<div className="xs muted">{humanize(e.kind)} · {fmtDateTime(e.startsAt)}</div></> },
        { key: 'r', label: 'Registered / attended / leads', num: true, render: (e: any) => `${e.registrations} / ${e.attendance ?? '—'} / ${e.leads}` }]} /></Card>
      <Card title="Abuse flags" flush><DataTable rows={q.data.flags} empty="No flags" columns={[{ key: 'k', label: 'Pattern', render: (f: any) => <><strong>{f.kindLabel}</strong><div className="xs muted">{f.subject}</div></> },
        { key: 'e', label: 'Evidence', render: (f: any) => <span className="xs mono">{JSON.stringify(f.evidence)}</span> }, { key: 's', label: 'Status', render: (f: any) => <Status value={tone(f.status)} label={humanize(f.status)} /> },
        { key: 'a', label: '', render: (f: any) => f.status === 'open' && <Button size="sm" variant="ghost" onClick={() => act.mutate({ what: 'flag', flag_id: f.id, status: 'investigating' })}>Investigate</Button> }]} /></Card></div>}</Load>
    {dlg === 'collaborator' && <FormDialog title="Affiliate / influencer" onClose={() => setDlg('')} initial={{ kind: 'affiliate' }} fields={[{ name: 'kind', label: 'Kind', type: 'select', half: true, options: [{ value: 'affiliate', label: 'Affiliate' }, { value: 'influencer', label: 'Influencer' }] },
      { name: 'name', label: 'Name', required: true, half: true }, { name: 'platform', label: 'Platform', half: true }, { name: 'code', label: 'Tracking code', required: true, half: true },
      { name: 'contract_reference', label: 'Contract reference (Legal)', half: true }, { name: 'commission_rule', label: 'Commission rule (Finance pays)', half: true }]}
      onSubmit={(v) => api.post('growth', { ...v, what: 'collaborator' })} onDone={() => void q.refetch()} />}
    {dlg === 'event' && <FormDialog title="Marketing event" onClose={() => setDlg('')} initial={{ kind: 'launch' }} fields={[{ name: 'name', label: 'Name', required: true },
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: ['launch', 'community', 'business', 'partner', 'webinar', 'workshop', 'promotion'].map((v) => ({ value: v, label: humanize(v) })) },
      { name: 'starts_at', label: 'When', type: 'datetime-local', required: true, half: true }, { name: 'location_id', label: 'Location', type: 'select', options: (lk.data?.locations ?? []).map((l: any) => ({ value: l.id, label: l.name })) }]}
      onSubmit={(v) => api.post('growth', { ...v, what: 'event' })} onDone={() => void q.refetch()} />}</>;
}

export function Analytics() {
  const [model, setModel] = useState('last_touch');
  const q = useM('analytics', { model, days: 30 });
  return <>{T('Analytics & attribution', 'Channel performance, funnel, suppression reasons, attribution (an analytical model) and CAC. Attributed value is order transaction value — not Finance-recognised revenue.',
    <select className="field__input" aria-label="Attribution model" value={model} onChange={(e) => setModel(e.target.value)}>{['first_touch', 'last_touch', 'linear', 'position', 'time_decay'].map((m) => <option key={m} value={m}>{humanize(m)}</option>)}</select>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={Object.entries(d.funnel).map(([k, v]) => ({ label: humanize(k), value: String(v) }))} />
      <div className="grid grid--2">
        <Card title="Channels" flush><DataTable rows={d.channels.map((r: any) => ({ ...r, id: r.channel }))} empty="No sends" columns={[{ key: 'c', label: 'Channel', render: (r: any) => humanize(r.channel) },
          { key: 's', label: 'Sent', num: true, render: (r: any) => r.sent }, { key: 'x', label: 'Suppressed', num: true, render: (r: any) => r.suppressed }, { key: 'v', label: 'Conv. %', num: true, render: (r: any) => r.conversionRatePct ?? '—' }]} /></Card>
        <Card title="Why messages were held back" flush><DataTable rows={d.suppressionReasons.map((r: any) => ({ ...r, id: r.reason }))} empty="Nothing suppressed" columns={[{ key: 'r', label: 'Reason', render: (r: any) => r.reason },
          { key: 'n', label: 'Count', num: true, render: (r: any) => r.n }]} /></Card></div>
      <Card title={`Attribution · ${humanize(d.attribution.model)} · ${d.attribution.conversions} conversions`} flush><DataTable rows={d.attribution.results.map((r: any) => ({ ...r, id: r.number }))} empty="No attributed conversions"
        columns={[{ key: 'c', label: 'Campaign', render: (r: any) => r.campaign }, { key: 'v', label: 'Attributed value', num: true, render: (r: any) => money(r.attributedValue) }]} /></Card>
      <Card title="Customer acquisition cost"><p className="small">{d.cac.cac !== null ? money(d.cac.cac) : 'Not enough data'} — {money(d.cac.spendReported)} reported spend ÷ {d.cac.newCustomers} new customers.</p><p className="xs muted">{d.cac.note}</p></Card>
      <p className="xs muted">{d.label}</p></div>; }}</Load></>;
}

export function Settings() {
  const q = useM('settings');
  const [dlg, setDlg] = useState(false);
  return <>{T('Channels, caps & brand', 'Frequency cap, quiet hours, cooldown, channels with a configured provider and brand guidelines.', <Button onClick={() => setDlg(true)}>Edit</Button>)}
    <Load q={q}>{() => <Card><dl className="kv"><dt>Messages per customer per week</dt><dd>{q.data.weeklyFrequencyCap}</dd><dt>Quiet hours</dt><dd>{q.data.quietStart}:00 – {q.data.quietEnd}:00</dd>
      <dt>Don’t re-contact within</dt><dd>{q.data.contactedCooldownDays} days</dd><dt>Channels with a provider</dt><dd>{q.data.channelsEnabled.map(humanize).join(', ') || 'None'}</dd>
      <dt>Finance joins approval above</dt><dd>{money(q.data.budgetApprovalThreshold)}</dd><dt>Brand</dt><dd className="xs">{JSON.stringify(q.data.brandGuidelines)}</dd></dl></Card>}</Load>
    {dlg && q.data && <FormDialog title="Marketing settings" onClose={() => setDlg(false)} initial={{ weekly_frequency_cap: q.data.weeklyFrequencyCap, quiet_start: q.data.quietStart, quiet_end: q.data.quietEnd,
      contacted_cooldown_days: q.data.contactedCooldownDays, channels_enabled: q.data.channelsEnabled }} fields={[{ name: 'weekly_frequency_cap', label: 'Weekly cap', type: 'number', half: true },
      { name: 'contacted_cooldown_days', label: 'Cooldown (days)', type: 'number', half: true }, { name: 'quiet_start', label: 'Quiet from (hour)', type: 'number', half: true }, { name: 'quiet_end', label: 'Quiet until (hour)', type: 'number', half: true },
      { name: 'channels_enabled', label: 'Channels with a provider', type: 'multiselect', options: ['in_app', 'push', 'email', 'sms', 'whatsapp'].map((v) => ({ value: v, label: humanize(v) })) }]}
      onSubmit={(v) => api.patch('settings', v)} onDone={() => void q.refetch()} />}</>;
}
