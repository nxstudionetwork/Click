import { tr } from '../../i18n';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import type { BuddyActionRun, BuddyPlan, BuddyPlanItem, BuddyPlanOption } from '@click/api';
import { Icon, type IconName } from '../../components/ui';
import { api } from '../../lib/api';
import { formatMoney } from '../../lib/format';

type Act = (action: string, args: Record<string, unknown>, label: string) => Promise<BuddyActionRun | null>;

const KIND: Record<string, string> = { exact: 'exact', estimate: 'estimate', from: 'from', free: 'free', unknown: '' };
const ICON: Record<string, IconName> = { hotel: 'hotel', travel: 'route', ride: 'ride', food: 'food', ticket: 'ticket', film: 'film' };

function Price({ o }: { o: BuddyPlanOption }) {
  if (o.priceKind === 'free' || !o.amount || Number(o.amount) === 0) return <span className="small bd-muted">{o.priceNote || 'No charge on Click.'}</span>;
  return (
    <span className="bd-plan__price">
      <strong>{o.priceKind === 'from' ? 'from ' : o.priceKind === 'estimate' ? '≈ ' : ''}{formatMoney(o.amount)}</strong>
      <span className={`bd-tag bd-tag--${o.priceKind}`}>{KIND[o.priceKind]}</span>
      {o.priceNote && <span className="small bd-muted">{o.priceNote}</span>}
    </span>
  );
}

function stateTone(it: BuddyPlanItem) {
  if (it.state === 'booked') return it.live && ['cancelled', 'no_driver', 'failed'].includes(it.live.status) ? 'bad' : 'ok';
  if (it.state === 'failed') return 'bad';
  if (it.state === 'checkout' || it.state === 'later') return 'warn';
  return 'muted';
}

