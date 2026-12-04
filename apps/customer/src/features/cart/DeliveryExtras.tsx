import { Icon } from '../../components/ui';
import { formatMoney } from '../../lib/format';

/**
 * "Add ₹X more for free delivery" with a progress bar (the quick-commerce pattern from Blinkit / Zepto). The amounts
 * come from the server's store rules; nothing is shown when the store has no free-delivery threshold.
 */
export function FreeDeliveryBar({ subtotal, remaining, currency = 'INR', store, unlocked }: {
  subtotal: string | number; remaining: string | number | null | undefined; currency?: string; store?: string; unlocked?: boolean;
}) {
  if (unlocked) {
    return <p className="fdbar fdbar--done" role="status"><Icon name="check" size={16} /> Free delivery unlocked{store ? ` from ${store}` : ''}</p>;
  }
  if (remaining == null || Number(remaining) <= 0) return null;
  const sub = Number(subtotal), left = Number(remaining);
  const pct = Math.max(4, Math.min(100, Math.round((sub / (sub + left)) * 100)));
  return (
    <div className="fdbar" role="status">
      <p><Icon name="parcel" size={16} /> Add <strong>{formatMoney(String(left), currency)}</strong> more{store ? ` from ${store}` : ''} for free delivery</p>
      <span className="fdbar__track" aria-hidden="true"><span className="fdbar__fill" style={{ width: `${pct}%` }} /></span>
    </div>
  );
}

/** One-tap delivery instructions (like Blinkit / Swiggy): tapping toggles the phrase in the order note. */
export const DELIVERY_TIPS = ['Don’t ring the bell', 'Leave at the door', 'Avoid calling', 'Pet at home', 'Call on arrival'];

export function DeliveryTips({ note, onChange, tips = DELIVERY_TIPS }: { note: string; onChange: (note: string) => void; tips?: string[] }) {
  const parts = note.split(/\s*·\s*/).map((p) => p.trim()).filter(Boolean);
  const toggle = (t: string) => {
    const next = parts.includes(t) ? parts.filter((p) => p !== t) : [...parts, t];
    onChange(next.join(' · ').slice(0, 300));
  };
  return (
    <div className="dtips" role="group" aria-label="Delivery instructions">
      {tips.map((t) => (
        <button key={t} type="button" className={`dtips__chip${parts.includes(t) ? ' is-on' : ''}`} aria-pressed={parts.includes(t)} onClick={() => toggle(t)}>
          {parts.includes(t) && <Icon name="check" size={13} />}{t}
        </button>
      ))}
    </div>
  );
}
