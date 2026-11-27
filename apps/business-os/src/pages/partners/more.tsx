/* eslint-disable @typescript-eslint/no-explicit-any */
/** Partners & Suppliers: onboarding, compliance, lifecycle, performance, cases, terms, risk & flags, analytics, settings. */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button } from '@click/ui';
import { partnersOs } from '../../lib/api';
import { fmtDate, fmtDateTime, humanize } from '../../lib/format';
import { DataTable, FormDialog } from '../../components/forms';
import { Kpis, money, useAction } from '../../components/ModuleShell';
import { Alert, Card, Status, Tabs } from '../../components/ui';
import { Load, RK, RT, Relationship360, Risk, tone, useR } from './index';

function useOpen() {
  const [params, setParams] = useSearchParams();
  const open = params.get('open');
  return { open, show: (id: string) => setParams({ open: id }), close: () => setParams({}) };
}

export function Onboarding() {
  const q = useR('lists/onboarding');
  const o = useOpen();
  return <>{RT('Applications & onboarding', 'An application never activates a partner or supplier by itself: checklist, verification and documents first, then someone else approves.')}
    <Load q={q}>{() => <div className="stack">
      <Card title="Applications" flush><DataTable rows={q.data.applications} onRow={(r: any) => o.show(r.id)} empty="No open applications" columns={[
        { key: 'o', label: 'Organization', render: (r: any) => <><strong>{r.organization}</strong><div className="xs muted">{r.kindLabel}</div></> },
        { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={r.statusLabel} /> }]} /></Card>
      <Card title="Onboarding cases" flush><DataTable rows={q.data.results.map((c: any) => ({ ...c, id: c.number }))} onRow={(c: any) => o.show(c.relationshipId)} empty="No onboarding in progress" columns={[
        { key: 'o', label: 'Organization', render: (c: any) => <><strong>{c.organization}</strong><div className="xs muted mono">{c.number} · {c.kind}</div></> },
        { key: 'p', label: 'Checklist', render: (c: any) => `${c.done} / ${c.total}` },
        { key: 'g', label: 'Still needed', render: (c: any) => <span className="xs">{[...c.readiness.openItems, ...c.readiness.checks.map(humanize), ...c.readiness.documents.map(humanize)].slice(0, 4).join(', ') || 'Ready to submit'}</span> },
        { key: 's', label: 'Status', render: (c: any) => <Status value={tone(c.status)} label={humanize(c.status)} /> }]} /></Card></div>}</Load>
    {o.open && <Relationship360 id={o.open} onClose={o.close} />}</>;
}

export function Compliance() {
  const q = useR('lists/compliance');
  const o = useOpen();
  return <>{RT('Documents & expiry', 'Licences, certificates, insurance and tax documents from the central store, with expiry alerts at 90 / 60 / 30 / 7 days. Not every document expires.')}
    <Load q={q}>{() => { const rows = q.data.results; return <div className="stack">
      <Kpis items={[{ label: 'Expired', value: rows.filter((r: any) => r.daysLeft < 0).length, tone: rows.some((r: any) => r.daysLeft < 0) ? 'alert' : undefined },
        { label: '≤ 7 days', value: rows.filter((r: any) => r.daysLeft >= 0 && r.daysLeft <= 7).length }, { label: '≤ 30 days', value: rows.filter((r: any) => r.daysLeft >= 0 && r.daysLeft <= 30).length },
        { label: '≤ 90 days', value: rows.filter((r: any) => r.daysLeft >= 0).length }]} />
      <Card flush><DataTable rows={rows} onRow={(r: any) => o.show(r.relationshipId)} empty="Nothing expiring in the next 90 days" columns={[
        { key: 'o', label: 'Organization', render: (r: any) => r.organization }, { key: 't', label: 'Document', render: (r: any) => <>{humanize(r.type)}<div className="xs muted mono">{r.number}</div></> },
        { key: 'e', label: 'Expires', render: (r: any) => <span style={{ color: r.daysLeft < 0 ? 'var(--c-danger)' : r.daysLeft <= 30 ? 'var(--c-warning)' : undefined }}>{fmtDate(r.expires)} ({r.daysLeft} d)</span> },
        { key: 'b', label: 'Bucket', render: (r: any) => r.bucket }]} /></Card>
      {q.data.missing?.length > 0 && <Card title="Active relationships missing a required document" flush><DataTable rows={q.data.missing} onRow={(r: any) => o.show(r.id)} columns={[
        { key: 'o', label: 'Organization', render: (r: any) => <><strong>{r.name}</strong><div className="xs muted mono">{r.relationship}</div></> },
        { key: 'm', label: 'Missing', render: (r: any) => <span className="xs">{r.missing.map(humanize).join(', ')}</span> }]} /></Card>}</div>; }}</Load>
    {o.open && <Relationship360 id={o.open} onClose={o.close} />}</>;
}

