import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { CtaBand, PageHero, SectionHead } from '../components/blocks';
import { PhoneMockup } from '../components/PhoneMockup';
import { QrCode } from '../components/QrCode';
import { StoreBadges, storesPending } from '../components/StoreBadges';
import { appLink, partnerLink } from '../lib/config';
import { vars } from '../lib/style';

const INSTALL = [
  { title: 'On Android (Chrome)', steps: ['Open Click. on your phone', 'Tap the ⋮ menu', 'Choose “Add to Home screen”'] },
  { title: 'On iPhone (Safari)', steps: ['Open Click. on your phone', 'Tap the Share button', 'Choose “Add to Home Screen”'] },
];

export function DownloadPage() {
  return (
    <>
      <PageHero eyebrow="Get the app" title={<>Click. is ready<br /><span className="grad-text">wherever you are.</span></>}
        lead={`Use Click. in your browser today, on any phone or computer. Add it to your home screen and it opens like an app.${storesPending ? ' Android and iPhone apps are on the way.' : ''}`}
        art={<PhoneMockup />}>
        <a href={appLink('/')} className="cta cta--amber">Open Click. on the web <Icon name="right" size={18} /></a>
        <Link to="/signup" className="cta cta--ghost-dark">Create an account</Link>
      </PageHero>

      <section className="section">
        <div className="container">
          <div className="download reveal">
            <div className="download__copy">
              <p className="eyebrow">On your phone</p>
              <h2 className="h2">Scan, sign in, done.</h2>
              <p className="lead">Point your phone’s camera at the code to open Click. Sign in with your number and you’re ready.</p>
              <StoreBadges />
            </div>
            <div className="download__qr"><QrCode value={appLink('/')} label="QR code that opens Click. on your phone" /><span>Opens Click. on your phone</span></div>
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

      <section className="section">
        <div className="container">
          <div className="partner-strip reveal">
            <span className="partner-strip__icon"><Icon name="store" size={26} /></span>
            <div><h2 className="h3">Run a business?</h2><p>The Click. Partner app is where restaurants, drivers, shops and other partners manage orders, bookings and payouts.</p></div>
            <a href={partnerLink('/')} className="cta">Open Click. Partner</a>
          </div>
        </div>
      </section>

      <CtaBand title="One account for all of it." lead="Create your Click. account now. Everything you set up works on the web and in the apps.">
        <Link to="/signup" className="cta cta--amber">Create your account</Link>
      </CtaBand>
    </>
  );
}
