import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { PARTNER_SHOWCASE, PARTNER_TYPES } from '../content/partners';
import { cityList } from '../content/site';

/**
 * The strip under the hero. With confirmed partners (content/partners.ts → PARTNER_SHOWCASE) it scrolls their logos as
 * "Partners on Click."; until then it scrolls the kinds of business that can join, never invented brand names.
 * The track is duplicated for a seamless loop; the copy is hidden from assistive technology, and the motion stops on
 * hover, on focus and for people who prefer reduced motion (the strip then scrolls by hand).
 */
export function PartnerMarquee() {
  const real = PARTNER_SHOWCASE.length > 0;
  const items = real
    ? PARTNER_SHOWCASE.map((p) => ({ key: p.name, node: p.logo ? <img src={p.logo} alt={p.name} loading="lazy" /> : <strong>{p.name}</strong>, sub: `${p.type} · ${p.city}` }))
    : PARTNER_TYPES.map((t) => ({ key: t.name, node: <><span className="mq__icon"><Icon name={t.icon} size={18} /></span><strong>{t.name}</strong></>, sub: '' }));
  const row = (hidden: boolean) => (
    <ul className="mq__row" aria-hidden={hidden || undefined}>
      {items.map((it) => (
        <li key={it.key} className={`mq__item ${real ? 'mq__item--logo' : ''}`}>{it.node}{it.sub && <small>{it.sub}</small>}</li>
      ))}
    </ul>
  );
  return (
    <section className="mq-wrap" aria-labelledby="mq-title" id="partner-network">
      <div className="container mq-head">
        <p id="mq-title" className="mq-title">
          {real ? <>Local businesses on <strong>Click.</strong></> : <>Built for every kind of local business in <strong>{cityList()}</strong></>}
        </p>
        <Link to="/partners" className="arrow-link">{real ? 'See all partners' : 'Become a partner'}<Icon name="right" size={16} /></Link>
      </div>
      <div className="mq" tabIndex={0} aria-label={real ? 'Partners on Click.' : 'Kinds of partner businesses'}>
        <div className="mq__track">{row(false)}{row(true)}</div>
      </div>
    </section>
  );
}
