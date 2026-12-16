/* eslint-disable @typescript-eslint/no-explicit-any */
/** Sales & Commerce: pricing & fees, promotions, subscriptions, marketplace economics, after-sales, targets, forecast,
 *  analytics, commercial risk and settings. */
import { useState } from 'react';
import { Button } from '@click/ui';
import { sales } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { DownloadButton, Kpis, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Pager, Status, Tabs } from '../../components/ui';
import { Load, SK, ST, tone, useOpen, useS } from './index';

const pct = (v: any) => (v === null || v === undefined ? '—' : `${v}%`);

export function Pricing() {
  const q = useS('pricing');
  const lk = useS('lookups');
  const [dlg, setDlg] = useState('');
  const [pv, setPv] = useState<any>(null);
  const retire = useAction((id: string) => sales.post('pricing', { retire_id: id }), [SK], 'Rule retired');
  return <>{ST('Pricing & fees', 'Price rules apply to quotes and orders only after someone other than their author approves them. Partner commission and fees agreed with partners stay in Finance agreements.',
    <><Button variant="outline" onClick={() => setDlg('preview')}>Check a price</Button><Button onClick={() => setDlg('rule')}>New price rule</Button></>)}
    {pv && <Alert tone="info">Price: <strong>{money(pv.unitPrice)}</strong> — {pv.why}{pv.rule ? ` (${pv.rule})` : ''}</Alert>}
    <Load q={q}>{() => <div className="stack">
      <Card title="Price rules" flush><DataTable rows={q.data.rules} empty="No price rules — list prices apply" columns={[
        { key: 'n', label: 'Rule', render: (r: any) => <><strong>{r.name}</strong><div className="xs muted mono">{r.code} · {r.kindLabel}</div></> },
        { key: 's', label: 'Applies to', render: (r: any) => <span className="xs">{[r.sku && `SKU ${r.sku}`, r.account, r.channel, r.city, Number(r.minQuantity) ? `≥ ${r.minQuantity}` : ''].filter(Boolean).join(' · ') || 'Everything'}</span> },
        { key: 'm', label: 'Price', render: (r: any) => (r.method === 'fixed' ? money(r.value) : r.method === 'pct_off' ? `${r.value}% off` : `${money(r.value)} off`) },
        { key: 'p', label: 'Priority', num: true, render: (r: any) => r.priority }, { key: 'e', label: 'Effective', render: (r: any) => <span className="xs">{fmtDate(r.effectiveFrom)} – {fmtDate(r.effectiveTo)}</span> },
        { key: 'st', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={humanize(r.status)} /> },
        { key: 'a', label: '', render: (r: any) => r.status === 'active' && <Button size="sm" variant="ghost" onClick={() => retire.mutate(r.id)}>Retire</Button> }]} /></Card>
      <Card title="Fee definitions" flush><DataTable rows={q.data.fees} empty="No fees defined" columns={[
        { key: 'n', label: 'Fee', render: (f: any) => <><strong>{f.name}</strong><div className="xs muted">{f.kind}</div></> }, { key: 'd', label: 'Definition', render: (f: any) => <span className="xs">{f.definition}</span> },
        { key: 'v', label: 'Amount', render: (f: any) => (f.method === 'pct' ? `${f.value}%` : money(f.value)) }, { key: 'p', label: 'Paid by', render: (f: any) => f.paidBy }]} /></Card></div>}</Load>
    {dlg === 'rule' && <FormDialog title="New price rule" wide onClose={() => setDlg('')} submitLabel="Submit for approval" initial={{ kind: 'volume', method: 'pct_off', priority: 100 }} fields={[
      { name: 'name', label: 'Name', required: true }, { name: 'kind', label: 'Kind', type: 'select', half: true, options: lk.data?.priceRuleKinds ?? [] },
      { name: 'method', label: 'Method', type: 'select', half: true, options: [{ value: 'pct_off', label: '% off list' }, { value: 'amount_off', label: 'Amount off list' }, { value: 'fixed', label: 'Fixed price' }] },
      { name: 'value', label: 'Value', type: 'number', required: true, half: true }, { name: 'priority', label: 'Priority (lower wins)', type: 'number', half: true },
      { name: 'sku', label: 'SKU (blank = any)', half: true }, { name: 'min_quantity', label: 'Minimum quantity', type: 'number', half: true },
      { name: 'account_id', label: 'Business account (customer-specific)', type: 'select', options: (lk.data?.accounts ?? []).map((a: any) => ({ value: a.id, label: a.name })) },
      { name: 'channel', label: 'Channel', type: 'select', half: true, options: lk.data?.channels ?? [] }, { name: 'city', label: 'City', half: true },
      { name: 'effective_from', label: 'From', type: 'date', half: true }, { name: 'effective_to', label: 'To', type: 'date', half: true }]}
      onSubmit={(v) => sales.post('pricing', v)} onDone={() => void q.refetch()} />}
    {dlg === 'preview' && <FormDialog title="Check a price" onClose={() => setDlg('')} submitLabel="Check"
      fields={[{ name: 'sku', label: 'SKU', half: true }, { name: 'list_price', label: 'List price', type: 'number', required: true, half: true }, { name: 'quantity', label: 'Quantity', type: 'number', half: true },
        { name: 'account_id', label: 'Account', type: 'select', half: true, options: (lk.data?.accounts ?? []).map((a: any) => ({ value: a.id, label: a.name })) }]}
      onSubmit={(v) => sales.post('pricing', { ...v, preview: true })} onDone={(r: any) => setPv(r)} />}</>;
}

