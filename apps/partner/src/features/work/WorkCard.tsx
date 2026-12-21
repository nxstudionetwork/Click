import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, useToast, type IconName } from '@click/ui';
import type { WorkAction, WorkItem } from '@click/api';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { apiMessage } from '../../lib/format';
import { clockTime, formatMoney, timeAgo } from '../../lib/money';
import { useWorkAction } from '../home/queries';

// The map library loads only when a trip card is on screen.
const TripMap = lazy(() => import('./TripMap'));

const KIND_ICON: Record<string, IconName> = { ride: 'ride', order: 'receipt', show: 'film', booking: 'ticket', stock: 'grocery' };

/** Seconds left to answer (ride requests). Click passes the request on when it runs out; the server decides. */
function Countdown({ deadline }: { deadline: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const left = Math.max(0, Math.ceil((new Date(deadline).getTime() - now) / 1000));
  return (
    <span className={`countdown ${left <= 10 ? 'countdown--low' : ''}`} role="timer" aria-live="off">
      {left > 0 ? `Respond in ${left}s` : 'Expired'}
    </span>
  );
}

/** Directions open in the partner's own maps app (OpenStreetMap link; Click never tracks the route). */
function directionsUrl(n: NonNullable<WorkItem['navigate']>) {
  return `https://www.openstreetmap.org/directions?to=${n.lat}%2C${n.lng}#map=16/${n.lat}/${n.lng}`;
}

/**
 * One unit of work (ride request, trip, order, show, booking, stock alert). Status is always text plus tone, never
 * colour alone. Actions go to the server; nothing is shown as done until the server confirms it.
 */
export function WorkCard({ item, emphasis = false, body, className = '' }: {
  item: WorkItem; emphasis?: boolean; body?: ReactNode; className?: string;
}) {
  const toast = useToast();
  const act = useWorkAction();
  const [confirming, setConfirming] = useState<WorkAction | null>(null);
  const [error, setError] = useState<string | null>(null);

  function run(action: WorkAction, reason?: string) {
    setError(null);
    act.mutate({ item, action: action.key, reason }, {
      onSuccess: () => {
        setConfirming(null);
        toast(`${action.label}: done`);
      },
      onError: (err) => {
        const message = apiMessage(err);
        if (confirming) setError(message);
        else toast(message, 'error');
      },
    });
  }

  function onAction(action: WorkAction) {
    if (action.confirm || action.needsReason) { setError(null); setConfirming(action); }
    else run(action);
  }

  const busyKey = act.isPending ? act.variables?.action : null;
  return (
    <article className={`work work--${item.tone} ${emphasis ? 'work--emphasis' : ''} ${className}`} aria-labelledby={`w-${item.id}`}>
      <header className="work__head">
        <span className="work__icon" aria-hidden="true"><Icon name={KIND_ICON[item.kind] ?? 'receipt'} size={20} /></span>
        <div className="work__title">
          <h3 id={`w-${item.id}`}>{item.title}</h3>
          {item.subtitle && <p className="muted small">{item.subtitle}</p>}
        </div>
        <div className="work__meta">
          <span className={`tag tag--${item.tone}`}>{item.statusLabel}</span>
          {item.deadline && <Countdown deadline={item.deadline} />}
          {item.amount && <strong className="work__amount">{formatMoney(item.amount)}</strong>}
        </div>
      </header>

      {item.trip && (
        <Suspense fallback={<div className="tmap tmap--loading" aria-hidden="true" />}>
          <TripMap trip={item.trip} headingTo={item.navigate ? (item.navigate.lat === item.trip.pickup.lat && item.navigate.lng === item.trip.pickup.lng ? 'pickup' : 'drop') : undefined} />
        </Suspense>
      )}
      {body}
      {!body && item.fields.length > 0 && (
        <dl className="work__fields">
          {item.fields.map((f) => <div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}
        </dl>
      )}

      {(item.actions.length > 0 || item.navigate || item.link) && (
        <div className="work__actions">
          {item.actions.map((a) => (
            <Button key={a.key} size="sm" variant={a.style === 'primary' ? 'primary' : a.style === 'danger' ? 'danger' : 'outline'}
              loading={busyKey === a.key} disabled={act.isPending} onClick={() => onAction(a)}>
              {a.label}
            </Button>
          ))}
          {item.navigate && (
            <a className="btn btn--outline btn--sm" href={directionsUrl(item.navigate)} target="_blank" rel="noopener noreferrer">
              <Icon name="compass" size={16} /> Navigate to {item.navigate.label}
              <span className="visually-hidden"> (opens maps in a new tab)</span>
            </a>
          )}
          {item.link && (!item.actions.length || !item.link.startsWith('/work')) && <Link className="text-btn" to={item.link}>{item.actions.length ? 'Open details' : 'View'}</Link>}
        </div>
      )}
      {item.at && (
        <p className="work__time small muted">
          {item.kind === 'show' ? `Starts ${clockTime(item.at)}` : timeAgo(item.at)} · {item.ref}
        </p>
      )}

      <ConfirmDialog
        open={!!confirming}
        title={confirming?.needsReason ? `${confirming.label} ${item.title.toLowerCase().startsWith('order') ? 'this order' : ''}`.trim() : confirming?.label ?? ''}
        message={confirming?.confirm ?? ''}
        confirmLabel={confirming?.label ?? 'Confirm'}
        tone={confirming?.style === 'danger' ? 'danger' : 'primary'}
        needsReason={confirming?.needsReason}
        reasonLabel="Reason (shared with the customer)"
        pending={act.isPending}
        error={error}
        onConfirm={(reason) => confirming && run(confirming, reason)}
        onClose={() => setConfirming(null)}
      />
    </article>
  );
}
