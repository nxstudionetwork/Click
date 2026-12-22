import { ClickMark, Icon } from '@click/ui';
import { SERVICES } from '../content/services';
import { vars } from '../lib/style';

/**
 * Motion graphic for the Explore hero: every Click. service on two counter-rotating rings around the Click. mark.
 * Icons stay upright while the rings turn; everything stops for people who prefer reduced motion. Decorative only.
 */
export function ServiceOrbit() {
  const inner = SERVICES.slice(0, 6), outer = SERVICES.slice(6);
  const ring = (list: typeof SERVICES, cls: string) => (
    <div className={`orbit__ring ${cls}`}>
      {list.map((s, i) => (
        <span key={s.id} className="orbit__item" style={vars({ '--a': `${(360 / list.length) * i}deg`, '--c': s.color })}>
          <span className="orbit__chip"><Icon name={s.icon} size={18} /></span>
        </span>
      ))}
    </div>
  );
  return (
    <div className="orbit" aria-hidden="true">
      <span className="orbit__glow" />
      {ring(outer, 'orbit__ring--outer')}
      {ring(inner, 'orbit__ring--inner')}
      <span className="orbit__core"><ClickMark size={56} /></span>
    </div>
  );
}
