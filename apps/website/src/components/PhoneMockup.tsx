import { useEffect, useState } from 'react';
import { ClickMark, Icon } from '@click/ui';
import { SERVICES } from '../content/services';
import { vars } from '../lib/style';

const QUERIES = ['biryani near me', 'ride to the airport', 'tickets for tonight', 'fresh vegetables', 'an electrician today'];
const GRID = ['food', 'groceries', 'rides', 'shopping', 'parcels', 'movies', 'hotels'].map((id) => SERVICES.find((s) => s.id === id)!);

/** A faithful, lightweight rendering of the Click app's Home (built in HTML/CSS: sharp at any size, no screenshots to go stale). */
export function PhoneMockup() {
  const [q, setQ] = useState(0);
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const t = setInterval(() => setQ((n) => (n + 1) % QUERIES.length), 2600);
    return () => clearInterval(t);
  }, []);

  return (
    <div className="phone-stage" aria-hidden="true">
      <div className="phone">
        <div className="phone__notch" />
        <div className="phone__screen">
          <div className="pm-status"><span>9:41</span><span className="pm-status__icons"><i /><i /><i /></span></div>
          <div className="pm-head">
            <ClickMark size={26} />
            <div className="pm-loc"><small>Deliver to</small><strong>Home <Icon name="chevron" size={12} /></strong></div>
            <span className="pm-bell"><Icon name="bell" size={16} /><b /></span>
          </div>
          <div className="pm-search"><Icon name="search" size={14} /><span key={q} className="pm-search__q">Search {QUERIES[q]}</span></div>
          <div className="pm-grid">
            {GRID.map((s) => (
              <div key={s.id} className="pm-tile" style={vars({ '--c': s.color })}><span><Icon name={s.icon} size={16} /></span>{s.name}</div>
            ))}
            <div className="pm-tile" style={vars({ '--c': '#2f3cff' })}><span><Icon name="grid" size={16} /></span>More</div>
          </div>
          <div className="pm-promo">
            <div><small>Click. Rewards</small><strong>You’re 60 points from Gold</strong></div>
            <span className="pm-promo__ring"><Icon name="star" size={16} /></span>
          </div>
          <div className="pm-track">
            <span className="pm-track__icon"><Icon name="food" size={16} /></span>
            <div className="pm-track__body"><strong>Order on the way</strong><small>Arriving in 12 min</small><span className="pm-bar"><i /></span></div>
          </div>
          <div className="pm-nav">
            {(['home', 'compass', 'sparkle', 'history', 'user'] as const).map((n, i) => <span key={n} className={i === 0 ? 'on' : ''}><Icon name={n} size={17} /></span>)}
          </div>
        </div>
      </div>
      <div className="float-chip float-chip--a" style={vars({ '--c': '#0ea5e9' })}><span><Icon name="ride" size={16} /></span><div><strong>Ride arriving</strong><small>White hatchback · 3 min</small></div></div>
      <div className="float-chip float-chip--b" style={vars({ '--c': '#f5a400' })}><span><Icon name="star" size={16} /></span><div><strong>+40 points</strong><small>Added to Rewards</small></div></div>
      <div className="float-chip float-chip--c" style={vars({ '--c': '#22b8f0' })}><span><Icon name="check" size={16} /></span><div><strong>Parcel delivered</strong><small>PIN verified</small></div></div>
    </div>
  );
}