export function Lifecycle() {
  const q = useR('lists/lifecycle');
  const o = useOpen();
  return <>{RT('Suspensions & changes', 'Activation, suspension, restriction, investigation, reinstatement, termination and expansion — requested, approved by someone else, applied and kept.')}
    <Load q={q}>{() => <div className="stack">
      <Card flush><DataTable rows={q.data.results} onRow={(a: any) => o.show(a.relationshipId)} empty="No changes yet" columns={[
        { key: 'o', label: 'Organization', render: (a: any) => <><strong>{a.organization}</strong><div className="xs muted">{a.action}</div></> },
        { key: 'r', label: 'Reason', render: (a: any) => <span className="small">{a.reason}</span> }, { key: 'e', label: 'Effective', render: (a: any) => fmtDate(a.effective) },
        { key: 'b', label: 'Requested', render: (a: any) => <span className="xs">{a.by} · {fmtDateTime(a.at)}</span> },
        { key: 's', label: 'Status', render: (a: any) => <Status value={tone(a.status)} label={humanize(a.status)} /> }]} /></Card>
      {q.data.offboarding.length > 0 && <Card title="Offboarding" flush><DataTable rows={q.data.offboarding} columns={[{ key: 'o', label: 'Organization', render: (x: any) => x.organization },
        { key: 'p', label: 'Progress', render: (x: any) => `${x.checklist.filter((c: any) => c.done).length} / ${x.checklist.length}` }, { key: 's', label: 'Status', render: (x: any) => humanize(x.status) }]} /></Card>}
    </div>}</Load>
    {o.open && <Relationship360 id={o.open} onClose={o.close} />}</>;
}

export function Performance() {
  const q = useR('lists/performance');
  const o = useOpen();
  const [side, setSide] = useState<'partner' | 'supplier' | 'carrier'>('supplier');
  return <>{RT('Scorecards & SLAs', 'Configurable weights; every score comes from recorded data (orders, receipts, tracking, documents). Blank = no data yet — never guessed.')}
    <Tabs value={side} onChange={setSide} items={[{ value: 'supplier', label: 'Suppliers' }, { value: 'partner', label: 'Partners' }, { value: 'carrier', label: 'Carriers' }]} />
    <Load q={q}>{() => { const rows = q.data.results.filter((r: any) => r.side === side); const w = q.data.weights[side] ?? {}; return <div className="stack">
      <p className="xs muted">Weights: {Object.entries(w).map(([k, v]) => `${humanize(k)} ${v}%`).join(' · ')}</p>
      <Card flush><DataTable rows={rows} onRow={(r: any) => o.show(r.id)} empty="No active relationships" columns={[
        { key: 'o', label: 'Organization', render: (r: any) => <><strong>{r.organization}</strong><div className="xs muted">{r.kind}</div></> },
        { key: 'v', label: 'Overall', num: true, render: (r: any) => (r.overall ?? '—') },
        ...Object.keys(w).map((k) => ({ key: k, label: humanize(k), num: true, render: (r: any) => (r.scores?.[k] ?? '—') })),
        { key: 'b', label: 'SLA breaches', num: true, render: (r: any) => r.breaches }, { key: 'a', label: 'Scored', render: (r: any) => <span className="xs">{r.at ? fmtDate(r.at) : 'not yet'}</span> }]} /></Card></div>; }}</Load>
    {o.open && <Relationship360 id={o.open} onClose={o.close} />}</>;
}