export function Promotions() {
  const q = useS('promotions');
  const lk = useS('lookups');
  const [dlg, setDlg] = useState(false);
  const act = useAction((v: any) => sales.post(`promotions/${v.id}/${v.a}`), [SK], 'Done');
  return <>{ST('Discounts & promotions', 'Every promotion says who funds the discount — Click, the partner, shared or a sponsor. A discount is not automatically a Click expense.',
    <Button onClick={() => setDlg(true)}>New promotion</Button>)}
    <Load q={q}>{() => <div className="stack">
      <Card flush><DataTable rows={q.data.results} empty="No promotions" columns={[
        { key: 'n', label: 'Promotion', render: (p: any) => <><strong>{p.name}</strong><div className="xs muted mono">{p.number} · {p.kindLabel}{p.code ? ` · ${p.code}` : ''}</div></> },
        { key: 'v', label: 'Discount', render: (p: any) => (p.method === 'pct' ? `${p.value}%` : money(p.value)) },
        { key: 'f', label: 'Funded by', render: (p: any) => <>{p.fundingLabel}{p.funding === 'shared' ? ` (Click ${p.clickSharePct}%)` : ''}<div className="xs muted">{p.partner ?? p.sponsor}</div></> },
        { key: 'b', label: 'Budget / spent', num: true, render: (p: any) => <>{money(p.spent)} / {money(p.budget)}</> },
        { key: 'd', label: 'Runs', render: (p: any) => <span className="xs">{fmtDate(p.startsAt)} – {fmtDate(p.endsAt)}</span> },
        { key: 's', label: 'Status', render: (p: any) => <Status value={tone(p.status)} label={humanize(p.status)} /> },
        { key: 'a', label: '', render: (p: any) => <span className="row" style={{ gap: 4 }}>
          {p.status === 'active' && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: p.id, a: 'pause' })}>Pause</Button>}
          {p.status === 'paused' && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: p.id, a: 'resume' })}>Resume</Button>}
          {['active', 'paused', 'scheduled'].includes(p.status) && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: p.id, a: 'end' })}>End</Button>}</span> }]} /></Card>
      <Card title="Partner offers (partner-funded, run in the partner app)" flush><DataTable rows={q.data.partnerOffers.map((x: any, i: number) => ({ ...x, id: String(i) }))} empty="No partner offers" columns={[
        { key: 's', label: 'Store', render: (x: any) => x.store }, { key: 't', label: 'Offer', render: (x: any) => <>{x.title}<div className="xs muted">{x.description}</div></> },
        { key: 'a', label: 'Live', render: (x: any) => (x.active ? 'Yes' : 'No') }]} /></Card></div>}</Load>
    {dlg && <FormDialog title="New promotion" wide onClose={() => setDlg(false)} submitLabel="Submit for approval" initial={{ kind: 'coupon', method: 'pct', funding: 'click', per_customer_limit: 1 }} fields={[
      { name: 'name', label: 'Name', required: true }, { name: 'kind', label: 'Type', type: 'select', half: true, options: lk.data?.promotionKinds ?? [] }, { name: 'code', label: 'Promo code', half: true },
      { name: 'method', label: 'Discount', type: 'select', half: true, options: [{ value: 'pct', label: 'Percentage' }, { value: 'amount', label: 'Fixed amount' }] },
      { name: 'value', label: 'Value', type: 'number', required: true, half: true }, { name: 'max_discount', label: 'Max discount (₹)', type: 'number', half: true },
      { name: 'min_order', label: 'Minimum order (₹)', type: 'number', half: true },
      { name: 'funding', label: 'Who funds it', type: 'select', required: true, half: true, options: lk.data?.funding ?? [] },
      { name: 'click_share_pct', label: "Click's share % (shared)", type: 'number', half: true },
      { name: 'partner_id', label: 'Funding partner', type: 'select', options: (lk.data?.partners ?? []).map((p: any) => ({ value: p.id, label: p.name })) },
      { name: 'sponsor_name', label: 'Sponsor / brand', half: true }, { name: 'budget', label: 'Budget (₹)', type: 'number', half: true },
      { name: 'usage_limit', label: 'Total uses', type: 'number', half: true }, { name: 'per_customer_limit', label: 'Uses per customer', type: 'number', half: true },
      { name: 'starts_at', label: 'Starts', type: 'datetime-local', required: true, half: true }, { name: 'ends_at', label: 'Ends', type: 'datetime-local', required: true, half: true },
      { name: 'terms', label: 'Terms', type: 'textarea' }, { name: 'stackable', label: 'Can combine with other offers', type: 'checkbox' }]}
      onSubmit={(v) => sales.post('promotions', v)} onDone={() => void q.refetch()} />}</>;
}

