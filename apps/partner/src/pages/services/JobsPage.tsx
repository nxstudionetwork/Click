import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { WorkAction, WorkItem } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { Empty } from '../../features/home/sections';
import { useServiceJob, useServiceJobs, useServicesMutation } from '../../features/services/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
const maps = (lat: number, lng: number) => `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useServiceJob(id);
  const toast = useToast();
  const act = useServicesMutation(({ action, ...body }: { action: string; amount?: string; note?: string; hours?: string }) => api.services.act(id, action, body));
  const ref = useRef<HTMLDialogElement>(null);
  const [quote, setQuote] = useState({ amount: '', note: '' });
  const [hours, setHours] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [confirm, setConfirm] = useState<WorkAction | null>(null);
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const d = q.data;

  const run = (a: WorkAction) => {
    setErrors({});
    const body = a.key === 'quote' ? { amount: quote.amount, note: quote.note } : a.key === 'complete' && d?.needs.hours ? { hours } : {};
    act.mutate({ action: a.key, ...body }, {
      onSuccess: (r) => { toast(a.key === 'accept' ? 'Job accepted' : `${a.label}: done`); setConfirm(null); setQuote({ amount: '', note: '' });
        if (r && typeof r === 'object' && 'declined' in r) onClose(); },
      onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); },
    });
  };
  const disabled = (a: WorkAction) => (a.key === 'quote' && !quote.amount) || (a.key === 'complete' && !!d?.needs.hours && !hours);

  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="sj-t" onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => { if (e.target === ref.current) onClose(); }}>
      <div className="dialog__body">
        {q.isPending || !d ? <Skeleton height={260} radius={16} /> : (
          <>
            <div className="spread"><h2 id="sj-t">{d.job.name}</h2><span className={`tag tag--${d.item.tone}`}>{d.item.statusLabel}</span></div>
            <p className="small muted"><span className="mono">{d.number}</span> · {d.job.category} · {d.job.pricingLabel}
              {d.scheduledStart ? ` · ${when(d.scheduledStart)}` : ' · As soon as possible'}</p>
            <dl className="ledger">
              <div><dt>Customer</dt><dd>{d.customer.name}{d.customer.phone && <> · <a href={`tel:${d.customer.phone.replace(/\s/g, '')}`}>{d.customer.phone}</a></>}</dd></div>
              <div><dt>Address</dt><dd>{d.address.line || d.address.area || 'Shown once you accept'}{d.address.line && <> · <a href={maps(d.address.lat, d.address.lng)} target="_blank" rel="noreferrer">Navigate</a></>}</dd></div>
              {d.description && <div><dt>Work needed</dt><dd>“{d.description}”</dd></div>}
              <div><dt>Price</dt><dd>{d.pricing.agreed ? formatMoney(d.pricing.agreed, true) : d.pricing.unitPrice ? `${formatMoney(d.pricing.unitPrice)}${d.job.pricing === 'hourly' ? `/hr · ${d.pricing.hours ?? d.job.minHours} h booked` : ' starting'}` : 'After inspection'}
                {d.pricing.inspectionFee ? ` · inspection ${formatMoney(d.pricing.inspectionFee)}` : ''}</dd></div>
              {d.pricing.total && <div><dt>Final total</dt><dd>{formatMoney(d.pricing.total, true)}{d.pricing.paymentMethod ? ` · ${d.pricing.paymentMethod === 'cash' ? 'Cash' : 'Paid on Click'}` : ''}</dd></div>}
            </dl>
            {d.job.excludes.length > 0 && <p className="small muted">Not included: {d.job.excludes.join(', ')}</p>}
            {d.quotes.length > 0 && (
              <ul className="txn">{d.quotes.map((x, i) => (
                <li key={i}><span><strong>Quote {formatMoney(x.amount)}</strong><span className="small muted"> · {x.note || '—'} · {when(x.at)}</span></span><span className="small">{x.statusLabel}</span></li>))}</ul>
            )}
            {d.needs.quote && (
              <div className="editor__grid">
                <label className="field"><span className="field__label">Quote total (₹, before tax)</span>
                  <input className="field__input" inputMode="decimal" value={quote.amount} onChange={(e) => setQuote((x) => ({ ...x, amount: e.target.value }))} />
                  {errors.amount && <span className="field__error">{errors.amount}</span>}</label>
                <label className="field"><span className="field__label">What it covers</span>
                  <input className="field__input" maxLength={500} placeholder="e.g. Replace tap and 1 m pipe" value={quote.note} onChange={(e) => setQuote((x) => ({ ...x, note: e.target.value }))} /></label>
              </div>
            )}
            {d.needs.hours && (
              <label className="field"><span className="field__label">Hours worked (billed in half hours, never above the {d.pricing.hours ?? d.job.minHours} h booked)</span>
                <input className="field__input" inputMode="decimal" value={hours} onChange={(e) => setHours(e.target.value)} />
                {errors.hours && <span className="field__error">{errors.hours}</span>}</label>
            )}
            <div className="work__actions">
              {d.item.actions.map((a) => (
                <Button key={a.key} size="sm" variant={a.style === 'danger' ? 'danger' : a.style === 'primary' ? 'primary' : 'outline'}
                  disabled={disabled(a)} loading={act.isPending && act.variables?.action === a.key}
                  onClick={() => (a.key === 'cash_received' ? setConfirm(a) : run(a))}>{a.label}</Button>
              ))}
            </div>
            {d.timeline.length > 0 && (
              <details className="faq"><summary className="small"><strong>Timeline</strong></summary>
                <ol className="help">{d.timeline.map((t, i) => <li key={i} className="small">{when(t.at)} · {t.note || t.to.replace('_', ' ')}</li>)}</ol></details>
            )}
            <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Close</button></div>
            <ConfirmDialog open={!!confirm} title="Cash received?" message={confirm?.confirm ?? ''} confirmLabel="Yes, received" pending={act.isPending}
              error={act.error ? apiMessage(act.error) : null} onClose={() => setConfirm(null)} onConfirm={() => confirm && run(confirm)} />
          </>
        )}
      </div>
    </dialog>
  );
}

function Row({ item, onOpen }: { item: WorkItem; onOpen: () => void }) {
  return (
    <li className={`work work--${item.tone}`}>
      <button type="button" className="res-row" onClick={onOpen} aria-label={`${item.title}, ${item.statusLabel}. Open`}>
        <span className="res-row__main"><strong>{item.title}</strong><span className="small muted">{item.subtitle}</span>
          {item.fields.find((f) => f.label === 'Work') && <span className="small">{item.fields.find((f) => f.label === 'Work')!.value}</span>}</span>
        <span className="res-row__side"><span className={`tag tag--${item.tone}`}>{item.statusLabel}</span>
          {item.amount && <strong>{formatMoney(item.amount)}</strong>}<span className="small muted mono">{item.ref}</span></span>
      </button>
    </li>
  );
}

/** Job requests, the jobs you're on and history; open a job for the address, quote, hours and payment. */
export function ServiceJobsPage() {
  const [params, setParams] = useSearchParams();
  const view = params.get('view') ?? 'requests';
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const res = useServiceJobs({ view, q, page });
  const data = res.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Jobs</h1><p className="muted small">Requests arrive while you’re available and within your hours.</p></div>
        {data && !data.available && view === 'requests' && <div className="notice notice--warning" role="status"><Icon name="clock" size={18} /><span>You’re unavailable. Go available from Home for instant jobs.</span></div>}
        <div className="seg" role="tablist" aria-label="Job views">
          {(data?.views ?? []).map((v) => <button key={v.key} type="button" role="tab" aria-selected={view === v.key} className={`seg__btn ${view === v.key ? 'is-active' : ''}`}
            onClick={() => { setPage(1); setQ(''); setParams({ view: v.key }); }}>{v.label} · {v.count}</button>)}
        </div>
        {view === 'history' && <div className="search-row"><input className="field__input" type="search" placeholder="Search by number or service" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>}
        {res.isPending ? <Skeleton height={160} radius={20} /> : res.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(res.error)}</p><Button onClick={() => void res.refetch()}>Try again</Button></div>
        ) : data!.results.length === 0 ? <Empty icon="wrench" title={view === 'requests' ? 'No job requests right now.' : view === 'active' ? 'No jobs in progress.' : 'No past jobs yet.'} />
          : <ul className="work-list">{data!.results.map((i) => <Row key={i.id} item={i} onOpen={() => setOpen(i.id)} />)}</ul>}
        {data && (page > 1 || data.hasMore) && (
          <div className="pager"><Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Newer</Button>
            <span className="small muted">Page {page}</span><Button size="sm" variant="outline" disabled={!data.hasMore} onClick={() => setPage((p) => p + 1)}>Older</Button></div>
        )}
        {open && <Detail id={open} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}