export function Cases() {
  const q = useR('lists/cases');
  const [sel, setSel] = useState<any>(null);
  const flow = ['open', 'investigating', 'action', 'verifying', 'closed'];
  const need: Record<string, string> = { investigating: 'investigation', action: 'root_cause', verifying: 'action', closed: 'verification' };
  return <>{RT('Corrective actions & disputes', 'Issue → investigation → root cause → action → verification → closure, with evidence. Disputes keep evidence and communications; Finance owns money effects.')}
    <Load q={q}>{() => <div className="stack">
      <Card title="Corrective actions" flush><DataTable rows={q.data.capa} empty="None" columns={[
        { key: 'n', label: 'CAPA', render: (c: any) => <><span className="mono xs">{c.number}</span><div className="small">{c.organization}</div></> }, { key: 'i', label: 'Issue', render: (c: any) => <span className="small">{c.issue}</span> },
        { key: 'o', label: 'Owner / due', render: (c: any) => <span className="xs">{c.owner} {fmtDate(c.due)}</span> }, { key: 's', label: 'Status', render: (c: any) => humanize(c.status) },
        { key: 'a', label: '', render: (c: any) => c.status !== 'closed' && <Button size="sm" variant="ghost" onClick={() => setSel({ kind: 'capa', c, next: flow[flow.indexOf(c.status) + 1] })}>Next step</Button> }]} /></Card>
      <Card title="Disputes" flush><DataTable rows={q.data.disputes} empty="None" columns={[
        { key: 'n', label: 'Dispute', render: (x: any) => <><span className="mono xs">{x.number}</span><div className="small">{x.organization}</div></> }, { key: 'p', label: 'Between', render: (x: any) => x.parties },
        { key: 'i', label: 'Issue', render: (x: any) => <span className="small">{x.issue}</span> }, { key: 'a', label: 'Amount', num: true, render: (x: any) => money(x.amount) },
        { key: 's', label: 'Status', render: (x: any) => humanize(x.status) },
        { key: 'x', label: '', render: (x: any) => !['resolved', 'closed'].includes(x.status) && <Button size="sm" variant="ghost" onClick={() => setSel({ kind: 'dispute', x })}>Update</Button> }]} /></Card></div>}</Load>
    {sel?.kind === 'capa' && <FormDialog title={`${sel.c.number} → ${humanize(sel.next)}`} onClose={() => setSel(null)}
      intro={sel.next === 'closed' ? <p className="small muted">Someone other than the action owner verifies and closes it.</p> : undefined}
      fields={[{ name: need[sel.next] ?? 'note', label: humanize(need[sel.next] ?? 'note'), type: 'textarea', required: true }]}
      onSubmit={(v) => partnersOs.post(`records/capa/${sel.c.id}`, { ...v, status: sel.next })} onDone={() => void q.refetch()} />}
    {sel?.kind === 'dispute' && <FormDialog title={`Update ${sel.x.number}`} onClose={() => setSel(null)}
      fields={[{ name: 'message', label: 'Communication', type: 'textarea' }, { name: 'evidence', label: 'Evidence reference' },
        { name: 'status', label: 'Status', type: 'select', options: ['investigating', 'proposed', 'resolved', 'closed'].map((s) => ({ value: s, label: humanize(s) })) },
        { name: 'resolution', label: 'Resolution', type: 'textarea' }, { name: 'financial_impact', label: 'Financial impact (Finance acts on it)', type: 'number' }]}
      onSubmit={(v) => partnersOs.post(`records/disputes/${sel.x.id}`, v)} onDone={() => void q.refetch()} />}</>;
}

export function Terms() {
  const q = useR('lists/terms');
  const o = useOpen();
  return <>{RT('Supplier terms', 'Payment, credit, lead time, MOQ, delivery, discounts and rebates — approved before Procurement and Finance use them.')}
    <Load q={q}>{() => <Card flush><DataTable rows={q.data.results} onRow={(t: any) => o.show(t.relationshipId)} empty="No supplier terms yet" columns={[
      { key: 'o', label: 'Supplier', render: (t: any) => t.organization }, { key: 'p', label: 'Payment', render: (t: any) => `${t.paymentTermsDays} days` },
      { key: 'l', label: 'Lead time', render: (t: any) => (t.leadTimeDays ? `${t.leadTimeDays} d` : '—') }, { key: 'm', label: 'MOQ', render: (t: any) => t.moq || '—' },
      { key: 'v', label: 'From', render: (t: any) => fmtDate(t.validFrom) }, { key: 's', label: 'Status', render: (t: any) => <Status value={tone(t.status)} label={humanize(t.status)} /> }]} /></Card>}</Load>
    {o.open && <Relationship360 id={o.open} onClose={o.close} />}</>;
}

