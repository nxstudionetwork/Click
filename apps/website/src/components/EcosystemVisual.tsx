import { ClickMark, Icon, type IconName } from '@click/ui';
import { vars } from '../lib/style';

const PEOPLE: { icon: IconName; label: string }[] = [
  { icon: 'search', label: 'Discover' }, { icon: 'bag', label: 'Order' }, { icon: 'calendar', label: 'Book' }, { icon: 'route', label: 'Track' },
];
const PARTNERS: { icon: IconName; label: string; color: string }[] = [
  { icon: 'food', label: 'Restaurants', color: '#f76b1c' }, { icon: 'store', label: 'Stores', color: '#7047ff' },
  { icon: 'car', label: 'Drivers', color: '#0ea5e9' }, { icon: 'hotel', label: 'Hotels', color: '#c9a86a' },
  { icon: 'wrench', label: 'Professionals', color: '#14b8a6' }, { icon: 'film', label: 'Venues', color: '#e5294b' },
];

/** Customers ↔ Click. ↔ Partners & Businesses. Decorative; the text beside it says the same in words. */
export function EcosystemVisual() {
  return (
    <div className="eco" role="img" aria-label="Customers connect through Click. with partners and businesses, and back.">
      <div className="eco__node eco__node--people">
        <span className="eco__badge" style={vars({ '--c': '#2f3cff' })}><Icon name="user" size={22} /></span>
        <strong>Customers</strong>
        <ul>{PEOPLE.map((p) => <li key={p.label}><Icon name={p.icon} size={14} />{p.label}</li>)}</ul>
      </div>

      <div className="eco__link" aria-hidden="true"><i /><i /><i /></div>

      <div className="eco__core">
        <span className="eco__ring" /><span className="eco__ring eco__ring--2" />
        <ClickMark size={64} />
        <strong>Click<span className="brand-dot">.</span></strong>
        <small>The platform in between</small>
      </div>

      <div className="eco__link eco__link--back" aria-hidden="true"><i /><i /><i /></div>

      <div className="eco__node eco__node--partners">
        <span className="eco__badge" style={vars({ '--c': '#f5a400' })}><Icon name="store" size={22} /></span>
        <strong>Partners &amp; Businesses</strong>
        <ul className="eco__grid">
          {PARTNERS.map((p) => <li key={p.label} style={vars({ '--c': p.color })}><Icon name={p.icon} size={14} />{p.label}</li>)}
        </ul>
      </div>
    </div>
  );
}