export function Subscriptions() {
  const [f, setF] = useState({ status: '', page: 1 });
  const q = useS('subscriptions', { status: f.status || undefined, page: f.page });
  const lk = useS('lookups');
  const [dlg, setDlg] = useState<any>(null);
  const act = useAction((v: any) => sales.post(`subscriptions/${v.id}/${v.a}`, v), [SK], 'Done');
  return <>{ST('Subscriptions & memberships', 'Plans, renewals, pauses and cancellations with their history. Billing and revenue recognition stay in Finance.',
    <Button onClick={() => setDlg({ kind: 'new' })}>New subscription</Button>)}
    <Card flush><div className="toolbar"><select className="field__input" aria-label="Status" value={f.status} onChange={(e) => setF({ status: e.target.value, page: 1 })}><option value="">All</option>
      {['trial', 'active', 'past_due', 'paused', 'cancelled', 'expired'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
      <Load q={q}>{() => <><DataTable rows={q.data.results} empty="No subscriptions" columns={[
        { key: 'n', label: 'Subscriber', render: (s: any) => <><strong>{s.subscriber}</strong><div className="xs muted mono">{s.number} · {s.plan}</div></> },
        { key: 'p', label: 'Price', num: true, render: (s: any) => `${money(s.price)} / ${s.interval}` }, { key: 'r', label: 'Renews', render: (s: any) => fmtDate(s.renewsOn) },
        { key: 'pay', label: 'Payment', render: (s: any) => humanize(s.paymentStatus) }, { key: 's', label: 'Status', render: (s: any) => <Status value={tone(s.status)} label={humanize(s.status)} /> },
        { key: 'a', label: '', render: (s: any) => <span className="row" style={{ gap: 4 }}>
          {s.status === 'active' && <><Button size="sm" variant="ghost" onClick={() => act.mutate({ id: s.id, a: 'renew' })}>Renew</Button><Button size="sm" variant="ghost" onClick={() => act.mutate({ id: s.id, a: 'pause' })}>Pause</Button></>}
          {['paused', 'past_due', 'trial'].includes(s.status) && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: s.id, a: 'resume' })}>Activate</Button>}
          {!['cancelled', 'expired'].includes(s.status) && <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'cancel', id: s.id })}>Cancel</Button>}</span> }]} />
        <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={(p) => setF({ ...f, page: p })} /></>}</Load></Card>
    {dlg?.kind === 'new' && <FormDialog title="New subscription" onClose={() => setDlg(null)} fields={[
      { name: 'plan_id', label: 'Plan', type: 'select', required: true, options: (lk.data?.plans ?? []).map((p: any) => ({ value: p.id, label: p.name })) },
      { name: 'account_id', label: 'Business account', type: 'select', options: (lk.data?.accounts ?? []).map((a: any) => ({ value: a.id, label: a.name })) },
      { name: 'customer_code', label: 'or customer code (CL-CU-…)' }, { name: 'skip_trial', label: 'Start without the trial', type: 'checkbox' }]}
      onSubmit={(v) => sales.post('subscriptions', v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'cancel' && <FormDialog title="Cancel subscription" onClose={() => setDlg(null)} submitLabel="Cancel subscription" fields={[{ name: 'note', label: 'Reason', required: true }]}
      onSubmit={(v) => sales.post(`subscriptions/${dlg.id}/cancel`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Marketplace() {
  const [days, setDays] = useState('30');
  const q = useS('marketplace', { days });
  const lk = useS('lookups');
  const [sim, setSim] = useState<any>(null);
  return <>{ST('Marketplace economics', 'What customers paid, what partners earned and what Click earned — never the same number. Figures come from Finance (posted per payment with the agreement in force).',
    <><select className="field__input" aria-label="Period" value={days} onChange={(e) => setDays(e.target.value)}>{[['7', '7 days'], ['30', '30 days'], ['90', '90 days'], ['365', '12 months']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
      <DownloadButton api={sales} path="marketplace" query={{ days }} filename="marketplace-by-partner.csv" /></>)}
    <Load q={q}>{() => { const d = q.data; return <div className="stack">
      <Kpis items={[{ label: 'Transaction value (GTV)', value: money(d.totals.gross), hint: `${d.transactions} sales · ${d.refunds} refunds` }, { label: 'Partner earnings', value: money(d.totals.partnerShare) },
        { label: 'Click revenue', value: money(d.totals.clickRevenue), hint: `take rate ${pct(d.takeRatePct)}`, tone: 'good' }, { label: 'Click net', value: money(d.totals.clickNet) }]} />
      <Card title="Where the money goes" flush><DataTable rows={d.lines.map((l: any) => ({ ...l, id: l.key }))} columns={[
        { key: 'l', label: 'Line', render: (l: any) => (l.isRevenue ? <strong>{l.label}</strong> : l.label) }, { key: 'v', label: 'Amount', num: true, render: (l: any) => money(l.value) },
        { key: 'r', label: 'Click revenue?', render: (l: any) => (l.isRevenue ? 'Yes' : 'No') }]} /></Card>
      <div className="grid grid--2">
        <Card title="By commercial model" flush><DataTable rows={d.byModel.map((r: any) => ({ ...r, id: r.commercialModel }))} empty="No transactions" columns={[
          { key: 'm', label: 'Model', render: (r: any) => humanize(r.commercialModel) }, { key: 'g', label: 'GTV', num: true, render: (r: any) => money(r.gross) },
          { key: 'p', label: 'Partners', num: true, render: (r: any) => money(r.partnerShare) }, { key: 'c', label: 'Click', num: true, render: (r: any) => money(r.clickRevenue) }]} /></Card>
        <Card title="Top partners / stores" flush><DataTable rows={d.byPartner.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No transactions" columns={[
          { key: 's', label: 'Store', render: (r: any) => r.store || '—' }, { key: 'g', label: 'GTV', num: true, render: (r: any) => money(r.gross) },
          { key: 'cm', label: 'Commission', num: true, render: (r: any) => money(r.commission) }, { key: 'p', label: 'Partner', num: true, render: (r: any) => money(r.partnerShare) }]} /></Card></div>
      <p className="xs muted">Source: {d.source}.</p></div>; }}</Load>
    <Card title="Commission simulator"><FormDialogInline lk={lk.data} onResult={setSim} />
      {sim && (sim.agreement ? <dl className="kv"><dt>Agreement</dt><dd>{sim.agreement.code || 'Default'} v{sim.agreement.version} · {sim.agreement.commissionPct}% + {sim.agreement.platformFeePct}% + {money(sim.agreement.fixedFee)}</dd>
        <dt>Customer pays</dt><dd>{money(sim.customerPays)}</dd><dt>Commission / platform fee / tax on fees</dt><dd>{money(sim.commission)} / {money(sim.platformFee)} / {money(sim.feeTax)}</dd>
        <dt>Discount by Click / partner</dt><dd>{money(sim.discountByClick)} / {money(sim.discountByPartner)}</dd>
        <dt>Partner earnings</dt><dd><strong>{money(sim.partnerEarnings)}</strong></dd><dt>Click revenue</dt><dd><strong>{money(sim.clickRevenue)}</strong></dd>
        <dt /><dd className="xs muted">{sim.note}</dd></dl> : <Alert tone="warning">{sim.note}</Alert>)}</Card></>;
}

function FormDialogInline({ lk, onResult }: { lk: any; onResult: (r: any) => void }) {
  const [v, setV] = useState<any>({ partner_id: '', amount: '1000', delivery_fee: '0', discount: '0', discount_funding: 'partner' });
  const go = async () => onResult(await sales.post('marketplace', v));
  return <div className="row row--wrap" style={{ alignItems: 'end' }}>
    <label className="field"><span className="field__label">Partner</span><select className="field__input" value={v.partner_id} onChange={(e) => setV({ ...v, partner_id: e.target.value })}>
      <option value="">Default agreement</option>{(lk?.partners ?? []).map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    {(['amount', 'delivery_fee', 'discount'] as const).map((k) => <label key={k} className="field"><span className="field__label">{humanize(k)} (₹)</span>
      <input className="field__input" type="number" value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></label>)}
    <label className="field"><span className="field__label">Discount funded by</span><select className="field__input" value={v.discount_funding} onChange={(e) => setV({ ...v, discount_funding: e.target.value })}>
      {['partner', 'click', 'shared'].map((x) => <option key={x} value={x}>{humanize(x)}</option>)}</select></label>
    <Button variant="outline" onClick={() => void go()}>Calculate</Button></div>;
}

export function AfterSales() {
  const o = useOpen();
  const [tab, setTab] = useState<'requests' | 'returns' | 'cancellations'>('requests');
  const [st, setSt] = useState(o.params.get('status') ?? '');
  const [page, setPage] = useState(1);
  const q = useS('after-sales', { tab: tab === 'requests' ? undefined : tab, status: st || undefined, page });
  const [dlg, setDlg] = useState<any>(null);
  return <>{ST('Cancellations, returns & refunds', 'Requests say who bears the cost (from the partner agreement by default). Approval is by someone else; Finance executes the money and records the reference.',
    <Button onClick={() => setDlg({ kind: 'new' })}>New request</Button>)}
    <Tabs value={tab} onChange={(v) => { setTab(v); setPage(1); }} items={[{ value: 'requests', label: 'Requests' }, { value: 'returns', label: 'Customer returns' }, { value: 'cancellations', label: 'Cancelled orders' }]} />
    {tab === 'requests' && <div className="toolbar"><select className="field__input" aria-label="Status" value={st} onChange={(e) => setSt(e.target.value)}><option value="">All</option>
      {['pending_approval', 'approved', 'completed', 'rejected'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>}
    <Card flush><Load q={q}>{() => <><DataTable rows={q.data.results} empty="Nothing here" columns={tab === 'requests' ? [
      { key: 'n', label: 'Request', render: (r: any) => <><strong>{r.kindLabel}</strong><div className="xs muted mono">{r.number} · {r.order ?? r.salesOrder}</div></> },
      { key: 'a', label: 'Amount', num: true, render: (r: any) => money(r.amount) }, { key: 'r', label: 'Reason', render: (r: any) => <span className="xs">{r.reason}</span> },
      { key: 'p', label: 'Cost borne by', render: (r: any) => <>{r.responsibilityLabel}{r.responsibility === 'shared' ? ` (Click ${r.clickSharePct}%)` : ''}</> },
      { key: 's', label: 'Status', render: (r: any) => <><Status value={tone(r.status)} label={r.statusLabel} />{r.financeReference && <div className="xs mono">{r.financeReference}</div>}</> },
      { key: 'x', label: '', render: (r: any) => r.status === 'approved' && <Button size="sm" variant="ghost" onClick={() => setDlg({ kind: 'complete', id: r.id })}>Record Finance reference</Button> }]
      : tab === 'returns' ? [{ key: 'o', label: 'Order', render: (r: any) => <><span className="mono">{r.order}</span><div className="xs muted">{r.item} × {r.quantity}</div></> },
        { key: 'r', label: 'Reason', render: (r: any) => r.reason }, { key: 'k', label: 'Kind', render: (r: any) => humanize(r.kind) },
        { key: 'a', label: 'Refund', num: true, render: (r: any) => money(r.refundAmount) }, { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={humanize(r.status)} /> }]
        : [{ key: 'o', label: 'Order', render: (r: any) => <span className="mono">{r.order}</span> }, { key: 's', label: 'Store', render: (r: any) => r.store },
          { key: 't', label: 'Total', num: true, render: (r: any) => money(r.total) }, { key: 'a', label: 'Cancelled', render: (r: any) => fmtDateTime(r.at) }]} />
      <Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {dlg?.kind === 'new' && <FormDialog title="New cancellation / return / refund request" onClose={() => setDlg(null)} submitLabel="Submit for approval" initial={{ kind: 'refund' }}
      intro={<p className="small muted">Leave “cost borne by” empty to use the partner agreement in force.</p>} fields={[
        { name: 'kind', label: 'Type', type: 'select', required: true, half: true, options: [['cancellation', 'Cancellation'], ['return', 'Return'], ['refund', 'Refund'], ['partial_refund', 'Partial refund'], ['goodwill', 'Goodwill credit']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'order_number', label: 'Customer order number (CLK-…)', half: true }, { name: 'amount', label: 'Amount (₹)', type: 'number', required: true, half: true },
        { name: 'responsibility', label: 'Cost borne by', type: 'select', half: true, options: [{ value: 'click', label: 'Click' }, { value: 'partner', label: 'Partner' }, { value: 'shared', label: 'Shared' }] },
        { name: 'click_share_pct', label: "Click's share % (shared)", type: 'number', half: true }, { name: 'support_ticket', label: 'Support ticket', half: true },
        { name: 'reason', label: 'Reason', required: true }]}
      onSubmit={(v) => sales.post('after-sales', v)} onDone={() => void q.refetch()} />}
    {dlg?.kind === 'complete' && <FormDialog title="Record Finance reference" onClose={() => setDlg(null)} submitLabel="Mark completed" fields={[{ name: 'reference', label: 'Refund / credit note reference', required: true }]}
      onSubmit={(v) => sales.post(`after-sales/${dlg.id}/complete`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Targets() {
  const q = useS('targets');
  const lk = useS('lookups');
  const [dlg, setDlg] = useState('');
  return <>{ST('Targets & territories', 'Target, actual and forecast are separate numbers. Marketplace GTV and Click revenue targets are organization-wide — that money is not attributed to a salesperson.',
    <><Button variant="outline" onClick={() => setDlg('territory')}>New territory</Button><Button onClick={() => setDlg('target')}>New target</Button></>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Targets" flush><DataTable rows={q.data.targets} empty="No targets" columns={[
        { key: 'n', label: 'Target', render: (t: any) => <><strong>{t.name}</strong><div className="xs muted">{t.metricLabel} · {t.owner ?? t.territory ?? 'Team'}</div></> },
        { key: 'p', label: 'Period', render: (t: any) => <span className="xs">{fmtDate(t.from)} – {fmtDate(t.to)}</span> },
        { key: 't', label: 'Target', num: true, render: (t: any) => (t.metric === 'new_accounts' ? Number(t.target) : money(t.target)) },
        { key: 'a', label: 'Actual', num: true, render: (t: any) => (t.actual === null ? <span className="xs muted">not attributable</span> : t.metric === 'new_accounts' ? Number(t.actual) : money(t.actual)) },
        { key: 'x', label: 'Attainment', num: true, render: (t: any) => pct(t.attainmentPct) }]} /></Card>
      <Card title="Territories" flush><DataTable rows={q.data.territories} empty="No territories" columns={[
        { key: 'n', label: 'Territory', render: (t: any) => <><strong>{t.name}</strong><div className="xs muted mono">{t.code}</div></> }, { key: 'c', label: 'Cities', render: (t: any) => <span className="xs">{t.cities.join(', ')}</span> },
        { key: 'o', label: 'Owner', render: (t: any) => t.owner ?? '—' }, { key: 'a', label: 'Accounts', num: true, render: (t: any) => t.accounts }]} /></Card>
      <p className="xs muted">{q.data.note}</p></div>}</Load>
    {dlg === 'target' && <FormDialog title="New target" onClose={() => setDlg('')} initial={{ metric: 'bookings' }} fields={[
      { name: 'name', label: 'Name', required: true }, { name: 'metric', label: 'Metric', type: 'select', half: true, options: [['bookings', 'Won deals value'], ['orders', 'Sales orders value'], ['new_accounts', 'New accounts'], ['gtv', 'Marketplace GTV'], ['click_revenue', 'Click revenue']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'amount', label: 'Target', type: 'number', required: true, half: true }, { name: 'period_start', label: 'From', type: 'date', required: true, half: true },
      { name: 'period_end', label: 'To', type: 'date', required: true, half: true }, { name: 'territory_id', label: 'Territory', type: 'select', options: (lk.data?.territories ?? []).map((t: any) => ({ value: t.id, label: t.name })) }]}
      onSubmit={(v) => sales.post('targets', v)} onDone={() => void q.refetch()} />}
    {dlg === 'territory' && <FormDialog title="New territory" onClose={() => setDlg('')} fields={[{ name: 'code', label: 'Code', required: true, half: true }, { name: 'name', label: 'Name', required: true, half: true }]}
      onSubmit={(v) => sales.post('targets', { ...v, kind: 'territory' })} onDone={() => void q.refetch()} />}</>;
}

export function Forecast() {
  const q = useS('forecast');
  return <>{ST('Forecast', 'Weighted pipeline by expected close month. This is a forecast, not actual revenue.')}
    <Load q={q}>{() => <div className="stack"><Alert tone="info">{q.data.label}. {q.data.method}</Alert>
      <Kpis items={[{ label: 'Commit (≥ 70%)', value: money(q.data.commit) }, { label: 'Past close date', value: `${q.data.pastCloseDate.count} · ${money(q.data.pastCloseDate.value)}`, tone: q.data.pastCloseDate.count ? 'alert' : undefined }]} />
      <Card flush><DataTable rows={q.data.months.map((m: any) => ({ ...m, id: m.month }))} empty="No open opportunities with a close date" columns={[
        { key: 'm', label: 'Month', render: (m: any) => fmtDate(m.month) }, { key: 'n', label: 'Opportunities', num: true, render: (m: any) => m.opportunities },
        { key: 'p', label: 'Pipeline', num: true, render: (m: any) => money(m.pipeline) }, { key: 'w', label: 'Weighted forecast', num: true, render: (m: any) => money(m.weighted) }]} /></Card></div>}</Load></>;
}

export function Analytics() {
  const [days, setDays] = useState('90');
  const q = useS('analytics', { days });
  return <>{ST('Sales & commerce analytics', 'Computed on the server from live records. Blank means there is no data yet — no estimate is shown.',
    <select className="field__input" aria-label="Period" value={days} onChange={(e) => setDays(e.target.value)}>{[['30', '30 days'], ['90', '90 days'], ['365', '12 months']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>)}
    <Load q={q}>{() => { const s = q.data.sales; const c = q.data.commerce; return <div className="stack">
      <Kpis items={[{ label: 'Leads', value: s.leads, hint: `${s.converted} converted` }, { label: 'Win rate', value: pct(s.winRatePct), hint: `${s.won} won · ${s.lost} lost` },
        { label: 'Average deal', value: money(s.avgDeal) }, { label: 'Sales cycle', value: s.avgCycleDays === null ? '—' : `${s.avgCycleDays} days` }, { label: 'Quote acceptance', value: pct(s.quoteAcceptancePct) }]} />
      <div className="grid grid--2">
        <Card title="Leads by source" flush><DataTable rows={s.bySource.map((r: any) => ({ ...r, id: r.source }))} empty="No leads" columns={[
          { key: 's', label: 'Source', render: (r: any) => humanize(r.source) }, { key: 'n', label: 'Leads', num: true, render: (r: any) => r.n }, { key: 'c', label: 'Converted', num: true, render: (r: any) => r.converted }]} /></Card>
        <Card title="Why deals were lost" flush><DataTable rows={s.lostReasons.map((r: any) => ({ ...r, id: r.lostReason }))} empty="No lost deals" columns={[
          { key: 'r', label: 'Reason', render: (r: any) => r.lostReason }, { key: 'n', label: 'Deals', num: true, render: (r: any) => r.n }]} /></Card></div>
      {c && <><Kpis items={[{ label: 'App orders', value: c.orders, hint: money(c.orderValue) }, { label: 'Average order', value: money(c.avgOrderValue) }, { label: 'Cancellation rate', value: pct(c.cancellationPct) },
        { label: 'Repeat buyers', value: pct(c.repeatBuyerPct), hint: `${c.buyers} buyers` }, { label: 'Returns', value: c.returns }]} />
        <Card title="Top stores by order value" flush><DataTable rows={c.topStores.map((r: any, i: number) => ({ ...r, id: String(i) }))} empty="No orders" columns={[
          { key: 's', label: 'Store', render: (r: any) => r.store }, { key: 'n', label: 'Orders', num: true, render: (r: any) => r.orders }, { key: 'v', label: 'Value', num: true, render: (r: any) => money(r.value) }]} /></Card></>}
      <Card title="B2B / assisted sales orders" flush><DataTable rows={q.data.b2b.byChannel.map((r: any) => ({ ...r, id: r.channel }))} empty="No sales orders" columns={[
        { key: 'c', label: 'Channel', render: (r: any) => humanize(r.channel) }, { key: 'n', label: 'Orders', num: true, render: (r: any) => r.orders }, { key: 'v', label: 'Value', num: true, render: (r: any) => money(r.value) }]} /></Card>
    </div>; }}</Load></>;
}

export function Risk() {
  const [st, setSt] = useState('open');
  const [page, setPage] = useState(1);
  const q = useS('risk', { status: st || undefined, page });
  const [dlg, setDlg] = useState<any>(null);
  const detect = useAction(() => sales.post('risk'), [SK], 'Checks run');
  return <>{ST('Commercial risk', 'Discount, coupon and refund abuse, fake orders, unusual cancellations, price or commission manipulation. A flag is a pattern to investigate — never a finding by itself.',
    <Button variant="outline" loading={detect.isPending} onClick={() => detect.mutate(undefined)}>Run checks</Button>)}
    <div className="toolbar"><select className="field__input" aria-label="Status" value={st} onChange={(e) => { setSt(e.target.value); setPage(1); }}><option value="">All</option>
      {['open', 'investigating', 'dismissed', 'confirmed', 'resolved'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></div>
    <Card flush><Load q={q}>{() => <><DataTable rows={q.data.results} onRow={(f: any) => setDlg(f)} empty="No flags" columns={[
      { key: 'k', label: 'Pattern', render: (f: any) => <><strong>{f.kindLabel}</strong><div className="xs muted">{f.subject}</div></> }, { key: 'd', label: 'Details', render: (f: any) => <span className="xs">{f.description}</span> },
      { key: 'v', label: 'Severity', render: (f: any) => <Status value={tone(f.severity)} label={f.severity} /> }, { key: 's', label: 'Status', render: (f: any) => humanize(f.status) },
      { key: 'a', label: 'Raised', render: (f: any) => fmtDateTime(f.at) }]} /><Pager page={q.data.page} hasNext={q.data.hasNext} count={q.data.count} onPage={setPage} /></>}</Load></Card>
    {dlg && <FormDialog title={`Review: ${dlg.kindLabel}`} onClose={() => setDlg(null)} initial={{ status: 'investigating' }}
      intro={<pre className="xs" style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(dlg.evidence, null, 2)}</pre>} fields={[
        { name: 'status', label: 'Outcome', type: 'select', options: ['investigating', 'dismissed', 'confirmed', 'resolved'].map((s) => ({ value: s, label: humanize(s) })) },
        { name: 'resolution', label: 'What was found', type: 'textarea' }]}
      onSubmit={(v) => sales.post(`risk/${dlg.id}`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Settings() {
  const q = useS('settings');
  const [dlg, setDlg] = useState('');
  return <>{ST('Pipeline & settings', 'Sales rules are data: approval thresholds, validity, stages and plans. Every change is recorded.',
    <><Button variant="outline" onClick={() => setDlg('stage')}>Add / edit stage</Button><Button variant="outline" onClick={() => setDlg('plan')}>Add / edit plan</Button><Button onClick={() => setDlg('policy')}>Edit rules</Button></>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Rules"><dl className="kv"><dt>Quote discount without approval</dt><dd>up to {q.data.policy.quoteDiscountAutoPct}%</dd><dt>Quote validity</dt><dd>{q.data.policy.quoteValidityDays} days</dd>
        <dt>Opportunity is stale after</dt><dd>{q.data.policy.staleOpportunityDays} days without a stage change</dd><dt>Lead response time</dt><dd>{q.data.policy.leadResponseHours} hours</dd></dl></Card>
      <Card title="Pipeline stages" flush><DataTable rows={q.data.stages} columns={[{ key: 's', label: 'Stage', render: (s: any) => <><strong>{s.name}</strong> <span className="xs muted mono">{s.key}</span></> },
        { key: 'o', label: 'Order', num: true, render: (s: any) => s.sequence }, { key: 'p', label: 'Probability', num: true, render: (s: any) => `${s.probability}%` },
        { key: 'w', label: 'Closes as', render: (s: any) => (s.won ? 'Won' : s.lost ? 'Lost' : '—') }, { key: 'a', label: 'Active', render: (s: any) => (s.active ? 'Yes' : 'No') }]} /></Card>
      <Card title="Subscription plans" flush><DataTable rows={q.data.plans} empty="No plans" columns={[{ key: 'n', label: 'Plan', render: (p: any) => <><strong>{p.name}</strong> <span className="xs muted mono">{p.code}</span></> },
        { key: 'k', label: 'Kind', render: (p: any) => humanize(p.kind) }, { key: 'p', label: 'Price', num: true, render: (p: any) => `${money(p.price)} / ${p.interval}` },
        { key: 't', label: 'Trial', render: (p: any) => `${p.trialDays} d` }, { key: 'v', label: 'Provider', render: (p: any) => p.provider }]} /></Card></div>}</Load>
    {dlg === 'policy' && q.data && <FormDialog title="Sales rules" onClose={() => setDlg('')} initial={{ quote_discount_auto_pct: q.data.policy.quoteDiscountAutoPct, quote_validity_days: q.data.policy.quoteValidityDays,
      stale_opportunity_days: q.data.policy.staleOpportunityDays, lead_response_hours: q.data.policy.leadResponseHours }} fields={[
      { name: 'quote_discount_auto_pct', label: 'Auto-approve quote discounts up to (%)', type: 'number', max: 50 }, { name: 'quote_validity_days', label: 'Quote validity (days)', type: 'number', half: true },
      { name: 'stale_opportunity_days', label: 'Stale after (days)', type: 'number', half: true }, { name: 'lead_response_hours', label: 'Lead response (hours)', type: 'number', half: true }]}
      onSubmit={(v) => sales.patch('settings', v)} onDone={() => void q.refetch()} />}
    {dlg === 'stage' && <FormDialog title="Pipeline stage" onClose={() => setDlg('')} initial={{ active: true }} fields={[
      { name: 'key', label: 'Key', required: true, half: true }, { name: 'name', label: 'Name', half: true }, { name: 'sequence', label: 'Order', type: 'number', half: true },
      { name: 'probability', label: 'Probability %', type: 'number', half: true }, { name: 'won', label: 'Closes as won', type: 'checkbox' }, { name: 'lost', label: 'Closes as lost', type: 'checkbox' },
      { name: 'active', label: 'Active', type: 'checkbox' }]} onSubmit={(v) => sales.patch('settings', { stage: v })} onDone={() => void q.refetch()} />}
    {dlg === 'plan' && <FormDialog title="Subscription plan" onClose={() => setDlg('')} initial={{ kind: 'membership', interval: 'monthly', provider: 'click', active: true }} fields={[
      { name: 'code', label: 'Code', required: true, half: true }, { name: 'name', label: 'Name', half: true },
      { name: 'kind', label: 'Kind', type: 'select', half: true, options: [['membership', 'Click membership'], ['business', 'Business'], ['partner', 'Partner'], ['service', 'Service'], ['recurring', 'Recurring delivery']].map(([v, l]) => ({ value: v!, label: l! })) },
      { name: 'price', label: 'Price (₹)', type: 'number', half: true }, { name: 'interval', label: 'Billing', type: 'select', half: true, options: ['monthly', 'quarterly', 'annual'].map((x) => ({ value: x, label: humanize(x) })) },
      { name: 'trial_days', label: 'Trial days', type: 'number', half: true }, { name: 'active', label: 'Active', type: 'checkbox' }]}
      onSubmit={(v) => sales.patch('settings', { plan: v })} onDone={() => void q.refetch()} />}</>;
}