export function RiskFlags() {
  const q = useR('lists/flags');
  const run = useAction(() => partnersOs.post('lists/flags'), [RK], 'Checks run');
  const [sel, setSel] = useState<any>(null);
  const o = useOpen();
  return <>{RT('Risk & anomaly flags', 'Duplicate organizations or bank accounts, unusual commission or price changes, order spikes, cancellations, repeated complaints. Flags start an investigation — they never declare fraud.',
    <Button variant="outline" loading={run.isPending} onClick={() => run.mutate(undefined)}>Run checks</Button>)}
    <Load q={q}>{() => <div className="stack">
      <Card title="Anomaly flags" flush><DataTable rows={q.data.results} empty="No flags" columns={[
        { key: 'k', label: 'Flag', render: (f: any) => <><Risk level={f.severity} /> <strong className="small">{humanize(f.kind)}</strong></> },
        { key: 'd', label: 'Detail', render: (f: any) => <span className="small">{f.description}{f.resolution ? <div className="xs">Outcome: {f.resolution}</div> : null}</span> },
        { key: 's', label: 'Status', render: (f: any) => humanize(f.status) },
        { key: 'a', label: '', render: (f: any) => ['open', 'investigating'].includes(f.status) && <Button size="sm" variant="ghost" onClick={() => setSel(f)}>Review</Button> }]} /></Card>
      <Card title="High-risk relationships" flush><DataTable rows={q.data.highRisk} onRow={(r: any) => o.show(r.id)} empty="None" columns={[
        { key: 'o', label: 'Organization', render: (r: any) => <><strong>{r.organization}</strong><div className="xs muted">{r.kindLabel}</div></> }, { key: 'k', label: 'Risk', render: (r: any) => <Risk level={r.riskLevel} /> },
        { key: 's', label: 'Status', render: (r: any) => <Status value={tone(r.status)} label={r.statusLabel} /> }]} /></Card></div>}</Load>
    {sel && <FormDialog title={`Review: ${humanize(sel.kind)}`} onClose={() => setSel(null)} initial={{ status: 'investigating' }}
      fields={[{ name: 'status', label: 'Outcome', type: 'select', options: [['investigating', 'Investigating'], ['resolved', 'Resolved — action taken'], ['dismissed', 'Dismissed — explained']].map(([v, l]) => ({ value: v!, label: l! })) },
        { name: 'resolution', label: 'What was found', type: 'textarea' }]} onSubmit={(v) => partnersOs.post(`records/flags/${sel.id}`, v)} onDone={() => void q.refetch()} />}
    {o.open && <Relationship360 id={o.open} onClose={o.close} />}</>;
}

export function Analytics() {
  const q = useR('lists/analytics');
  return <>{RT('Analytics & concentration', 'Relationship mix, activation, risk and dependency — for business-continuity planning.')}
    <Load q={q}>{() => { const d = q.data; return <div className="stack stack--lg">
      <Kpis items={[{ label: 'New relationships (90 d)', value: d.activation.applied90d }, { label: 'Activated (90 d)', value: d.activation.activated90d },
        { label: 'Documents expiring ≤30 d', value: d.expiringDocuments, tone: d.expiringDocuments ? 'alert' : undefined }]} />
      <Card title="Dependency" flush><DataTable rows={d.concentration.map((c: any, i: number) => ({ ...c, id: String(i) }))} empty="No data yet" columns={[
        { key: 'a', label: 'Area', render: (c: any) => c.area }, { key: 't', label: 'Largest party', render: (c: any) => c.top },
        { key: 's', label: 'Share', num: true, render: (c: any) => <strong style={{ color: c.sharePct >= 60 ? 'var(--c-danger)' : undefined }}>{c.sharePct}%</strong> },
        { key: 'p', label: 'Parties', num: true, render: (c: any) => c.parties }]} /></Card>
      <div className="grid grid--2">
        <Card title="By type & status" flush><DataTable rows={d.byKindStatus.map((r: any, i: number) => ({ ...r, id: String(i) }))} columns={[{ key: 'k', label: 'Type', render: (r: any) => humanize(r.kind) },
          { key: 's', label: 'Status', render: (r: any) => humanize(r.status) }, { key: 'n', label: 'Count', num: true, render: (r: any) => r.n }]} /></Card>
        <Card title="Risk" flush><DataTable rows={d.risk.map((r: any) => ({ ...r, id: r.riskLevel }))} columns={[{ key: 'r', label: 'Risk', render: (r: any) => <Risk level={r.riskLevel} /> },
          { key: 'n', label: 'Relationships', num: true, render: (r: any) => r.n }]} /></Card></div></div>; }}</Load></>;
}

