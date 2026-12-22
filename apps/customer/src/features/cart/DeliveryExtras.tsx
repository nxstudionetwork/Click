import { Icon } from '../../components/ui';
import { formatMoney } from '../../lib/format';
import { useT } from '../../i18n';
import { withParts } from '../../i18n/parts';

/**
 * "Add ₹X more for free delivery" with a progress bar (the quick-commerce pattern from Blinkit / Zepto). The amounts
 * come from the server's store rules; nothing is shown when the store has no free-delivery threshold.
 */
export function FreeDeliveryBar({ subtotal, remaining, currency = 'INR', store, unlocked }: {
  subtotal: string | number; remaining: string | number | null | undefined; currency?: string; store?: string; unlocked?: boolean;
}) {
  const t = useT();
  if (unlocked) {
    return <p className="fdbar fdbar--done" role="status"><Icon name="check" size={16} /> {t('fd.unlocked')}{store ? ` · ${store}` : ''}</p>;
  }
  if (remaining == null || Number(remaining) <= 0) return null;
  const sub = Number(subtotal), left = Number(remaining);
  const pct = Math.max(4, Math.min(100, Math.round((sub / (sub + left)) * 100)));
  return (
    <div className="fdbar" role="status">
      <p><Icon name="parcel" size={16} /> <span>{withParts(t(store ? 'fd.addFrom' : 'fd.add'), { amount: <strong>{formatMoney(String(left), currency)}</strong>, store })}</span></p>
      <span className="fdbar__track" aria-hidden="true"><span className="fdbar__fill" style={{ width: `${pct}%` }} /></span>
    </div>
  );
}

/** One-tap delivery instructions (like Blinkit / Swiggy): tapping toggles the phrase in the order note. */
const TIP_KEYS = ['tips.bell', 'tips.door', 'tips.call', 'tips.pet', 'tips.arrival'] as const;

export function DeliveryTips({ note, onChange, tips: given }: { note: string; onChange: (note: string) => void; tips?: string[] }) {
  const t = useT();
  const tips = given ?? TIP_KEYS.map((k) => t(k));
  const parts = note.split(/\s*·\s*/).map((p) => p.trim()).filter(Boolean);
  const toggle = (tip: string) => {
    const next = parts.includes(tip) ? parts.filter((p) => p !== tip) : [...parts, tip];
    onChange(next.join(' · ').slice(0, 300));
  };
  return (
    <div className="dtips" role="group" aria-label={t('tips.label')}>
      {tips.map((tip) => (
        <button key={tip} type="button" className={`dtips__chip${parts.includes(tip) ? ' is-on' : ''}`} aria-pressed={parts.includes(tip)} onClick={() => toggle(tip)}>
          {parts.includes(tip) && <Icon name="check" size={13} />}{tip}
        </button>
      ))}
    </div>
  );
}
