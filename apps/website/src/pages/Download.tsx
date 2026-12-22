import { Link } from 'react-router-dom';
import { ClickMark, Icon } from '@click/ui';
import { SectionHead } from '../components/blocks';
import { QrCode } from '../components/QrCode';
import { StoreBadges, storesPending } from '../components/StoreBadges';
import { CUSTOMER, PARTNER } from '../lib/config';
import { vars } from '../lib/style';

const INSTALL = [
  { title: 'On Android (Chrome)', steps: ['Open Click. on your phone', 'Tap the ⋮ menu', 'Choose “Add to Home screen”'] },
  { title: 'On iPhone (Safari)', steps: ['Open Click. on your phone', 'Tap the Share button', 'Choose “Add to Home Screen”'] },
];

export function DownloadPage() {
  return (
    <>
      <section className="page-hero dl-hero">
        <div className="hero-glow" aria-hidden="true" />
        <div className="container dl-hero__inner">
          <div className="dl-hero__copy">
            <p className="eyebrow eyebrow--dark">Get the app</p>
            <h1 className="display">Click.<br /><span className="grad-text">on every phone.</span></h1>
            <p className="lead lead--dark">
              {storesPending
                ? 'The Android and iPhone apps are on their way. Until then, Click. runs in your browser on any phone or computer, with the same account.'
                : 'Get Click. for Android or iPhone, or use it in your browser on any phone or computer, with the same account.'}
            </p>
            <StoreBadges dark />
            <p className="dl-hero__links"><Link to="/signup?next=app">Create an account</Link><span aria-hidden="true">·</span><Link to="/login?next=app">Log in</Link></p>
          </div>
          <div className="dl-card">
            <div className="dl-card__head"><ClickMark size={30} /><div><strong>Scan to open Click.</strong><small>Point your phone’s camera here</small></div></div>
            <QrCode value={CUSTOMER.home} label="QR code that opens Click. on your phone" />
            <a href={CUSTOMER.home} className="cta cta--block">Open Click. on the web <Icon name="right" size={16} /></a>
          </div>
        </div>
      </section>

      <section className="section section--mist">
        <div className="container">
          <SectionHead eyebrow="Add to home screen" title="Make it feel like an app." lead="Two taps put Click. on your home screen, full screen, with its own icon." />
          <div className="install">
            {INSTALL.map((d, i) => (
              <div key={d.title} className="install__card reveal" style={vars({ '--d': `${i * 90}ms` })}>
                <h3>{d.title}</h3>
                <ol>{d.steps.map((s, n) => <li key={s}><span>{n + 1}</span>{s}</li>)}</ol>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section section--tight">
        <div className="container">
          <div className="partner-strip reveal">
            <span className="partner-strip__icon"><Icon name="store" size={26} /></span>
            <div><h2 className="h3">Run a business?</h2><p>Restaurants, drivers, shops, hotels and other partners use the Click. Partner app for orders, bookings and payouts.</p></div>
            <div className="partner-strip__actions">
              <a href={PARTNER.open} className="cta">Open Click. Partner</a>
              <Link to="/partners" className="btn-link">About partnering</Link>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
