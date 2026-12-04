/* eslint-disable @typescript-eslint/no-explicit-any */
/** Module 9 — Sales & Commerce: home, leads, opportunities & pipeline board, quotes, sales orders, business accounts. */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Button, Icon } from '@click/ui';
import { sales } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, ModuleShell, ModuleTitle, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Dialog, LoadingRows, Pager, QueryError, Status, Tabs } from '../../components/ui';

export const SK = ['os', 'sales'];
export const ST = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Sales & Commerce" root="/sales" title={title} desc={desc} actions={actions} />;
export function useS<T = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<T>({ queryKey: [...SK, path, query], queryFn: () => sales.get<T>(path, query), enabled });
}
export function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
export const tone = (s: string) => (['won', 'approved', 'accepted', 'converted', 'active', 'completed', 'delivered', 'closed', 'paid', 'qualified'].includes(s) ? 'approved'
  : ['lost', 'rejected', 'declined', 'cancelled', 'expired', 'disqualified', 'on_hold', 'past_due', 'failed', 'high'].includes(s) ? 'rejected' : 'pending');
export function useOpen() {
  const [params, setParams] = useSearchParams();
  return { params, open: params.get('open'), show: (id: string) => setParams({ open: id }), close: () => setParams({}), set: setParams };
}
const pct = (v: any) => (v === null || v === undefined ? '—' : `${v}%`);

export function SalesLayout() { return <ModuleShell api={sales} label="Sales & Commerce" root="/sales" icon="briefcase" />; }

