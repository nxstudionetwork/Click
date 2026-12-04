import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { WorkAction, WorkItem } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { Empty } from '../../features/home/sections';
import { useDeliveries, useDelivery, useDeliveryAction } from '../../features/parcel/queries';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

const PIN_ACTIONS = new Set(['pickup', 'deliver']);
const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
const maps = (lat: number, lng: number) => `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useDelivery(id);
  const act = useDeliveryAction();
  const toast = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const [pin, setPin] = useState('');
  const [pinError, setPinError] = useState('');
  const [confirm, setConfirm] = useState<WorkAction | null>(null);
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const d = q.data;

  const run = (a: WorkAction, reason?: string) => {
    setPinError('');
    act.mutate({ id, action: a.key, code: PIN_ACTIONS.has(a.key) ? pin : undefined, reason }, {
      onSuccess: (r) => {
        toast(a.key === 'accept' ? 'Delivery accepted' : a.key === 'decline' ? 'Request declined' : `${a.label}: done`);
        setPin(''); setConfirm(null);
        if ('declined' in r) onClose();
      },
      onError: (e) => { const f = fieldErrors(e); setPinError(f.code ?? (PIN_ACTIONS.has(a.key) ? apiMessage(e) : '')); toast(apiMessage(e), 'error'); },
    });
  };
  const pinAction = d?.item.actions.find((a) => PIN_ACTIONS.has(a.key));

  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="dl-t" onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => { if (e.target === ref.current) onClose(); }}>
      <div className="dialog__body">
        {q.isPending || !d ? <Skeleton height={260} radius={16} /> : (
          <>
            <div className="spread"><h2 id="dl-t">{d.pickup.label} → {d.drop.label}</h2><span className={`tag tag--${d.item.tone}`}>{d.item.statusLabel}</span></div>
            <p className="small muted"><span className="mono">{d.number}</span> · {d.service} · {d.vehicle} · {d.trip.distanceKm} km · about {d.trip.durationMinutes} min
              {d.trip.deliverBy ? ` · deliver by ${when(d.trip.deliverBy)}` : ''}</p>
            {d.payment.cashToCollect && <p className="ticket__instr"><Icon name="wallet" size={16} /> Collect {formatMoney(d.payment.cashToCollect, true)} in cash at pickup.</p>}

            <ol className="pstops">
              <li><strong>Pickup · {d.pickup.label}</strong>
                <span className="small">{d.pickup.address}</span>
                {d.pickup.name && <span className="small">{d.pickup.name} · <a href={`tel:${d.pickup.phone.replace(/\s/g, '')}`}>{d.pickup.phone}</a></span>}
                {!d.pickup.name && <span className="small muted">Contact shown once you accept.</span>}
                {d.pickup.instructions && <span className="small muted">“{d.pickup.instructions}”</span>}
                <a className="small" href={maps(d.pickup.lat, d.pickup.lng)} target="_blank" rel="noreferrer">Navigate <span className="visually-hidden">(opens maps)</span></a></li>
              {d.stops.map((s) => (
                <li key={s.position} className={s.done ? 'is-done' : ''}><strong>Stop {s.position} · {s.label}{s.done ? ' · done' : ''}</strong>
                  <span className="small">{s.address}</span>{s.name && <span className="small">{s.name} · {s.phone}</span>}</li>
              ))}
              <li><strong>Drop · {d.drop.label}</strong>
                <span className="small">{d.drop.address}</span>
                {d.drop.name && <span className="small">{d.drop.name} · <a href={`tel:${d.drop.phone.replace(/\s/g, '')}`}>{d.drop.phone}</a>{d.drop.altPhone ? ` · ${d.drop.altPhone}` : ''}</span>}
                {d.drop.instructions && <span className="small muted">“{d.drop.instructions}”</span>}
                <a className="small" href={maps(d.drop.lat, d.drop.lng)} target="_blank" rel="noreferrer">Navigate <span className="visually-hidden">(opens maps)</span></a></li>
            </ol>

            <dl className="ledger">
              <div><dt>Package</dt><dd>{d.package.category} · {d.package.size} · {d.package.weightKg} kg{d.package.dimensions ? ` · ${d.package.dimensions}` : ''}</dd></div>
              {d.package.declaredValue && <div><dt>Declared value</dt><dd>{formatMoney(d.package.declaredValue)}</dd></div>}
              {d.package.notes && <div><dt>Notes</dt><dd>{d.package.notes}</dd></div>}
              <div><dt>Delivery value</dt><dd>{formatMoney(d.payment.total, true)} · {d.payment.method === 'cash' ? 'Cash at pickup' : 'Paid on Click'}</dd></div>
            </dl>

            {pinAction && (
              <label className="field pin-field">
                <span className="field__label">{pinAction.key === 'pickup' ? 'Sender’s 4-digit pickup PIN' : 'Recipient’s 4-digit delivery PIN'}</span>
                <input className="field__input pin-input" inputMode="numeric" autoComplete="one-time-code" maxLength={4} value={pin}
                  onChange={(e) => setPin(e.target.value.replace(/\D/g, '').slice(0, 4))} aria-invalid={!!pinError} />
                {pinError && <span className="field__error">{pinError}</span>}
                <span className="small muted">Ask for the PIN in person. It proves the handover to the customer.</span>
              </label>
            )}
            <div className="work__actions">
              {d.item.actions.map((a) => (
                <Button key={a.key} size="sm" variant={a.style === 'danger' ? 'danger' : a.style === 'primary' ? 'primary' : 'outline'}
                  disabled={PIN_ACTIONS.has(a.key) && pin.length !== 4} loading={act.isPending && act.variables?.action === a.key}
                  onClick={() => (a.key === 'fail' ? setConfirm(a) : run(a))}>{a.label}</Button>
              ))}
            </div>
            {d.failureReason && <p className="small muted">Problem reported: {d.failureReason}</p>}
            <details className="faq"><summary className="small"><strong>Timeline</strong></summary>
              <ol className="help">{d.timeline.map((t) => <li key={t.status} className={`small ${t.at ? '' : 'muted'}`}>{t.label}{t.at ? ` · ${when(t.at)}` : ''}</li>)}</ol>
              {d.proofs.length > 0 && <p className="small">Proof: {d.proofs.map((p) => `${p.kind} (${p.method === 'pin' ? 'PIN' : 'confirmed'})`).join(', ')}</p>}
            </details>
            <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Close</button></div>
            <ConfirmDialog open={!!confirm} title="Report a problem" message={confirm?.confirm ?? ''} confirmLabel="Report" tone="danger" needsReason
              reasonLabel="What went wrong?" reasonError="Say what went wrong, e.g. recipient not reachable." pending={act.isPending}
              error={act.error ? apiMessage(act.error) : null} onClose={() => setConfirm(null)} onConfirm={(reason) => confirm && run(confirm, reason)} />
          </>
        )}
      </div>
    </dialog>
  );
}

function Row({ item, onOpen }: { item: WorkItem; onOpen: () => void }) {
  const field = (k: string) => item.fields.find((f) => f.label === k)?.value;
  return (
    <li className={`work work--${item.tone}`}>
      <button type="button" className="res-row" onClick={onOpen} aria-label={`${item.title}, ${item.statusLabel}. Open`}>
        <span className="res-row__main">
          <strong>{item.title}</strong>
          <span className="small muted">{item.subtitle}</span>
          {field('Package') && <span className="small">{field('Package')}</span>}
        </span>
        <span className="res-row__side">
          <span className={`tag tag--${item.tone}`}>{item.statusLabel}</span>
          {item.amount && <strong>{formatMoney(item.amount)}</strong>}
          <span className="small muted mono">{item.ref}</span>
        </span>
      </button>
    </li>
  );
}

/** Requests, active deliveries and history; open one for contacts, package, PINs, navigation and its timeline. */
export function DeliveriesPage() {
  const [params, setParams] = useSearchParams();
  const view = params.get('view') ?? 'requests';
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const res = useDeliveries({ view, q, page });
  const data = res.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Deliveries</h1><p className="muted small">New requests appear while you’re available. Tap one for details and the next step.</p></div>
        {data && !data.available && view === 'requests' && (
          <div className="notice notice--warning" role="status"><Icon name="clock" size={18} /><span>You’re unavailable. Go available from Home to get requests.</span></div>
        )}
        <div className="seg" role="tablist" aria-label="Delivery views">
          {(data?.views ?? [{ key: 'requests', label: 'Requests', count: 0 }, { key: 'active', label: 'Active', count: 0 }, { key: 'history', label: 'History', count: 0 }]).map((v) => (
            <button key={v.key} type="button" role="tab" aria-selected={view === v.key} className={`seg__btn ${view === v.key ? 'is-active' : ''}`}
              onClick={() => { setPage(1); setQ(''); setParams({ view: v.key }); }}>{v.label} · {v.count}</button>
          ))}
        </div>
        {view === 'history' && (
          <div className="search-row"><input className="field__input" type="search" placeholder="Search by number or place" value={q}
            onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        )}
        {res.isPending ? <Skeleton height={160} radius={20} /> : res.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(res.error)}</p><Button onClick={() => void res.refetch()}>Try again</Button></div>
        ) : data!.results.length === 0 ? (
          <Empty icon="parcel" title={view === 'requests' ? 'No requests right now.' : view === 'active' ? 'No active delivery.' : 'No past deliveries yet.'}
            message={view === 'requests' ? 'Stay available. Requests near you that match your preferences appear here.' : undefined} />
        ) : <ul className="work-list">{data!.results.map((i) => <Row key={i.id} item={i} onOpen={() => setOpen(i.id)} />)}</ul>}
        {data && (page > 1 || data.hasMore) && (
          <div className="pager">
            <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Newer</Button>
            <span className="small muted">Page {page}</span>
            <Button size="sm" variant="outline" disabled={!data.hasMore} onClick={() => setPage((p) => p + 1)}>Older</Button>
          </div>
        )}
        {open && <Detail id={open} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}
