import { tr } from '../../i18n';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import type { BuddyAction, BuddyActionRun, BuddyCard, BuddyFeedback, BuddyFeedbackReason, BuddyMessage } from '@click/api';
import { Button, Icon } from '../../components/ui';
import { BookingCard } from '../bookings/BookingCard';
import { EventCard } from '../bookings/EventCard';
import { ProductCard as GroceryCard, StoreCard as GroceryStoreCard } from '../groceries/parts';
import { useAddToCart } from '../menu/useAddToCart';
import { OfferCard } from '../offers/OfferCard';
import { OrderCard } from '../orders/OrderCard';
import { ProductCard } from '../stores/ProductCard';
import { StoreCard } from '../stores/StoreCard';
import { api } from '../../lib/api';
import { formatMoney } from '../../lib/format';
import type { PendingAction } from './useBuddyChat';
import { PlanCard } from './PlanCard';
import { BuddyMark } from '../../components/shell/BuddyMark';

type Act = (action: string, args: Record<string, unknown>, label: string) => Promise<BuddyActionRun | null>;
const readOnly: Act = async () => null;

export const QUICK = [
  { get label() { return tr('s.k_find_something'); }, prompt: 'Find wireless earbuds under 2000', icon: 'search' },
  { get label() { return tr('s.xb_discover_cta'); }, prompt: 'Find vegetarian food near me', icon: 'food' },
  { get label() { return tr('s.book_a_ride'); }, prompt: 'Find a ride to the airport', icon: 'ride' },
  { get label() { return tr('s.xb_everyday_eyebrow'); }, prompt: 'Open Shop', icon: 'shop' },
  { get label() { return tr('s.track_parcel'); }, prompt: 'Track my parcel', icon: 'parcel' },
  { get label() { return tr('s.k_find_a_service'); }, prompt: 'Find a plumber near my home', icon: 'wrench' },
  { get label() { return tr('s.plan_an_event'); }, prompt: 'Plan a birthday party for 30 people next Saturday', icon: 'gift' },
  { get label() { return tr('s.k_find_a_hotel'); }, prompt: 'Find a hotel in Hyderabad this weekend with breakfast', icon: 'hotel' },
  { get label() { return tr('s.plan_a_trip'); }, prompt: 'Plan me a trip to Chennai', icon: 'route' },
] as const;

