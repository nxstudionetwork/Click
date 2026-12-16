import { useEffect, useRef, useState } from 'react';
import { ClickMark, Icon, type IconName } from '@click/ui';
import { SERVICES } from '../content/services';
import { vars } from '../lib/style';

export const DEMO_STEPS: { id: string; icon: IconName; title: string; line: string }[] = [
  { id: 'open', icon: 'phone', title: 'Open', line: 'Sign in with your number and a one-time code. Your addresses and preferences are ready.' },
  { id: 'discover', icon: 'search', title: 'Discover', line: 'Search once across food, stores, rides, stays, shows and services near you.' },
  { id: 'connect', icon: 'flow', title: 'Connect', line: 'Click. sends your order or booking straight to a verified local partner.' },
  { id: 'experience', icon: 'route', title: 'Experience', line: 'Follow it live, get help in the app, and find it later in one timeline.' },
];

const DURATION = 4200;
const TILES = ['food', 'groceries', 'rides', 'shopping', 'parcels', 'movies', 'hotels'].map((id) => SERVICES.find((s) => s.id === id)!);

/**
 * "How Click. works" as a self-playing walkthrough of the app: four screens built in HTML/CSS (sharp, tiny, and always in
 * step with the product's look). It plays only while on screen, pauses on hover or focus, honours reduced motion, and the
 * step buttons let anyone go through it at their own pace.
 */
export function AppDemo() {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [visible, setVisible] = useState(false);
  const [held, setHeld] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) setPlaying(false);
    const el = root.current;
    if (!el || !('IntersectionObserver' in window)) { setVisible(true); return; }
    const io = new IntersectionObserver(([e]) => setVisible(!!e?.isIntersecting), { threshold: 0.3 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const running = playing && visible && !held;
  useEffect(() => {
    if (!running) return;
    const t = setTimeout(() => setStep((s) => (s + 1) % DEMO_STEPS.length), DURATION);
    return () => clearTimeout(t);
  }, [running, step]);

  return (
    <div ref={root} className={`demo ${running ? 'demo--running' : ''}`} style={vars({ '--dur': `${DURATION}ms` })}
      onMouseEnter={() => setHeld(true)} onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setHeld(false); }}>
      <ol className="demo__steps">
        {DEMO_STEPS.map((s, i) => (
          <li key={s.id}>
            <button type="button" className={`demo__step ${i === step ? 'demo__step--on' : ''} ${i < step ? 'demo__step--done' : ''}`}
              aria-current={i === step ? 'step' : undefined} onClick={() => setStep(i)}>
              <span className="demo__num"><Icon name={s.icon} size={20} /></span>
              <span className="demo__text"><strong><span className="demo__n">{String(i + 1).padStart(2, '0')} · </span>{s.title}</strong><small>{s.line}</small></span>
              <span className="demo__bar" aria-hidden="true"><i key={`${step}-${running}`} /></span>
            </button>
          </li>
        ))}
      </ol>

      <div className="demo__stage">
        <div className="phone-stage phone-stage--demo">
          <div className="phone phone--still">
            <div className="phone__notch" />
            <div className="phone__screen demo__screen" aria-live="polite">
              <div className="pm-status"><span>9:41</span><span className="pm-status__icons"><i /><i /><i /></span></div>
              <Screen key={step} step={step} />
            </div>
          </div>
        </div>
        <p className="demo__caption" aria-hidden="true"><strong>{DEMO_STEPS[step]!.title}.</strong> {DEMO_STEPS[step]!.line}</p>
        <button type="button" className="demo__toggle" onClick={() => setPlaying((p) => !p)} aria-pressed={!playing}>
          <Icon name={playing ? 'clock' : 'play'} size={16} />{playing ? 'Pause walkthrough' : 'Play walkthrough'}
        </button>
      </div>
    </div>
  );
}