function Item({ it, act, busy }: { it: BuddyPlanItem; act: Act; busy: boolean }) {
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const o = it.options[it.chosen];
  if (it.state === 'skipped') {
    return (
      <li className="bd-plan__item is-skipped">
        <Icon name={ICON[it.icon] ?? 'sparkle'} size={16} /><span>{it.title} · not included</span>
        <button type="button" className="bd-link small" disabled={busy} onClick={() => act('plan_include', { itemId: it.id, include: true }, `Add ${it.title}`)}>{tr('s.add_back')}</button>
      </li>
    );
  }
  const locked = it.state === 'booked';
  return (
    <li className={`bd-plan__item is-${it.state}`}>
      <div className="bd-plan__row">
        <span className="bd-plan__icon" aria-hidden="true"><Icon name={ICON[it.icon] ?? 'sparkle'} size={16} /></span>
        <span className="bd-kicker">{it.title}</span>
        <span className={`bd-state bd-state--${stateTone(it)}`}>{it.live ? it.live.label : it.stateLabel}</span>
      </div>
      {o ? (
        <div className="bd-plan__choice">
          <strong>{o.title}</strong>
          <span className="small">{o.subtitle}</span>
          <Price o={o} />
          {o.why && <span className="small bd-muted">Why: {o.why}.</span>}
          {o.facts.filter(Boolean).length > 0 && <span className="small bd-muted">{o.facts.filter(Boolean).join(' · ')}</span>}
        </div>
      ) : <p className="small bd-muted">{it.note || 'Not available on Click for this trip.'}</p>}
      {o && it.note && <p className="small bd-muted">{it.note}</p>}
      {it.error && <p className="small bd-plan__error" role="alert"><Icon name="alert" size={12} /> {it.error}</p>}
      {it.state === 'later' && it.result.message && <p className="small bd-muted">{it.result.message}</p>}
      <div className="bd-plan__acts">
        {locked && it.live && <Link to={it.live.path} className="bd-chip">Open {it.live.number} <Icon name="right" size={12} /></Link>}
        {it.state === 'checkout' && it.result.path && <button type="button" className="bd-chip bd-chip--primary" onClick={() => nav(it.result.path!)}>{tr('s.finish_in_checkout')} <Icon name="right" size={12} /></button>}
        {!locked && it.options.length > 1 && (
          <button type="button" className="bd-chip" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? tr('s.p_hide_options') : `${it.options.length} options`}</button>
        )}
        {!locked && o && <button type="button" className="bd-chip" disabled={busy} onClick={() => act('plan_include', { itemId: it.id, include: false }, `Leave out ${it.title}`)}>{tr('s.leave_out')}</button>}
        {o && !locked && <Link to={o.path} className="bd-link small">{tr('s.details')}</Link>}
      </div>
      {open && !locked && (
        <ul className="bd-plan__options" aria-label={`${it.title} options`}>
          {it.options.map((x, i) => (
            <li key={x.id}>
              <button type="button" className="bd-plan__opt" aria-pressed={i === it.chosen} disabled={busy || i === it.chosen}
                onClick={() => act('plan_select', { itemId: it.id, option: i }, `Choose ${x.title}`)}>
                <span className="bd-kicker">Option {i + 1}{i === it.chosen ? ' · selected' : ''}</span>
                <strong>{x.title}</strong><span className="small">{x.subtitle}</span><Price o={x} />
                {x.why && <span className="small bd-muted">{x.why}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {it.lifecycle.length > 0 && (
        <details className="bd-plan__life"><summary className="small bd-muted">How {it.title.toLowerCase()} works</summary>
          <span className="small bd-muted">{it.lifecycle.join(' → ')}</span></details>
      )}
    </li>
  );
}

/**
 * A Buddy Plan: several Click services in one place, each with its own state. Prices say whether they are exact,
 * estimates or "from" fares. Choosing options and leaving parts out are safe edits; booking goes through the server's
 * confirmation step, and anything needing payment opens that service's own checkout.
 */
export function PlanCard({ plan: snapshot, act, busy }: { plan: BuddyPlan; act: Act; busy: boolean }) {
  const q = useQuery({ queryKey: ['buddy', 'plan', snapshot.id], queryFn: () => api.buddy.plan(snapshot.id), initialData: snapshot, initialDataUpdatedAt: 0, staleTime: 15_000 });
  const p = q.data ?? snapshot;
  const t = p.totals;
  const remaining = t.remaining != null ? Number(t.remaining) : null;
  return (
    <section className="bd-plan bd-wide" aria-label={p.title}>
      <header className="bd-plan__head">
        <span className="bd-kicker">Buddy Plan · {p.statusLabel}</span>
        <h3>{p.title}</h3>
        <span className="small">{p.summary.dates} · {p.summary.people} {p.summary.people === 1 ? 'person' : 'people'}{p.summary.from ? ` · from ${p.summary.from}` : ''} · {p.summary.style}</span>
        {Object.keys(p.summary.mixed).length > 0 && <span className="small bd-muted">{Object.entries(p.summary.mixed).map(([k, v]) => `${k === 'stay' ? 'hotel' : k === 'local' ? 'rides' : k}: ${v}`).join(' · ')}</span>}
        {q.isError && <span className="small bd-muted">{tr('s.showing_the_last_known_state_couldn')}</span>}
      </header>
      <ul className="bd-plan__items">{p.items.map((it) => <Item key={it.id} it={it} act={act} busy={busy} />)}</ul>
      <dl className="bd-plan__totals">
        {Number(t.booked) > 0 && <><dt>{tr('s.confirmed')}</dt><dd>{formatMoney(t.booked)}</dd></>}
        {Number(t.exact) > 0 && <><dt>{tr('s.exact_prices')}</dt><dd>{formatMoney(t.exact)}</dd></>}
        {Number(t.estimate) > 0 && <><dt>Estimates &amp; “from” fares</dt><dd>≈ {formatMoney(t.estimate)}</dd></>}
        <dt><strong>{tr('s.estimated_total')}</strong></dt><dd><strong>{formatMoney(t.total)}</strong></dd>
        {t.budget && <><dt>{tr('s.budget')}</dt><dd>{formatMoney(t.budget)} · <span className={remaining != null && remaining < 0 ? 'bd-over' : ''}>{remaining != null && remaining < 0 ? `${formatMoney(String(-remaining))} over` : `${formatMoney(t.remaining!)} left`}</span></dd></>}
      </dl>
      {p.days.length > 0 && (
        <details className="bd-plan__days"><summary>{tr('s.day_by_day')}</summary>
          {p.days.map((d) => (
            <div key={d.label} className="bd-plan__day"><strong className="small">{d.label}</strong>
              <ul>{d.slots.map((s, i) => <li key={i} className="small"><span className="bd-muted">{s.part}:</span> {s.text}</li>)}</ul></div>
          ))}
        </details>
      )}
      {p.pending.length > 0 && (
        <div className="bd-plan__foot">
          <button type="button" className="bd-chip bd-chip--primary" disabled={busy} onClick={() => act('plan_execute', { planId: p.id }, `Confirm ${p.pending.length} item${p.pending.length > 1 ? 's' : ''}`)}>
            <Icon name="check" size={12} /> Confirm all ({p.pending.length})
          </button>
          <span className="small bd-muted">{tr('s.you_ll_see_exactly_what_happens_firs')}</span>
        </div>
      )}
    </section>
  );
}
