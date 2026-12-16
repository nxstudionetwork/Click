import { useId } from 'react';
import { Icon, type IconName } from '@click/ui';
import { CUSTOMER } from '../lib/config';
import { vars } from '../lib/style';

/** Buddy's mark, the same orb the Click. app uses (apps/customer/src/components/shell/BuddyMark.tsx). */
export function BuddyMark({ size = 48 }: { size?: number }) {
  const id = useId().replace(/:/g, '');
  return (
    <svg className="buddy-mark" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <defs>
        <linearGradient id={`bm-g-${id}`} x1="6" y1="4" x2="42" y2="44" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#22d3ee" />
          <stop offset=".45" stopColor="#4f5bff" />
          <stop offset="1" stopColor="#a855f7" />
        </linearGradient>
        <radialGradient id={`bm-h-${id}`} cx=".32" cy=".26" r=".6">
          <stop offset="0" stopColor="#fff" stopOpacity=".55" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle className="buddy-mark__glow" cx="24" cy="24" r="22" fill={`url(#bm-g-${id})`} opacity=".28" />
      <circle cx="24" cy="24" r="18.5" fill={`url(#bm-g-${id})`} />
      <circle cx="24" cy="24" r="18.5" fill={`url(#bm-h-${id})`} />
      <circle cx="24" cy="24" r="18.5" fill="none" stroke="rgb(255 255 255 / 55%)" strokeWidth="1.5" />
      <g className="buddy-mark__eyes" fill="#fff">
        <rect x="16.2" y="19" width="4.2" height="7.4" rx="2.1" />
        <rect x="27.6" y="19" width="4.2" height="7.4" rx="2.1" />
      </g>
      <path d="M19 30.2c2.9 2.6 7.1 2.6 10 0" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" />
      <path className="buddy-mark__spark" d="M38.5 7.5l1.1 2.6 2.6 1.1-2.6 1.1-1.1 2.6-1.1-2.6-2.6-1.1 2.6-1.1z" fill="#fbbf24" />
    </svg>
  );
}

const CAN: { icon: IconName; title: string; line: string }[] = [
  { icon: 'search', title: 'Find anything on Click.', line: 'Food, rides, stays, shows and services, from one question.' },
  { icon: 'route', title: 'Plan trips and events', line: 'A weekend away or a party for 30: Buddy puts the plan together.' },
  { icon: 'parcel', title: 'Keep track for you', line: 'Where your order, ride or parcel is, without digging through screens.' },
  { icon: 'mic', title: 'Type or speak', line: 'In English, Hindi or Telugu, in script or romanised.' },
];

/**
 * Buddy on the website: what it is and an example of asking it for help. The live assistant is inside the Click. app
 * (it needs your account and location), so the chat here is a labelled example and the button opens Buddy in the app.
 */
export function BuddySection() {
  return (
    <section className="section section--buddy" id="buddy" aria-labelledby="buddy-title">
      <div className="container buddy">
        <div className="buddy__copy">
          <p className="eyebrow eyebrow--dark"><BuddyMark size={22} /> Meet Buddy</p>
          <h2 id="buddy-title" className="h2 h2--light">Just ask. <span className="grad-text">Buddy finds the way.</span></h2>
          <p className="lead lead--dark">Buddy is the intelligent assistant inside Click. Ask in your own words and Buddy helps you discover services, plan what’s next and get things done across Click. It always asks before acting, and never pays on your behalf.</p>
          <ul className="buddy__can">
            {CAN.map((c, i) => (
              <li key={c.title} className="reveal" style={vars({ '--d': `${i * 70}ms` })}>
                <span><Icon name={c.icon} size={18} /></span><div><strong>{c.title}</strong><small>{c.line}</small></div>
              </li>
            ))}
          </ul>
          <div className="hero-actions">
            <a href={CUSTOMER.buddy} className="cta cta--amber cta--lg">Try Buddy in Click. <Icon name="right" size={18} /></a>
          </div>
        </div>

        <figure className="buddy-chat reveal reveal--scale" aria-label="Example conversation with Buddy">
          <div className="buddy-chat__head"><BuddyMark size={34} /><div><strong>Buddy</strong><small>Your Click. assistant</small></div><span className="buddy-chat__tag">Example</span></div>
          <div className="buddy-chat__body">
            <p className="bc bc--me" style={vars({ '--i': 0 })}>Find a hotel in Hyderabad this weekend with breakfast</p>
            <p className="bc bc--typing" style={vars({ '--i': 1 })} aria-hidden="true"><i /><i /><i /></p>
            <div className="bc bc--buddy" style={vars({ '--i': 2 })}>
              <p>Here are stays in Hyderabad for Saturday to Sunday with breakfast included. Want me to sort them by price?</p>
              <div className="bc__cards">
                <span><Icon name="hotel" size={16} />Stays · breakfast included</span>
                <span><Icon name="compare" size={16} />Compare side by side</span>
              </div>
            </div>
            <p className="bc bc--me" style={vars({ '--i': 3 })}>Yes, under ₹4,000 a night</p>
            <p className="bc bc--buddy bc--short" style={vars({ '--i': 4 })}>Done. I’ve filtered them. Tap one to see rooms, then book in Click.</p>
          </div>
          <div className="buddy-chat__input" aria-hidden="true"><span>Ask Buddy anything…</span><Icon name="mic" size={18} /></div>
        </figure>
      </div>
    </section>
  );
}