function Screen({ step }: { step: number }) {
  if (step === 0) return (
    <div className="ds ds--open">
      <div className="pm-head"><ClickMark size={26} /><div className="pm-loc"><small>Deliver to</small><strong>Home <Icon name="chevron" size={12} /></strong></div><span className="pm-bell"><Icon name="bell" size={16} /></span></div>
      <p className="ds__hello">Good evening 👋<br /><b>What do you need today?</b></p>
      <div className="pm-search"><Icon name="search" size={14} /><span>Search food, rides, stores…</span></div>
      <div className="pm-grid">
        {TILES.map((s, i) => <div key={s.id} className="pm-tile ds-pop" style={vars({ '--c': s.color, '--i': i })}><span><Icon name={s.icon} size={16} /></span>{s.name}</div>)}
        <div className="pm-tile ds-pop" style={vars({ '--c': '#2f3cff', '--i': 7 })}><span><Icon name="grid" size={16} /></span>More</div>
      </div>
      <div className="ds-signin"><Icon name="lock" size={14} /> Signed in with a one-time code</div>
    </div>
  );
  if (step === 1) return (
    <div className="ds">
      <div className="pm-search pm-search--on"><Icon name="search" size={14} /><span className="ds-type">dinner near me</span></div>
      <div className="ds-chips">{['Veg', 'Fast delivery', 'Top picks'].map((c) => <span key={c}>{c}</span>)}</div>
      {[['food', '#f76b1c', 'Kitchens near you', 'Delivery · open now'], ['grocery', '#2fbf68', 'Stores with essentials', 'Delivery slots today'], ['ride', '#0ea5e9', 'A ride there instead', 'Bike, auto or cab'], ['film', '#e5294b', 'Shows tonight', 'Pick your seat']].map(([icon, color, a, b], i) => (
        <div key={a} className="ds-row ds-pop" style={vars({ '--c': color!, '--i': i + 1 })}>
          <span className="ds-row__icon"><Icon name={icon as IconName} size={16} /></span>
          <div><strong>{a}</strong><small>{b}</small></div><Icon name="right" size={14} />
        </div>
      ))}
    </div>
  );
  if (step === 2) return (
    <div className="ds">
      <p className="ds__title">Confirm your order</p>
      <div className="ds-card ds-pop" style={vars({ '--i': 0 })}>
        <span className="ds-row__icon" style={vars({ '--c': '#f76b1c' })}><Icon name="food" size={16} /></span>
        <div><strong>Partner kitchen</strong><small>Verified partner · 2 items</small></div>
      </div>
      <div className="ds-card ds-pop" style={vars({ '--i': 1 })}><Icon name="pin" size={16} /><div><strong>Home</strong><small>Saved address</small></div></div>
      <div className="ds-card ds-pop" style={vars({ '--i': 2 })}><Icon name="wallet" size={16} /><div><strong>Pay on delivery</strong><small>Or use Click. Wallet credit</small></div></div>
      <div className="ds-cta ds-pop" style={vars({ '--i': 3 })}>Place order <Icon name="right" size={14} /></div>
      <div className="ds-sent ds-pop" style={vars({ '--i': 5 })}><Icon name="check" size={14} /> Sent to the partner</div>
    </div>
  );
  return (
    <div className="ds">
      <p className="ds__title">Your order</p>
      <div className="ds-map" aria-hidden="true"><span className="ds-map__route" /><span className="ds-map__dot" /><span className="ds-map__home"><Icon name="home" size={14} /></span></div>
      <ol className="ds-track">
        {['Accepted by partner', 'Being prepared', 'On the way', 'Delivered'].map((t, i) => (
          <li key={t} className={`ds-pop ${i < 3 ? 'on' : ''}`} style={vars({ '--i': i })}><span />{t}</li>
        ))}
      </ol>
      <div className="ds-card ds-pop" style={vars({ '--i': 4 })}><Icon name="help" size={16} /><div><strong>Need help?</strong><small>Chat with Click. support</small></div></div>
    </div>
  );
}