export function Settings() {
  const q = useR('settings');
  const link = useAction(() => partnersOs.post('organizations', { linkExisting: true }), [RK], 'Existing partners, suppliers and carriers linked');
  const [tab, setTab] = useState<'templates' | 'rules' | 'scorecards'>('templates');
  const [dlg, setDlg] = useState('');
  return <>{RT('Templates & rules', 'Onboarding checklists, compliance requirements (by type, country, category and risk) and scorecard weights. Business configuration — review with legal / compliance.',
    <Button variant="outline" loading={link.isPending} onClick={() => link.mutate(undefined)}>Link existing records</Button>)}
    <Tabs value={tab} onChange={setTab} items={[{ value: 'templates', label: 'Onboarding templates' }, { value: 'rules', label: 'Compliance rules' }, { value: 'scorecards', label: 'Scorecard weights' }]} />
    <Load q={q}>{() => { const d = q.data; return <>
      {tab === 'templates' && <div className="stack">{d.templates.map((t: any) => <Card key={t.id} title={`${t.name} (${t.code})`}><p className="xs muted">For: {t.appliesTo.map(humanize).join(', ')}</p>
        <ul className="small">{t.items.map((i: any) => <li key={i.key}><span className="xs muted">{i.section} · </span>{i.label}{i.required ? '' : ' (optional)'}</li>)}</ul></Card>)}</div>}
      {tab === 'rules' && <Card title="Compliance rules" actions={<Button size="sm" onClick={() => setDlg('rule')}>Add rule</Button>} flush><DataTable rows={d.rules} columns={[
        { key: 'n', label: 'Rule', render: (r: any) => <>{r.name}<div className="xs muted">{r.note}</div></> }, { key: 'k', label: 'Applies to', render: (r: any) => <span className="xs">{r.kinds.map(humanize).join(', ') || 'All'}{r.country ? ` · ${r.country}` : ''}{r.minRisk ? ` · risk ≥ ${r.minRisk}` : ''}</span> },
        { key: 'c', label: 'Checks', render: (r: any) => <span className="xs">{r.checks.map(humanize).join(', ')}</span> }, { key: 'd', label: 'Documents', render: (r: any) => <span className="xs">{r.documents.map(humanize).join(', ') || '—'}</span> }]} /></Card>}
      {tab === 'scorecards' && <div className="grid grid--3">{Object.entries(d.scorecards).map(([side, w]: any) => <Card key={side} title={humanize(side)} actions={<Button size="sm" variant="ghost" onClick={() => setDlg(side)}>Edit</Button>}>
        <dl className="kv">{Object.entries(w).map(([k, v]: any) => <div key={k} style={{ display: 'contents' }}><dt>{humanize(k)}</dt><dd>{v}%</dd></div>)}</dl></Card>)}</div>}
      {dlg === 'rule' && <FormDialog title="Compliance rule" onClose={() => setDlg('')}
        fields={[{ name: 'name', label: 'Name', required: true }, { name: 'country', label: 'Country (ISO, blank = any)', half: true }, { name: 'category', label: 'Category contains', half: true },
          { name: 'min_risk', label: 'Only at risk ≥', type: 'select', options: ['medium', 'high', 'critical'].map((x) => ({ value: x, label: humanize(x) })) },
          { name: 'checks', label: 'Required checks', type: 'multiselect', options: ['business_identity', 'legal_entity', 'address', 'tax_registration', 'bank_account', 'licence', 'certification', 'insurance',
            'authorized_representative', 'beneficial_ownership'].map((x) => ({ value: x, label: humanize(x) })) }, { name: 'note', label: 'Legal basis / note' }]}
        onSubmit={(v) => partnersOs.post('settings', { ...v, kind: 'rule' })} onDone={() => void q.refetch()} />}
      {['partner', 'supplier', 'carrier'].includes(dlg) && <FormDialog title={`${humanize(dlg)} scorecard weights (total 100)`} onClose={() => setDlg('')} initial={d.scorecards[dlg]}
        fields={Object.keys(d.scorecards[dlg]).map((k) => ({ name: k, label: humanize(k), type: 'number' as const, half: true }))}
        onSubmit={(v: any) => partnersOs.post('settings', { kind: 'scorecard', side: dlg, weights: Object.fromEntries(Object.keys(d.scorecards[dlg]).map((k, i) => [k, Object.values(v)[i]])) })}
        onDone={() => void q.refetch()} />}</>; }}</Load>
    {Boolean(link.data) && <Alert tone="success">Linked {(link.data as any).linked} records.</Alert>}</>;
}