export function SalesHome() {
  const q = useS('home');
  return <>{ST('Sales & Commerce', 'Pipeline, quotes, orders and marketplace economics. Transaction value is not Click revenue; partner earnings are not Click revenue; forecasts are labelled as forecasts.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={d.cards.map((c: any) => ({ label: c.label, value: c.money ? money(c.value) : c.value, hint: c.sub }))} />
      {d.attention.length > 0 && <Card title="Needs attention">{d.attention.map((a: any) => <Alert key={a.label} tone={a.tone}><a href={a.link}>{a.label}</a></Alert>)}</Card>}
      <div className="grid grid--2">
        {d.stages && <Card title="Open pipeline by stage" flush><DataTable rows={d.stages.map((s: any) => ({ ...s, id: s.key }))} empty="No open opportunities" columns={[
          { key: 's', label: 'Stage', render: (s: any) => s.stage }, { key: 'n', label: 'Deals', num: true, render: (s: any) => s.count },
          { key: 'v', label: 'Value', num: true, render: (s: any) => money(s.value) }]} /></Card>}
        {d.marketplace && <Card title="Marketplace · last 30 days" actions={<a className="small" href="/sales/marketplace">Details</a>}>
          <dl className="kv"><dt>Transaction value (customers paid)</dt><dd>{money(d.marketplace.gtv)}</dd><dt>Partner earnings</dt><dd>{money(d.marketplace.partnerEarnings)}</dd>
            <dt>Commission</dt><dd>{money(d.marketplace.commission)}</dd><dt>Platform fees</dt><dd>{money(d.marketplace.fees)}</dd>
            <dt><strong>Click revenue</strong></dt><dd><strong>{money(d.marketplace.clickRevenue)}</strong> · take rate {pct(d.marketplace.takeRatePct)}</dd></dl>
          <p className="xs muted">From Finance's transaction breakdowns ({d.marketplace.transactions} sales).</p></Card>}
      </div>
      {d.subscriptions && <Kpis items={[{ label: 'Active subscriptions', value: d.subscriptions.active }, { label: 'Past due', value: d.subscriptions.pastDue, tone: d.subscriptions.pastDue ? 'alert' : undefined },
        { label: 'Renewing in 7 days', value: d.subscriptions.renewing7d }, { label: 'Live promotions', value: d.promotionsLive ?? '—' }]} />}
    </div>; }}</Load></>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Leads() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', status: o.params.get('status') ?? '', page: 1 });
  const q = useS('leads', { q: f.q || undefined, status: f.status || undefined, page: f.page, sort: 'score' });
  const lk = useS('lookups');
  const [dups, setDups] = useState<any[] | null>(null);
  return <>{ST('Leads', 'Every lead has an owner, a source and an explainable score. Converting a business lead links it to the shared organization record — never a duplicate customer.',
    <><DownloadButton api={sales} path="leads" filename="leads.csv" /><Button onClick={() => o.set({ new: '1' })}><Icon name="plus" size={16} />New lead</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Name, company, LEAD- number, email" aria-label="Search leads" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">All statuses</option>
        {['new', 'contacted', 'qualified', 'nurturing', 'disqualified', 'converted'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(x: any) => o.show(x.id)} empty="No leads" columns={[
        { key: 'n', label: 'Lead', render: (x: any) => <><strong>{x.company || x.name}</strong><div className="xs muted mono">{x.number} · {x.name}</div></> },
        { key: 's', label: 'Source', render: (x: any) => humanize(x.source) }, { key: 'sc', label: 'Score', num: true, render: (x: any) => <span title={x.scoreReasons.join('\n')}>{x.score}</span> },
        { key: 'v', label: 'Expected', num: true, render: (x: any) => money(x.expectedValue) }, { key: 'o', label: 'Owner', render: (x: any) => x.owner ?? '—' },
        { key: 'st', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={x.statusLabel} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <LeadDrawer id={o.open} onClose={o.close} />}
    {o.params.get('new') === '1' && <FormDialog title="New lead" wide onClose={() => { o.close(); setDups(null); }} submitLabel="Create" initial={{ lead_type: 'b2b', source: 'direct', priority: 'medium' }}
      intro={dups && <Alert tone="warning">An open lead already has this contact: {dups.map((d) => d.number).join(', ')}. Tick the box to create anyway.</Alert>}
      fields={[{ name: 'name', label: 'Contact name', required: true, half: true }, { name: 'company', label: 'Company', half: true },
        { name: 'email', label: 'Email', type: 'email', half: true }, { name: 'phone', label: 'Phone', half: true },
        { name: 'lead_type', label: 'Type', type: 'select', half: true, options: [['b2b', 'Business'], ['b2c', 'Consumer'], ['partner', 'Partner'], ['enterprise', 'Enterprise']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'source', label: 'Source', type: 'select', half: true, options: lk.data?.sources ?? [] },
        { name: 'expected_value', label: 'Expected value (₹)', type: 'number', half: true }, { name: 'expected_close', label: 'Expected close', type: 'date', half: true },
        { name: 'interest', label: 'Product / service interest' }, { name: 'campaign', label: 'Campaign (if any)', half: true },
        { name: 'priority', label: 'Priority', type: 'select', half: true, options: ['low', 'medium', 'high'].map((v) => ({ value: v, label: humanize(v) })) },
        { name: 'consent_to_contact', label: 'They agreed to be contacted', type: 'checkbox' }, { name: 'confirm_not_duplicate', label: 'Not a duplicate — create anyway', type: 'checkbox' }]}
      onSubmit={async (v) => { try { return await sales.post('leads', v); } catch (e: any) { if (e.code === 'possible_duplicate') setDups(e.details?.duplicates ?? []); throw e; } }}
      onDone={(r: any) => o.show(r.id)} />}</>;
}

function ActivityForm({ path, onClose, onDone }: { path: string; onClose: () => void; onDone: () => void }) {
  const lk = useS('lookups');
  return <FormDialog title="Log activity" onClose={onClose} initial={{ kind: 'call', done: true }} fields={[
    { name: 'kind', label: 'Kind', type: 'select', required: true, half: true, options: lk.data?.activityKinds ?? [] }, { name: 'subject', label: 'Subject', required: true },
    { name: 'notes', label: 'Notes', type: 'textarea' }, { name: 'outcome', label: 'Outcome', half: true }, { name: 'next_action', label: 'Next action', half: true },
    { name: 'due_at', label: 'Due', type: 'datetime-local', half: true }, { name: 'done', label: 'Already done', type: 'checkbox' }]}
    onSubmit={(v) => sales.post(path, v)} onDone={onDone} />;
}

const Activities = ({ rows }: { rows: any[] }) => <Card title="Activities" flush><DataTable rows={rows} empty="No activity yet" columns={[
  { key: 'k', label: 'Activity', render: (a: any) => <><strong>{humanize(a.kind)}</strong> · {a.subject}<div className="xs muted">{a.notes}</div></> },
  { key: 'o', label: 'Outcome / next', render: (a: any) => <span className="xs">{a.outcome}{a.nextAction ? ` → ${a.nextAction}` : ''}</span> },
  { key: 'w', label: 'When', render: (a: any) => <span className="xs">{a.owner} · {fmtDateTime(a.doneAt ?? a.dueAt ?? a.at)}</span> }]} /></Card>;

function LeadDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useS(`leads/${id}`);
  const [dlg, setDlg] = useState('');
  const d = q.data;
  return <Dialog title={d ? `${d.company || d.name} · ${d.number}` : 'Lead'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} /><span className="chip">Score {d.score}</span><span className="small muted">{humanize(d.source)} · {d.owner}</span></div>
    <dl className="kv"><dt>Contact</dt><dd>{d.name} · {d.email} {d.phone} {d.consent ? '' : '(no consent recorded)'}</dd><dt>Interest</dt><dd>{d.interest || '—'}</dd>
      <dt>Expected</dt><dd>{money(d.expectedValue)} by {fmtDate(d.expectedClose)}</dd><dt>Why this score</dt><dd className="xs">{d.scoreReasons.join(' · ') || '—'}</dd>
      {d.disqualifyReason && <><dt>Disqualified</dt><dd>{d.disqualifyReason}</dd></>}</dl>
    {!['converted', 'disqualified'].includes(d.status) && <div className="row row--wrap">
      <Button onClick={() => setDlg('convert')}>Convert to opportunity</Button><Button variant="outline" onClick={() => setDlg('act')}>Log activity</Button>
      <Button variant="ghost" onClick={() => setDlg('dq')}>Disqualify</Button></div>}
    {d.opportunities.length > 0 && <p className="small">Opportunities: {d.opportunities.map((x: any) => <a key={x.id} href={`/sales/opportunities?open=${x.id}`}>{x.number} </a>)}</p>}
    <Activities rows={d.activities} />
    {dlg === 'act' && <ActivityForm path={`leads/${id}/activities`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'convert' && <FormDialog title="Convert to opportunity" onClose={() => setDlg('')} submitLabel="Convert" initial={{ amount: d.expectedValue }}
      intro={<p className="small muted">A business lead is linked to the shared organization record (an existing one if it matches) and gets a business account.</p>}
      fields={[{ name: 'name', label: 'Opportunity name' }, { name: 'amount', label: 'Estimated value (₹)', type: 'number', half: true }, { name: 'expected_close', label: 'Expected close', type: 'date', half: true }]}
      onSubmit={(v) => sales.post(`leads/${id}/convert`, v)} onDone={(r: any) => { window.location.href = `/sales/opportunities?open=${r.id}`; }} />}
    {dlg === 'dq' && <FormDialog title="Disqualify lead" onClose={() => setDlg('')} submitLabel="Disqualify" fields={[{ name: 'disqualify_reason', label: 'Reason', required: true }]}
      onSubmit={(v) => sales.patch(`leads/${id}`, { ...v, status: 'disqualified' })} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Opportunities() {
  const o = useOpen();
  const [view, setView] = useState<'board' | 'list'>('board');
  const [f, setF] = useState({ q: '', status: 'open', page: 1 });
  const stale = o.params.get('stale') ? 1 : undefined;
  const board = useS('opportunities', { view: 'board', q: f.q || undefined }, view === 'board' && !stale);
  const list = useS('opportunities', { q: f.q || undefined, status: f.status || undefined, page: f.page, stale }, view === 'list' || !!stale);
  const lk = useS('lookups');
  const move = useAction((v: any) => sales.post(`opportunities/${v.id}/stage`, v), [SK], 'Stage updated');
  return <>{ST('Opportunities & pipeline', 'Stages are configurable. Weighted value = amount × stage probability (a forecast, not revenue).',
    <><DownloadButton api={sales} path="opportunities" filename="opportunities.csv" /><Button onClick={() => o.set({ new: '1' })}><Icon name="plus" size={16} />New opportunity</Button></>)}
    <div className="toolbar"><Tabs value={stale ? 'list' : view} onChange={(v) => setView(v as any)} items={[{ value: 'board', label: 'Board' }, { value: 'list', label: 'List' }]} />
      <div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Name, OPP- number, account" aria-label="Search opportunities" /></div>
      {stale && <span className="chip">Stalled only <a href="/sales/opportunities">clear</a></span>}</div>
    {view === 'board' && !stale ? <Load q={board}>{() => <div className="kanban" style={{ display: 'grid', gridAutoFlow: 'column', gridAutoColumns: 'minmax(220px, 1fr)', gap: 12, overflowX: 'auto' }}>
      {board.data.columns.map((c: any) => <div key={c.key} className="card" style={{ padding: 8 }}>
        <div className="row" style={{ justifyContent: 'space-between' }}><strong className="small">{c.name}</strong><span className="xs muted">{c.count} · {money(c.value)}</span></div>
        <div className="stack" style={{ gap: 6, marginTop: 8 }}>{c.items.map((x: any) => <div key={x.id} className="card" style={{ padding: 8, cursor: 'pointer' }} onClick={() => o.show(x.id)}>
          <div className="small"><strong>{x.name}</strong></div><div className="xs muted">{x.account ?? '—'} · {money(x.amount)} · {fmtDate(x.expectedClose)}</div>
          <select className="field__input" aria-label="Move to stage" value={x.stage} onClick={(e) => e.stopPropagation()}
            onChange={(e) => { if (e.target.value === 'lost') { o.show(x.id); return; } move.mutate({ id: x.id, stage: e.target.value }); }}>
            {(lk.data?.stages ?? []).map((s: any) => <option key={s.key} value={s.key}>{s.name}</option>)}</select></div>)}
          {!c.items.length && <span className="xs muted">Empty</span>}</div></div>)}</div>}</Load>
      : <Card flush><Load q={list}>{() => <><DataTable rows={list.data.results} onRow={(x: any) => o.show(x.id)} empty="No opportunities" columns={[
        { key: 'n', label: 'Opportunity', render: (x: any) => <><strong>{x.name}</strong><div className="xs muted mono">{x.number} · {x.account ?? 'no account'}</div></> },
        { key: 's', label: 'Stage', render: (x: any) => <Status value={tone(x.status)} label={x.stageLabel} /> }, { key: 'a', label: 'Amount', num: true, render: (x: any) => money(x.amount) },
        { key: 'w', label: 'Weighted', num: true, render: (x: any) => money(x.weighted) }, { key: 'c', label: 'Close', render: (x: any) => fmtDate(x.expectedClose) },
        { key: 'o', label: 'Owner', render: (x: any) => x.owner }]} /><Pager page={list.data.page} hasNext={list.data.hasNext} count={list.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>}
    {o.open && <OppDrawer id={o.open} onClose={o.close} />}
    {o.params.get('new') === '1' && <FormDialog title="New opportunity" onClose={o.close} submitLabel="Create" initial={{ commercial_model: 'click_owned_inventory' }} fields={[
      { name: 'name', label: 'Name', required: true }, { name: 'account_id', label: 'Business account', type: 'select', options: (lk.data?.accounts ?? []).map((a: any) => ({ value: a.id, label: a.name })) },
      { name: 'amount', label: 'Estimated value (₹)', type: 'number', half: true }, { name: 'expected_close', label: 'Expected close', type: 'date', half: true },
      { name: 'commercial_model', label: 'Commercial model', type: 'select', options: COMMERCIAL }, { name: 'competitor', label: 'Competition', half: true }, { name: 'next_action', label: 'Next action', half: true }]}
      onSubmit={(v) => sales.post('opportunities', v)} onDone={(r: any) => o.show(r.id)} />}</>;
}

export const COMMERCIAL = [['marketplace', 'Marketplace / mediator'], ['commission_partner', 'Commission-based partner'], ['agency', 'Agency'], ['click_operated', 'Click-operated service'],
  ['click_owned_inventory', 'Click-owned inventory'], ['third_party_fulfillment', 'Third-party fulfillment']].map(([v, l]) => ({ value: v!, label: l! }));

function OppDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useS(`opportunities/${id}`);
  const lk = useS('lookups');
  const [dlg, setDlg] = useState('');
  const d = q.data;
  return <Dialog title={d ? `${d.name} · ${d.number}` : 'Opportunity'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={`${d.stageLabel} · ${d.probability}%`} /><span className="small muted">{d.account ?? 'No account'} · {d.owner} · {humanize(d.commercialModel)}</span></div>
    <Kpis items={[{ label: 'Amount', value: money(d.amount) }, { label: 'Weighted (forecast)', value: money(d.weighted) }, { label: 'Expected close', value: fmtDate(d.expectedClose) }]} />
    {d.lostReason && <Alert tone="warning">Lost: {d.lostReason}</Alert>}
    {d.status === 'open' && <div className="row row--wrap"><Button onClick={() => setDlg('stage')}>Change stage</Button><Button variant="outline" onClick={() => setDlg('act')}>Log activity</Button>
      {d.quotes !== null && <Button variant="outline" onClick={() => { window.location.href = `/sales/quotes?new=1&opportunity=${id}`; }}>New quote</Button>}</div>}
    <Card title="Stage history" flush><DataTable rows={d.history.map((h: any, i: number) => ({ ...h, id: String(i) }))} columns={[
      { key: 's', label: 'Stage', render: (h: any) => `${h.from ? `${humanize(h.from)} → ` : ''}${humanize(h.to)}` }, { key: 'a', label: 'Amount', num: true, render: (h: any) => money(h.amount) },
      { key: 'b', label: 'By', render: (h: any) => <span className="xs">{h.by} · {fmtDateTime(h.at)}</span> }, { key: 'n', label: 'Note', render: (h: any) => <span className="xs">{h.note}</span> }]} /></Card>
    {d.quotes && <Card title="Quotes" flush><DataTable rows={d.quotes} onRow={(x: any) => { window.location.href = `/sales/quotes?open=${x.id}`; }} empty="No quotes yet" columns={[
      { key: 'n', label: 'Quote', render: (x: any) => <span className="mono">{x.number} v{x.version}</span> }, { key: 't', label: 'Total', num: true, render: (x: any) => money(x.total) },
      { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={x.statusLabel} /> }]} /></Card>}
    <Activities rows={d.activities} />
    {dlg === 'act' && <ActivityForm path={`opportunities/${id}/activities`} onClose={() => setDlg('')} onDone={() => void q.refetch()} />}
    {dlg === 'stage' && <FormDialog title="Change stage" onClose={() => setDlg('')} initial={{ stage: d.stage, amount: d.amount }} fields={[
      { name: 'stage', label: 'Stage', type: 'select', required: true, options: (lk.data?.stages ?? []).map((s: any) => ({ value: s.key, label: `${s.name} (${s.probability}%)` })) },
      { name: 'amount', label: 'Amount (₹)', type: 'number', half: true }, { name: 'lost_reason', label: 'Lost reason (when lost)' }, { name: 'note', label: 'Note' }]}
      onSubmit={(v) => sales.post(`opportunities/${id}/stage`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Quotes() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', status: o.params.get('status') ?? '', page: 1 });
  const q = useS('quotes', { q: f.q || undefined, status: f.status || undefined, page: f.page });
  return <>{ST('Quotes', 'Prices come from approved price rules and taxes from Finance tax rules. Discounts above the auto-approval threshold are approved by someone other than the owner.',
    <><DownloadButton api={sales} path="quotes" filename="quotes.csv" /><Button onClick={() => o.set({ new: '1' })}><Icon name="plus" size={16} />New quote</Button></>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="QT- number or customer" aria-label="Search quotes" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">All statuses</option>
        {['draft', 'pending_approval', 'approved', 'sent', 'accepted', 'rejected', 'declined', 'expired', 'converted', 'cancelled'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(x: any) => o.show(x.id)} empty="No quotes" columns={[
        { key: 'n', label: 'Quote', render: (x: any) => <><strong>{x.customer}</strong><div className="xs muted mono">{x.number} v{x.version}{x.opportunity ? ` · ${x.opportunity}` : ''}</div></> },
        { key: 't', label: 'Total', num: true, render: (x: any) => money(x.total) }, { key: 'd', label: 'Discount', num: true, render: (x: any) => <>{money(x.discountTotal)} <span className="xs muted">({pct(x.discountPct)}, {x.discountFunding})</span></> },
        { key: 'v', label: 'Valid until', render: (x: any) => fmtDate(x.validUntil) }, { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={x.statusLabel} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <QuoteDrawer id={o.open} onClose={o.close} />}
    {o.params.get('new') === '1' && <QuoteBuilder opportunity={o.params.get('opportunity')} onClose={o.close} onDone={(r: any) => o.show(r.id)} />}</>;
}

function QuoteBuilder({ opportunity, onClose, onDone }: { opportunity: string | null; onClose: () => void; onDone: (r: any) => void }) {
  const lk = useS('lookups');
  const [h, setH] = useState<any>({ account_id: '', commercial_model: 'click_owned_inventory', seller_partner_id: '', discount_funding: '', fees: '', delivery_charge: '', terms: '' });
  const [lines, setLines] = useState<any[]>([{ sku: '', description: '', quantity: '1', list_price: '', discount_pct: '', tax_rule_id: '' }]);
  const [preview, setPreview] = useState<any>(null);
  const [err, setErr] = useState('');
  const body = () => ({ ...h, opportunity_id: opportunity || undefined, seller_partner_id: h.seller_partner_id || undefined, discount_funding: h.discount_funding || undefined,
    account_id: h.account_id || undefined, lines: lines.filter((l) => l.description || l.sku).map((l) => ({ ...l, tax_rule_id: l.tax_rule_id || undefined })) });
  const run = async (p: boolean) => {
    setErr('');
    try { const r = await sales.post('quotes', p ? { ...body(), preview: true } : body()); if (p) setPreview(r); else onDone(r); } catch (e: any) { setErr(e.message ?? String(e)); }
  };
  const set = (i: number, k: string, v: string) => { setLines(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l))); setPreview(null); };
  const partnerSells = !['click_owned_inventory', 'click_operated'].includes(h.commercial_model);
  return <Dialog title="New quote" wide onClose={onClose}><div className="stack">
    <div className="grid grid--2">
      <label className="field"><span className="field__label">Business account</span><select className="field__input" value={h.account_id} onChange={(e) => setH({ ...h, account_id: e.target.value })}>
        <option value="">— choose —</option>{(lk.data?.accounts ?? []).map((a: any) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
      <label className="field"><span className="field__label">Commercial model</span><select className="field__input" value={h.commercial_model} onChange={(e) => setH({ ...h, commercial_model: e.target.value })}>
        {COMMERCIAL.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</select></label>
      {partnerSells && <label className="field"><span className="field__label">Seller (partner)</span><select className="field__input" value={h.seller_partner_id} onChange={(e) => setH({ ...h, seller_partner_id: e.target.value })}>
        <option value="">— choose —</option>{(lk.data?.partners ?? []).map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}
      <label className="field"><span className="field__label">Discount funded by</span><select className="field__input" value={h.discount_funding} onChange={(e) => setH({ ...h, discount_funding: e.target.value })}>
        <option value="">Seller (default)</option>{(lk.data?.funding ?? []).map((x: any) => <option key={x.value} value={x.value}>{x.label}</option>)}</select></label>
      <label className="field"><span className="field__label">Fees (₹)</span><input className="field__input" type="number" value={h.fees} onChange={(e) => setH({ ...h, fees: e.target.value })} /></label>
      <label className="field"><span className="field__label">Delivery charge (₹)</span><input className="field__input" type="number" value={h.delivery_charge} onChange={(e) => setH({ ...h, delivery_charge: e.target.value })} /></label>
    </div>
    <table className="table"><thead><tr><th>SKU</th><th>Description</th><th>Qty</th><th>List price</th><th>Line disc. %</th><th>Tax</th><th /></tr></thead><tbody>
      {lines.map((l, i) => <tr key={i}>
        <td><input className="field__input" aria-label="SKU" value={l.sku} onChange={(e) => set(i, 'sku', e.target.value)} /></td>
        <td><input className="field__input" aria-label="Description" value={l.description} onChange={(e) => set(i, 'description', e.target.value)} /></td>
        <td><input className="field__input" aria-label="Quantity" type="number" value={l.quantity} onChange={(e) => set(i, 'quantity', e.target.value)} /></td>
        <td><input className="field__input" aria-label="List price" type="number" value={l.list_price} onChange={(e) => set(i, 'list_price', e.target.value)} /></td>
        <td><input className="field__input" aria-label="Discount %" type="number" value={l.discount_pct} onChange={(e) => set(i, 'discount_pct', e.target.value)} /></td>
        <td><select className="field__input" aria-label="Tax rule" value={l.tax_rule_id} onChange={(e) => set(i, 'tax_rule_id', e.target.value)}><option value="">None</option>
          {(lk.data?.taxRules ?? []).map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></td>
        <td><Button size="sm" variant="ghost" onClick={() => setLines(lines.filter((_, j) => j !== i))} aria-label="Remove line">✕</Button></td></tr>)}</tbody></table>
    <div className="row"><Button size="sm" variant="ghost" onClick={() => setLines([...lines, { sku: '', description: '', quantity: '1', list_price: '', discount_pct: '', tax_rule_id: '' }])}>Add line</Button></div>
    {preview && <Alert tone={Number(preview.maxDiscountPct) > 10 ? 'warning' : 'info'}>List {money(preview.listTotal)} → net {money(preview.subtotal)} + tax {money(preview.taxTotal)} = <strong>{money(preview.total)}</strong>.
      Discount {money(preview.discountTotal)} ({preview.maxDiscountPct}%). {preview.lines.map((l: any) => l.priceRule ? `${l.description}: ${l.why}` : '').filter(Boolean).join('; ')}</Alert>}
    {err && <Alert tone="error">{err}</Alert>}
    <div className="row"><Button variant="outline" onClick={() => void run(true)}>Calculate</Button><Button onClick={() => void run(false)}>Create draft</Button></div>
  </div></Dialog>;
}

function QuoteDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useS(`quotes/${id}`);
  const lk = useS('lookups');
  const [dlg, setDlg] = useState('');
  const act = useAction((a: string) => sales.post(`quotes/${id}/${a}`), [SK], 'Done');
  const d = q.data;
  return <Dialog title={d ? `Quote ${d.number} v${d.version}` : 'Quote'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={d.statusLabel} /><span className="small muted">{d.customer} · seller {d.seller} · fulfilment {d.fulfilmentBy} · {humanize(d.commercialModel)}</span></div>
    {d.status === 'pending_approval' && <Alert tone="info">Waiting for discount approval (someone other than the owner approves).</Alert>}
    <DataTable rows={d.lines.map((l: any, i: number) => ({ ...l, id: String(i) }))} columns={[
      { key: 'd', label: 'Item', render: (l: any) => <>{l.description}<div className="xs muted mono">{l.sku}{l.priceRule ? ` · rule ${l.priceRule}` : ''}</div></> },
      { key: 'q', label: 'Qty', num: true, render: (l: any) => l.quantity }, { key: 'l', label: 'List', num: true, render: (l: any) => money(l.listPrice) },
      { key: 'u', label: 'Price', num: true, render: (l: any) => money(l.unitPrice) }, { key: 'x', label: 'Disc.', num: true, render: (l: any) => pct(l.discountPct) },
      { key: 't', label: 'Tax', num: true, render: (l: any) => money(l.taxAmount) }, { key: 'n', label: 'Net', num: true, render: (l: any) => money(l.lineTotal) }]} />
    <dl className="kv"><dt>List total</dt><dd>{money(d.listTotal)}</dd><dt>Discount</dt><dd>{money(d.discountTotal)} ({pct(d.discountPct)}) · funded by {d.discountFunding}</dd>
      <dt>Net + tax + fees</dt><dd>{money(d.subtotal)} + {money(d.taxTotal)} + {money(Number(d.fees) + Number(d.deliveryCharge))}</dd><dt><strong>Total</strong></dt><dd><strong>{money(d.total)}</strong></dd>
      <dt>Valid until</dt><dd>{fmtDate(d.validUntil)}</dd><dt>Payment terms</dt><dd>{d.paymentTermsDays} days</dd></dl>
    <div className="row row--wrap">
      {['draft', 'declined'].includes(d.status) && <Button loading={act.isPending} onClick={() => act.mutate('submit')}>Submit</Button>}
      {d.status === 'approved' && <Button onClick={() => act.mutate('send')}>Mark sent</Button>}
      {d.status === 'sent' && <><Button onClick={() => act.mutate('accept')}>Customer accepted</Button><Button variant="outline" onClick={() => act.mutate('reject')}>Customer rejected</Button></>}
      {d.status === 'accepted' && <Button onClick={() => setDlg('convert')}>Convert to sales order</Button>}
      {!['converted', 'cancelled'].includes(d.status) && <Button variant="ghost" onClick={() => act.mutate('revise')}>New version</Button>}
      {['draft', 'approved', 'sent', 'declined'].includes(d.status) && <Button variant="ghost" onClick={() => act.mutate('cancel')}>Cancel</Button>}</div>
    {d.versions.length > 1 && <p className="xs muted">Versions: {d.versions.map((v: any) => `v${v.version} ${humanize(v.status)} ${money(v.total)}`).join(' · ')}</p>}
    {d.orders.length > 0 && <p className="small">Orders: {d.orders.map((x: any) => <a key={x.id} href={`/sales/orders?open=${x.id}`}>{x.number} </a>)}</p>}
    {dlg === 'convert' && <FormDialog title="Create sales order" onClose={() => setDlg('')} submitLabel="Create order"
      intro={<p className="small muted">When Click sells its own stock, choose the warehouse; Inventory reserves and fulfils it. When a partner sells, the partner fulfils.</p>}
      fields={[{ name: 'warehouse_id', label: 'Warehouse (Click-owned stock)', type: 'select', options: (lk.data?.warehouses ?? []).map((w: any) => ({ value: w.id, label: w.name })) },
        { name: 'shipping_address', label: 'Shipping address' }]}
      onSubmit={(v) => sales.post(`quotes/${id}/convert`, v)} onDone={(r: any) => { window.location.href = `/sales/orders?open=${r.id}`; }} />}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Orders() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', status: '', page: 1 });
  const q = useS('orders', { q: f.q || undefined, status: f.status || undefined, page: f.page });
  return <>{ST('Sales orders', 'Accepted B2B and assisted sales. Each shows who sells, who owns the stock and who fulfils. Customer-app orders stay in Operations.',
    <DownloadButton api={sales} path="orders" filename="sales-orders.csv" />)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="SO- number or account" aria-label="Search orders" /></div>
      <select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })}><option value="">All statuses</option>
        {['created', 'on_hold', 'confirmed', 'processing', 'ready', 'dispatched', 'delivered', 'closed', 'cancelled'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(x: any) => o.show(x.id)} empty="No sales orders" columns={[
        { key: 'n', label: 'Order', render: (x: any) => <><strong>{x.account}</strong><div className="xs muted mono">{x.number}{x.quote ? ` · ${x.quote}` : ''}</div></> },
        { key: 'm', label: 'Seller / stock / fulfils', render: (x: any) => <span className="xs">{x.seller} / {x.inventoryOwner} / {x.fulfilmentBy}</span> },
        { key: 't', label: 'Total', num: true, render: (x: any) => money(x.total) }, { key: 'f', label: 'Fulfillment', render: (x: any) => <span className="xs">{x.fulfillment ? `${x.fulfillment} · ${x.fulfillmentStatus}` : '—'}</span> },
        { key: 'i', label: 'Invoice', render: (x: any) => <span className="xs">{x.invoiceStatus ?? '—'}</span> }, { key: 's', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <OrderDrawer id={o.open} onClose={o.close} />}</>;
}

function OrderDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useS(`orders/${id}`);
  const [dlg, setDlg] = useState('');
  const act = useAction((v: any) => sales.post(`orders/${id}/${v.a}`, v), [SK], 'Done');
  const d = q.data;
  return <Dialog title={d ? `Sales order ${d.number}` : 'Sales order'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={humanize(d.status)} /><span className="small muted">{d.account} · {humanize(d.commercialModel)} · seller {d.seller} · stock {d.inventoryOwner} · fulfils {d.fulfilmentBy}</span></div>
    {d.creditCheck?.reasons?.length > 0 && <Alert tone="warning">Credit check: {d.creditCheck.reasons.join(' ')}</Alert>}
    {d.cancelReason && <Alert tone="warning">Cancelled: {d.cancelReason}</Alert>}
    <DataTable rows={d.lines.map((l: any, i: number) => ({ ...l, id: String(i) }))} columns={[{ key: 'd', label: 'Item', render: (l: any) => <>{l.description}<div className="xs muted mono">{l.sku}</div></> },
      { key: 'q', label: 'Qty', num: true, render: (l: any) => l.quantity }, { key: 'u', label: 'Price', num: true, render: (l: any) => money(l.unitPrice) },
      { key: 'x', label: 'Disc.', num: true, render: (l: any) => pct(l.discountPct) }, { key: 'n', label: 'Net', num: true, render: (l: any) => money(l.lineTotal) }]} />
    <dl className="kv"><dt>Total</dt><dd><strong>{money(d.total)}</strong> (tax {money(d.taxTotal)}, discount {money(d.discountTotal)} funded by {d.discountFunding})</dd>
      <dt>Fulfillment (Inventory)</dt><dd>{d.fulfillment ? `${d.fulfillment} · ${d.fulfillmentStatus}` : d.fulfilmentBy === 'click' ? 'Not yet requested' : `By the ${d.fulfilmentBy}`}</dd>
      <dt>Shipment (Supply Chain)</dt><dd>{d.shipment ? `${d.shipment.number} · ${d.shipment.status}` : '—'}</dd>
      <dt>Invoice (Finance)</dt><dd>{d.invoiceStatus ? `${d.invoiceNumber} · ${d.invoiceStatus}` : d.seller === 'click' ? 'Not invoiced' : 'Partner invoices the customer'}</dd></dl>
    <div className="row row--wrap">
      {['created', 'on_hold'].includes(d.status) && <Button loading={act.isPending} onClick={() => act.mutate({ a: 'confirm' })}>Confirm (credit check)</Button>}
      {d.next.map((s: string) => <Button key={s} variant="outline" onClick={() => act.mutate({ a: 'advance', to: s })}>Mark {humanize(s)}</Button>)}
      {d.seller === 'click' && !d.invoiceStatus && !['created', 'on_hold', 'cancelled'].includes(d.status) && <Button variant="outline" onClick={() => act.mutate({ a: 'invoice' })}>Send to Finance for invoice</Button>}
      {!['cancelled', 'closed', 'delivered', 'dispatched', 'ready'].includes(d.status) && <Button variant="ghost" onClick={() => setDlg('cancel')}>Cancel order</Button>}</div>
    <Card title="Timeline" flush><DataTable rows={d.events.map((e: any, i: number) => ({ ...e, id: String(i) }))} columns={[
      { key: 's', label: 'Status', render: (e: any) => `${e.from ? `${humanize(e.from)} → ` : ''}${humanize(e.to)}` }, { key: 'n', label: 'Note', render: (e: any) => <span className="xs">{e.note}</span> },
      { key: 'b', label: 'By', render: (e: any) => <span className="xs">{e.by} · {fmtDateTime(e.at)}</span> }]} /></Card>
    {dlg === 'cancel' && <FormDialog title="Cancel order" onClose={() => setDlg('')} submitLabel="Cancel order" fields={[{ name: 'reason', label: 'Reason', required: true }]}
      onSubmit={(v) => sales.post(`orders/${id}/cancel`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}

// ---------------------------------------------------------------------------------------------------------------------
export function Accounts() {
  const o = useOpen();
  const [f, setF] = useState({ q: '', page: 1 });
  const q = useS('accounts', { q: f.q || undefined, page: f.page });
  return <>{ST('Business accounts', 'Commercial terms for business customers. The legal entity, contacts and locations are the shared organization record (Partners & Suppliers).',
    <Button onClick={() => o.set({ new: '1' })}><Icon name="plus" size={16} />New account</Button>)}
    <Card flush><div className="toolbar"><div className="search-input"><Icon name="search" size={16} /><input value={f.q} onChange={(e) => setF({ q: e.target.value, page: 1 })} placeholder="Name, ACC- number, GSTIN" aria-label="Search accounts" /></div></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(x: any) => o.show(x.id)} empty="No business accounts" columns={[
        { key: 'n', label: 'Account', render: (x: any) => <><strong>{x.name}</strong><div className="xs muted mono">{x.number} · {x.orgCode}{x.city ? ` · ${x.city}` : ''}</div></> },
        { key: 's', label: 'Segment', render: (x: any) => humanize(x.segment) }, { key: 'c', label: 'Credit limit', num: true, render: (x: any) => Number(x.creditLimit) ? money(x.creditLimit) : 'No limit' },
        { key: 't', label: 'Terms', render: (x: any) => `${x.paymentTermsDays} d` }, { key: 'o', label: 'Owner', render: (x: any) => x.owner },
        { key: 'st', label: 'Status', render: (x: any) => <Status value={tone(x.status)} label={humanize(x.status)} /> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {o.open && <AccountDrawer id={o.open} onClose={o.close} />}
    {o.params.get('new') === '1' && <FormDialog title="New business account" onClose={o.close} submitLabel="Create" initial={{ segment: 'smb', payment_terms_days: 30 }}
      intro={<p className="small muted">If the business already exists as an organization (for example it is also a partner or supplier), it is linked — not duplicated.</p>}
      fields={[{ name: 'legal_name', label: 'Legal name', required: true }, { name: 'tax_id', label: 'GSTIN', half: true }, { name: 'city', label: 'City', half: true },
        { name: 'email', label: 'Email', type: 'email', half: true }, { name: 'phone', label: 'Phone', half: true },
        { name: 'segment', label: 'Segment', type: 'select', half: true, options: [['smb', 'Small business'], ['mid', 'Mid-market'], ['enterprise', 'Enterprise'], ['government', 'Government'], ['partner', 'Partner as customer']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', half: true }]}
      onSubmit={(v) => sales.post('accounts', v)} onDone={(r: any) => o.show(r.id)} />}</>;
}

function AccountDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useS(`accounts/${id}`);
  const [dlg, setDlg] = useState('');
  const d = q.data;
  return <Dialog title={d ? `${d.name} · ${d.number}` : 'Account'} wide onClose={onClose}><Load q={q}>{() => <div className="stack">
    <div className="row row--wrap"><Status value={tone(d.status)} label={humanize(d.status)} /><span className="small muted">{humanize(d.segment)} · {d.owner} · {d.territory ?? 'no territory'}</span>
      {d.relationships.map((r: any) => <span key={r.kind} className="chip">{r.kind}</span>)}</div>
    <Kpis items={[{ label: 'Credit limit', value: Number(d.creditLimit) ? money(d.creditLimit) : 'No limit' }, { label: 'Payment terms', value: `${d.paymentTermsDays} days` },
      { label: 'Receivables (Finance)', value: d.receivables !== undefined ? money(d.receivables) : 'Finance only' }]} />
    <div className="row"><Button variant="outline" onClick={() => setDlg('terms')}>Change credit terms</Button><a className="small" href={`/partners/organizations?open=${d.externalId}`}>Organization record {d.orgCode}</a></div>
    <Card title="Contacts" flush><DataTable rows={d.contacts} empty="No contacts — add them on the organization record" columns={[
      { key: 'n', label: 'Name', render: (c: any) => <>{c.name}<div className="xs muted">{c.designation}</div></> }, { key: 'r', label: 'Buying roles', render: (c: any) => <span className="xs">{c.roles.join(', ') || '—'}</span> },
      { key: 'c', label: 'Contact', render: (c: any) => <span className="xs">{c.email} {c.phone}</span> }]} /></Card>
    {d.opportunities && <Card title="Opportunities" flush><DataTable rows={d.opportunities} onRow={(x: any) => { window.location.href = `/sales/opportunities?open=${x.id}`; }} empty="None" columns={[
      { key: 'n', label: 'Opportunity', render: (x: any) => x.name }, { key: 's', label: 'Stage', render: (x: any) => x.stageLabel }, { key: 'a', label: 'Amount', num: true, render: (x: any) => money(x.amount) }]} /></Card>}
    {d.orders && <Card title="Sales orders" flush><DataTable rows={d.orders} onRow={(x: any) => { window.location.href = `/sales/orders?open=${x.id}`; }} empty="None" columns={[
      { key: 'n', label: 'Order', render: (x: any) => <span className="mono">{x.number}</span> }, { key: 't', label: 'Total', num: true, render: (x: any) => money(x.total) },
      { key: 's', label: 'Status', render: (x: any) => humanize(x.status) }]} /></Card>}
    {dlg === 'terms' && <FormDialog title="Credit terms" onClose={() => setDlg('')} initial={{ credit_limit: d.creditLimit, payment_terms_days: d.paymentTermsDays, purchase_limit: d.purchaseLimit ?? '' }}
      intro={<p className="small muted">Set by Finance or a commercial approver. The change is recorded.</p>}
      fields={[{ name: 'credit_limit', label: 'Credit limit (₹, 0 = none)', type: 'number', half: true }, { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', half: true },
        { name: 'purchase_limit', label: 'Per-order purchase limit (₹, blank = none)', type: 'number' }]}
      onSubmit={(v) => sales.patch(`accounts/${id}`, v)} onDone={() => void q.refetch()} />}
  </div>}</Load></Dialog>;
}
