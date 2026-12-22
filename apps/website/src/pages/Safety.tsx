import { Link } from 'react-router-dom';
import { Icon, type IconName } from '@click/ui';
import { CtaBand, PageHero, SectionHead } from '../components/blocks';
import { vars } from '../lib/style';

const PILLARS: { icon: IconName; title: string; points: string[] }[] = [
  { icon: 'lock', title: 'Your account', points: ['Sign in with a one-time code on WhatsApp or SMS: no password to steal or reuse.', 'Click. will never call, message or email you to ask for a code.', 'Sign out of every device and request account deletion from Settings.'] },
  { icon: 'eyeOff', title: 'Your privacy', points: ['Partners never see your phone number; calls and chats go through Click.', 'Your searches stay private to you, and you can clear them any time.', 'You choose which notifications you get. Only essential ones are always on.'] },
  { icon: 'shield', title: 'Verified partners', points: ['Every business is checked by the Click. team before it can go live.', 'Documents that expire, such as licences, are tracked and re-checked.', 'Reviews come only from people who actually ordered or booked.'] },
  { icon: 'ride', title: 'On every trip', points: ['See your driver, vehicle and number plate before you get in.', 'Share your live trip with someone you trust.', 'Reach emergency help (112) and report a problem from the trip screen.'] },
  { icon: 'parcel', title: 'On every delivery', points: ['PIN-verified pickup and drop for parcels.', 'Live tracking from the store or sender to your door.', 'Delivery instructions go straight to the rider, not lost in a chat.'] },
  { icon: 'wallet', title: 'Your money', points: ['Upfront prices before you confirm, with every fee shown.', 'Refunds are recorded on your timeline and land in your Wallet.', 'An invoice for every order and booking, kept in one place.'] },
];

export function SafetyPage() {
  return (
    <>
      <PageHero eyebrow="Trust & safety" title={<>Safe by design,<br /><span className="grad-text">not by fine print.</span></>}
        lead="Safety isn’t a feature we added at the end. It shapes how you sign in, how partners join, how trips run and how your data is handled." />
      <section className="section">
        <div className="container">
          <SectionHead eyebrow="What protects you" title="Six layers of trust." />
          <div className="pillars">
            {PILLARS.map((p, i) => (
              <article key={p.title} className="pillar reveal" style={vars({ '--d': `${(i % 3) * 80}ms` })}>
                <span className="pillar__icon"><Icon name={p.icon} size={24} /></span>
                <h3>{p.title}</h3>
                <ul>{p.points.map((x) => <li key={x}><Icon name="check" size={16} />{x}</li>)}</ul>
              </article>
            ))}
          </div>
        </div>
      </section>
      <section className="section section--mist">
        <div className="container">
          <div className="notice reveal">
            <Icon name="alert" size={26} />
            <div>
              <h2 className="h3">Watch out for fake “Click.” calls and messages</h2>
              <p>Click. will never ask for your sign-in code, card details or bank PIN by phone, WhatsApp or email. If someone does, don’t share anything, and tell us through Help & Support in the app or the <Link to="/contact?topic=customer">contact form</Link>.</p>
            </div>
          </div>
        </div>
      </section>
      <CtaBand title="Something doesn’t feel right?" lead="Report it from Help & Support in the app, or tell us here. In an emergency, call 112.">
        <Link to="/contact?topic=customer" className="cta cta--amber">Contact Click.</Link>
        <Link to="/privacy" className="cta cta--ghost-dark">Privacy policy</Link>
      </CtaBand>
    </>
  );
}
