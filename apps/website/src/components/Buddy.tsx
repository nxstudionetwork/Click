import { useId, useState, type FormEvent } from 'react';
import { Icon, type IconName } from '@click/ui';
import { CUSTOMER } from '../lib/config';
import { vars } from '../lib/style';

/**
 * Buddy's mark: a glassy rounded tile with a four-point spark (the universal sign for an AI assistant) and a small
 * orbiting dot, in the Click. blue-to-violet. Reads clearly from 16px favicons to large hero art.
 */
export function BuddyMark({ size = 48 }: { size?: number }) {
  const id = useId().replace(/:/g, '');
  return (
    <svg className="buddy-mark" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <defs>
        <linearGradient id={`bm-g-${id}`} x1="4" y1="4" x2="44" y2="44" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#38bdf8" />
          <stop offset=".5" stopColor="#4f46e5" />
          <stop offset="1" stopColor="#9333ea" />
        </linearGradient>
        <linearGradient id={`bm-s-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity=".38" />
          <stop offset=".55" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect className="buddy-mark__glow" x="1" y="1" width="46" height="46" rx="15" fill={`url(#bm-g-${id})`} opacity=".25" />
      <rect x="4" y="4" width="40" height="40" rx="13" fill={`url(#bm-g-${id})`} />
      <rect x="4" y="4" width="40" height="40" rx="13" fill={`url(#bm-s-${id})`} />
      <rect x="4.6" y="4.6" width="38.8" height="38.8" rx="12.4" fill="none" stroke="rgb(255 255 255 / 35%)" strokeWidth="1.2" />
      <path className="buddy-mark__spark" d="M22 11.5c.9 5.6 3.4 8.1 9 9-5.6.9-8.1 3.4-9 9-.9-5.6-3.4-8.1-9-9 5.6-.9 8.1-3.4 9-9Z" fill="#fff" />
      <path d="M32.5 27.5c.45 2.6 1.4 3.55 4 4-2.6.45-3.55 1.4-4 4-.45-2.6-1.4-3.55-4-4 2.6-.45 3.55-1.4 4-4Z" fill="#fde68a" />
      <circle className="buddy-mark__dot" cx="33.5" cy="13.5" r="2" fill="#fff" opacity=".9" />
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
          <AskBuddyForm />
        </figure>
      </div>
    </section>
  );
}

/** A real question box: it opens Buddy in the Click. app with the question, which Buddy answers once signed in. */
function AskBuddyForm() {
  const [q, setQ] = useState('');
  const go = (e: FormEvent) => {
    e.preventDefault();
    const text = q.trim();
    window.location.assign(text ? `${CUSTOMER.buddy}?q=${encodeURIComponent(text.slice(0, 300))}` : CUSTOMER.buddy);
  };
  return (
    <form className="buddy-chat__input buddy-ask" onSubmit={go} role="search" aria-label="Ask Buddy in the Click. app">
      <label htmlFor="buddy-q" className="sr-only">Ask Buddy</label>
      <input id="buddy-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask Buddy anything…" maxLength={300} autoComplete="off" />
      <button type="submit" aria-label="Ask Buddy in the Click. app"><Icon name="send" size={18} /></button>
    </form>
  );
}