function Cards({ cards, act = readOnly, busy = false }: { cards: BuddyCard[]; act?: Act; busy?: boolean }) {
  const { addToCart, isAdding } = useAddToCart();
  const nav = useNavigate();
  if (!cards.length) return null;
  return (
    <div className="bd-cards">{cards.map((c, i) => {
      switch (c.type) {
        case 'store': return <StoreCard key={i} store={c.store} />;
        case 'product': return <ProductCard key={i} product={c.product} currency={c.product.store.currency} canOrder={c.product.store.isOpen} busy={isAdding} onAdd={() => addToCart(c.product)} showStore />;
        case 'event': return <EventCard key={i} event={c.event} />;
        case 'order': return <div key={i} className="card bd-wide"><OrderCard order={c.order} /></div>;
        case 'booking': return <div key={i} className="card bd-wide"><BookingCard booking={c.booking} /></div>;
        case 'offer': return <OfferCard key={i} offer={c.offer} />;
        case 'grocery': return <div key={i} className="gr-scope"><GroceryCard l={c.listing} /></div>;
        case 'grocery_store': return <div key={i} className="gr-scope"><GroceryStoreCard s={c.store} /></div>;
        case 'hotel': {
          const h = c.hotel;
          return (
            <button key={i} type="button" className="bd-hotel" onClick={() => nav(`/hotels/${h.id}`)}>
              <span className="bd-kicker">{h.typeLabel}{h.starRating ? ` · ${h.starRating}★` : ''} · {h.area}</span>
              <strong>{h.name}</strong>
              <span className="small">{h.rating ? `${h.rating.average}/10 ${h.rating.label} (${h.rating.count})` : tr('s.new_on_click')}</span>
              <span className="bd-hotel__price"><strong>{formatMoney(h.price.perNight)}</strong><span className="small">/night · {formatMoney(h.price.total)} total incl. tax</span></span>
              <span className="small bd-muted">{h.freeCancellation ? 'Free cancellation · ' : ''}{h.mealLabel}</span>
            </button>
          );
        }
        case 'hotel_booking': {
          const b = c.booking;
          return (
            <Link key={i} to={`/hotels/bookings/${b.id}`} className="bd-hotel bd-wide">
              <span className="bd-kicker">{b.number} · {b.status}</span><strong>{b.property}</strong>
              <span className="small">{b.checkIn} → {b.checkOut} · {formatMoney(b.total)} · {b.payment}</span>
            </Link>
          );
        }
        case 'journey': {
          const j = c.journey;
          const t = (x: string) => new Date(x).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
          return (
            <Link key={i} to={`/travel/journey/${j.journeyId}/${j.fromStopId}/${j.toStopId}`} className="bd-hotel">
              <span className="bd-kicker">{j.mode} · {j.operator} {j.number}</span>
              <strong>{t(j.departsAt)} {j.from} → {t(j.arrivesAt)} {j.to}</strong>
              <span className="small">{Math.floor(j.durationMinutes / 60)}h {j.durationMinutes % 60}m{j.mode === 'flight' ? ` · ${j.stops ? `${j.stops} stop` : 'non-stop'}` : ''} · {j.class}</span>
              {j.lowest && <span className="bd-hotel__price"><strong>{formatMoney(j.lowest)}</strong><span className="small">per person incl. GST</span></span>}
            </Link>
          );
        }
        case 'attraction': {
          const a = c.attraction;
          return (
            <Link key={i} to={`/bookings/places/${a.slug}`} className="bd-hotel">
              <span className="bd-kicker">{a.kindLabel} · {a.city}</span><strong>{a.name}</strong>
              <span className="small">{a.bookable ? `${a.bookingTypes.join(', ') || 'Tickets'}${a.fromPrice != null ? ` · ${Number(a.fromPrice) ? `from ${formatMoney(a.fromPrice)}` : 'free'}` : ''}` : tr('s.p_information_only_booked_through_official_channels')}</span>
              {a.rating && <span className="small bd-muted">★ {a.rating.average} ({a.rating.count} verified visits)</span>}
            </Link>
          );
        }
        case 'reservation': {
          const r = c.reservation;
          return (
            <Link key={i} to={r.link} className="bd-hotel bd-wide">
              <span className="bd-kicker">{r.kindLabel} · {r.reference} · {r.statusLabel}</span><strong>{r.title}</strong>
              <span className="small">{r.subtitle}{r.when ? ` · ${new Date(r.when).toLocaleString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' })}` : ''}</span>
            </Link>
          );
        }
        case 'plan': return <PlanCard key={i} plan={c.plan} act={act} busy={busy} />;
        case 'action_result': {
          const r = c.result;
          const ok = r.status === 'done' || r.status === 'confirmed';
          return (
            <div key={i} className={`bd-result bd-wide bd-result--${ok ? 'ok' : r.status === 'cancelled' ? 'muted' : 'bad'}`} role="status">
              <Icon name={ok ? 'check' : 'alert'} size={16} />
              <span>{r.result.message || r.summary || r.error}</span>
              {r.result.next && <Link to={r.result.next.path} className="bd-link small">{r.result.next.label}</Link>}
            </div>
          );
        }
        default: return null;
      }
    })}</div>
  );
}

export function MessageView({ m, onPrompt, onAction, acting, act }: {
  m: BuddyMessage & { failed?: boolean }; onPrompt: (t: string) => void; onAction: (a: Extract<BuddyAction, { action: string }>) => void; acting: boolean;
  /** Runs a typed action for cards that edit in place (a Buddy Plan). */
  act?: Act;
}) {
  const nav = useNavigate();
  if (m.role === 'user') {
    return (
      <div className={`bd-msg bd-msg--user${m.failed ? ' is-failed' : ''}`}>
        {m.attachment?.label && <span className="bd-attach small"><Icon name="pin" size={12} /> {m.attachment.label}</span>}
        <p>{m.content}</p>
        {m.viaVoice && <span className="bd-muted small"><Icon name="mic" size={11} /> spoken</span>}
      </div>
    );
  }
  return (
    <div className="bd-msg bd-msg--buddy">
      <span className="bd-avatar bd-avatar--mark" aria-hidden="true"><BuddyMark size={26} /></span>
      <div className="bd-msg__body">
        {m.readAs && <p className="small bd-muted bd-readas">I read this as “{m.readAs}”. Not right? Tap 👎.</p>}
        {m.content && <p>{m.content}</p>}
        <Cards cards={m.cards} act={act} busy={acting} />
        {m.actions.length > 0 && (
          <div className="bd-actions">{m.actions.map((a, i) => (
            'path' in a ? <button key={i} type="button" className={`bd-chip${i === 0 ? ' bd-chip--primary' : ''}`} onClick={() => nav(a.path)}>{a.label} <Icon name="right" size={12} /></button>
              : 'prompt' in a ? <button key={i} type="button" className="bd-chip" onClick={() => onPrompt(a.prompt)}>{a.label}</button>
                : <button key={i} type="button" className="bd-chip bd-chip--primary" disabled={acting} onClick={() => onAction(a)}><Icon name="sparkle" size={12} /> {a.label}</button>
          ))}</div>
        )}
        <Feedback messageId={m.id} initial={m.feedback ?? null} />
      </div>
    </div>
  );
}

