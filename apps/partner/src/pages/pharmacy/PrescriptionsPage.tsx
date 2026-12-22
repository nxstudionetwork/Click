import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { PharmacyRx, PharmacyRxQueue, RxReview } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { usePharmacyMutation, useRxQueue } from '../../features/pharmacy/queries';
import { api, http } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';

const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
const TONE: Record<string, string> = { under_review: 'urgent', clarification: 'info', verified: 'success', partial: 'success', used: 'muted',
  rejected: 'muted', expired: 'muted', cancelled: 'muted' };

async function openFile(r: PharmacyRx, toast: (m: string, t?: 'error') => void) {
  try {
    const blob = await http.blob!(r.fileUrl.replace(/^\/api\/v1/, ''));
    window.open(URL.createObjectURL(blob), '_blank', 'noopener');
  } catch {
    toast('Couldn’t open the prescription.', 'error');
  }
}

function Review({ rx, data, onClose }: { rx: PharmacyRx; data: PharmacyRxQueue; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const toast = useToast();
  const save = usePharmacyMutation((body: RxReview) => api.pharmacy.review(rx.id, body));
  const [f, setF] = useState<RxReview>({ outcome: 'verified', note: '', approvedProductIds: [], alternativeNote: '', validDays: data.defaultValidDays });
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const ids = f.approvedProductIds ?? [];
  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="rx-t" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <form className="dialog__body editor" noValidate onSubmit={(e) => {
        e.preventDefault(); setErrors({});
        save.mutate(f, { onSuccess: () => { toast('Review saved. The customer is notified.'); onClose(); },
          onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
      }}>
        <h2 id="rx-t">Review prescription <span className="mono">{rx.reference}</span></h2>
        <p className="small muted">{rx.customer} · uploaded {when(rx.uploadedAt)}{rx.note ? ` · “${rx.note}”` : ''}</p>
        <Button type="button" variant="outline" size="sm" onClick={() => void openFile(rx, toast)}><Icon name="eye" size={14} /> Open {rx.fileName}</Button>
        <fieldset className="field"><legend className="field__label">Your decision</legend>
          <div className="seg seg--wrap">
            {([['verified', 'Valid'], ['partial', 'Valid for some medicines'], ['clarification', 'Ask for more information'], ['rejected', 'Not valid']] as const).map(([k, l]) => (
              <button key={k} type="button" className={`seg__btn ${f.outcome === k ? 'is-active' : ''}`} aria-pressed={f.outcome === k}
                onClick={() => setF((x) => ({ ...x, outcome: k }))}>{l}</button>
            ))}
          </div></fieldset>
        {(f.outcome === 'verified' || f.outcome === 'partial') && (
          <>
            <fieldset className="field"><legend className="field__label">Medicines it covers{f.outcome === 'partial' ? '' : ' (optional)'}</legend>
              {data.rxProducts.length === 0 ? <p className="small muted">You don’t list prescription-only medicines yet.</p> : (
                <div className="rx-items">{data.rxProducts.map((p) => (
                  <label key={p.id} className="check"><input type="checkbox" checked={ids.includes(p.id)}
                    onChange={(e) => setF((x) => ({ ...x, approvedProductIds: e.target.checked ? [...ids, p.id] : ids.filter((i) => i !== p.id) }))} /> {p.name}{p.unit ? ` · ${p.unit}` : ''}</label>
                ))}</div>
              )}
              {errors.approvedProductIds && <span className="field__error">{errors.approvedProductIds}</span>}</fieldset>
            <label className="field"><span className="field__label">Valid for (days)</span>
              <input className="field__input" inputMode="numeric" value={String(f.validDays ?? '')} onChange={(e) => setF((x) => ({ ...x, validDays: Number(e.target.value) || undefined }))} />
              {errors.validDays && <span className="field__error">{errors.validDays}</span>}</label>
          </>
        )}
        <label className="field"><span className="field__label">{f.outcome === 'rejected' ? 'Why it isn’t valid' : f.outcome === 'clarification' ? 'What you need from the customer' : 'Note to the customer (optional)'}</span>
          <textarea className="field__input" rows={2} maxLength={500} value={f.note} onChange={(e) => setF((x) => ({ ...x, note: e.target.value }))} />
          {errors.note && <span className="field__error">{errors.note}</span>}</label>
        {f.outcome !== 'rejected' && (
          <label className="field"><span className="field__label">Suggest an alternative (optional; the customer decides)</span>
            <input className="field__input" maxLength={300} value={f.alternativeNote} onChange={(e) => setF((x) => ({ ...x, alternativeNote: e.target.value }))} /></label>
        )}
        <p className="small muted">Only your registered pharmacist should decide. The customer can order prescription-only medicines from you only after a valid decision.</p>
        <div className="dialog__actions">
          <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
          <Button type="submit" loading={save.isPending}>Save decision</Button>
        </div>
      </form>
    </dialog>
  );
}

/** Prescriptions customers uploaded to this pharmacy: review, ask for more information, or reject. */
export function PrescriptionsPage() {
  const [params, setParams] = useSearchParams();
  const view = params.get('view') ?? 'review';
  const [q, setQ] = useState('');
  const queue = useRxQueue(view, q);
  const toast = useToast();
  const [open, setOpen] = useState<PharmacyRx | null>(null);
  const d = queue.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Prescriptions</h1><p className="muted small">Customers upload prescriptions for your pharmacy. Your pharmacist reviews each one.</p></div>
        <div className="seg seg--wrap" role="tablist" aria-label="Prescription views">
          {(d?.views ?? []).map((v) => (
            <button key={v.key} type="button" role="tab" aria-selected={view === v.key && !q} className={`seg__btn ${view === v.key && !q ? 'is-active' : ''}`}
              onClick={() => { setQ(''); setParams({ view: v.key }); }}>{v.label} · {v.count}</button>
          ))}
        </div>
        <div className="search-row"><input className="field__input" type="search" placeholder="Search by reference or customer" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        {queue.isPending ? <Skeleton height={160} radius={20} /> : queue.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(queue.error)}</p><Button onClick={() => void queue.refetch()}>Try again</Button></div>
        ) : d!.results.length === 0 ? (
          <Empty icon="card" title={view === 'review' ? 'No prescriptions to review.' : 'Nothing here.'} message="New uploads appear here and on Home." />
        ) : (
          <ul className="work-list">
            {d!.results.map((r) => (
              <li key={r.id} className={`work work--${TONE[r.status] ?? 'info'}`}>
                <div className="work__head">
                  <span className="work__icon" aria-hidden="true"><Icon name="card" size={20} /></span>
                  <div className="work__title"><h3>{r.customer} · <span className="mono">{r.reference}</span></h3>
                    <p className="small muted">Uploaded {when(r.uploadedAt)}{r.note ? ` · “${r.note}”` : ''}</p></div>
                  <div className="work__meta"><span className={`tag tag--${TONE[r.status] ?? 'info'}`}>{r.statusLabel}</span></div>
                </div>
                {r.pharmacistNote && <p className="small">Your note: {r.pharmacistNote}</p>}
                {r.approvedItems.length > 0 && <p className="small">Covers: {r.approvedItems.map((i) => i.name).join(', ')}{r.validUntil ? ` · valid until ${new Date(r.validUntil).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}` : ''}</p>}
                {r.order && <p className="small muted">Used for order <span className="mono">{r.order.number}</span></p>}
                <div className="work__actions">
                  <Button size="sm" variant="outline" onClick={() => void openFile(r, toast)}><Icon name="eye" size={14} /> View</Button>
                  {r.canReview && <Button size="sm" onClick={() => setOpen(r)}>Review</Button>}
                </div>
              </li>
            ))}
          </ul>
        )}
        {open && d && <Review rx={open} data={d} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}