const REASONS: { key: BuddyFeedbackReason; label: string }[] = [
  { key: 'misunderstood', get label() { return tr('s.k_didn_t_understand_me'); } }, { key: 'wrong_info', get label() { return tr('s.k_wrong_information'); } },
  { key: 'not_helpful', get label() { return tr('s.not_helpful'); } }, { key: 'too_long', get label() { return tr('s.k_too_long'); } },
];
const SERVER_ID = /^[0-9a-f-]{36}$/i;

/** 👍 / 👎 on one reply. It's how Buddy learns: a "didn't understand me" lets your next message teach it the phrase. */
export function Feedback({ messageId, initial }: { messageId: string; initial: BuddyFeedback | null }) {
  const [fb, setFb] = useState<BuddyFeedback | null>(initial);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState(false);
  if (!SERVER_ID.test(messageId)) return null;
  const send = async (helpful: boolean, reason: BuddyFeedbackReason | '' = '') => {
    const before = fb;
    setFb({ helpful, reason });
    setError(false);
    try {
      setFb(await api.buddy.feedback(messageId, { helpful, reason }));
      setAsking(false);
    } catch {
      setFb(before);
      setError(true);
    }
  };
  return (
    <div className="bd-feedback">
      <button type="button" className={`bd-thumb${fb?.helpful === true ? ' is-on' : ''}`} aria-pressed={fb?.helpful === true}
        aria-label={tr('s.helpful')} title={tr('s.helpful')} onClick={() => void send(true)}>👍</button>
      <button type="button" className={`bd-thumb${fb?.helpful === false ? ' is-on' : ''}`} aria-pressed={fb?.helpful === false}
        aria-label={tr('s.not_helpful')} title={tr('s.not_helpful')} onClick={() => setAsking((a) => !a)}>👎</button>
      {fb?.helpful === true && <span className="small bd-muted">{tr('s.thanks')}</span>}
      {fb?.helpful === false && !asking && (
        <span className="small bd-muted">{fb.reason === 'misunderstood' ? tr('s.p_got_it_say_it_another_way') : tr('s.p_thanks_noted')}</span>
      )}
      {asking && (
        <div className="bd-feedback__why" role="group" aria-label={tr('s.what_went_wrong')}>
          {REASONS.map((r) => (
            <button key={r.key} type="button" className={`bd-chip${fb?.reason === r.key ? ' bd-chip--primary' : ''}`} onClick={() => void send(false, r.key)}>{r.label}</button>
          ))}
        </div>
      )}
      {error && <span className="small bd-error" role="alert">{tr('s.couldn_t_save_that_try_again')}</span>}
    </div>
  );
}

/** A confirmation-tier action: the server built the summary; nothing happens until the customer confirms. */
export function ConfirmCard({ p, onDecide, busy }: { p: PendingAction; onDecide: (d: 'confirm' | 'cancel') => void; busy: boolean }) {
  return (
    <div className="bd-confirm" role="alertdialog" aria-labelledby="bd-confirm-h" aria-describedby="bd-confirm-d">
      <span className="bd-kicker"><Icon name="shield" size={12} /> {tr('s.needs_your_ok')}</span>
      <h3 id="bd-confirm-h">{p.label}</h3>
      <p id="bd-confirm-d">{p.run.summary}</p>
      {p.run.expiresAt && <span className="small bd-muted">Valid until {new Date(p.run.expiresAt).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}.</span>}
      <div className="bd-confirm__row">
        <Button variant="secondary" disabled={busy} onClick={() => onDecide('cancel')}>{tr('s.not_now')}</Button>
        <Button loading={busy} onClick={() => onDecide('confirm')}>{tr('common.confirm')}</Button>
      </div>
    </div>
  );
}
