import { Link } from 'react-router-dom';
import { ClickMark, Icon } from '@click/ui';
import { CtaBand, PageHero, SectionHead } from '../components/blocks';
import { StoreBadges } from '../components/StoreBadges';
import { PARTNER_BENEFITS, PARTNER_DOCS, PARTNER_FAQ, PARTNER_SHOWCASE, PARTNER_STEPS, PARTNER_TOOLS, PARTNER_TYPES } from '../content/partners';
import { cityList } from '../content/site';
import { PARTNER } from '../lib/config';
import { vars } from '../lib/style';

const FLOW = [
  { icon: 'user', title: 'A customer asks', line: 'Someone nearby orders, books or requests in the Click. app.' },
  { icon: 'flow', title: 'Click. connects', line: 'The request goes straight to you, with the details you need.' },
  { icon: 'check', title: 'You deliver', line: 'Accept, prepare, ride or serve, and keep the customer updated.' },
  { icon: 'wallet', title: 'You get paid', line: 'Earnings and payouts are tracked in your Partner workspace.' },
] as const;

export function PartnersPage() {
  return (
    <>
      <PageHero eyebrow="Click. Partner" title={<>Grow your business with <span className="grad-text">Click.</span></>}
        lead="Click. connects local businesses with the people around them. Partners provide the food, rides, stays and services; Click. brings the customers, the tools and the trust."
        art={<PartnerCard />}>
        <a href={PARTNER.open} className="cta cta--amber">Open Click. Partner <Icon name="right" size={18} /></a>
        <Link to="/contact?topic=become_partner" className="cta cta--ghost-dark">Talk to our team</Link>
      </PageHero>

      <section className="section section--tight" aria-labelledby="access-title">
        <div className="container">
          <h2 id="access-title" className="sr-only">Partner access</h2>
          <div className="access">
            <a href={PARTNER.join} className="access__card access__card--primary reveal">
              <span className="access__icon"><Icon name="plus" size={22} /></span>
              <h3>New to Click.?</h3>
              <p>Sign up with your phone number, choose your business type and get a Partner ID straight away.</p>
              <span className="access__go">Join as a partner <Icon name="right" size={16} /></span>
            </a>
            <a href={PARTNER.open} className="access__card reveal" style={vars({ '--d': '80ms' })}>
              <span className="access__icon"><Icon name="briefcase" size={22} /></span>
              <h3>Already a partner?</h3>
              <p>Open your workspace on the web: orders, bookings, menu or stock, team and payouts.</p>
              <span className="access__go">Open Click. Partner (web) <Icon name="right" size={16} /></span>
            </a>
            <div className="access__card access__card--app reveal" style={vars({ '--d': '160ms' })}>
              <span className="access__icon"><Icon name="phone" size={22} /></span>
              <h3>Partner app on your phone</h3>
              <p>The Android and iPhone apps are on the way. Click. Partner already works in your phone’s browser.</p>
              <StoreBadges web={false} />
            </div>
          </div>
        </div>
      </section>

      <section className="section section--mist">
        <div className="container">
          <SectionHead eyebrow="How it works" title="Click. brings customers to you." lead="You run your business. Click. handles discovery, ordering, updates and support around it." />
          <ol className="pflow">
            {FLOW.map((f, i) => (
              <li key={f.title} className="pflow__step reveal" style={vars({ '--d': `${i * 80}ms` })}>
                <span className="pflow__icon">{i === 1 ? <ClickMark size={26} /> : <Icon name={f.icon} size={22} />}</span>
                <h3>{f.title}</h3><p>{f.line}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <SectionHead eyebrow="Who can join" title="Eleven kinds of business. One partner app." lead="Choose your type when you sign up. The Partner app shapes itself around how your business works." />
          <div className="types">
            {PARTNER_TYPES.map((t, i) => (
              <div key={t.name} className="type reveal" style={vars({ '--d': `${(i % 4) * 60}ms` })}>
                <span className="type__icon"><Icon name={t.icon} size={22} /></span>
                <div><h3>{t.name}</h3><p>{t.line}</p></div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section section--mist">
        <div className="container">
          <SectionHead eyebrow="Why Click." title="More than a listing." />
          <div className="benefits">
            {PARTNER_BENEFITS.map((b, i) => (
              <div key={b.title} className="benefit reveal" style={vars({ '--d': `${i * 80}ms` })}>
                <span className="benefit__icon"><Icon name={b.icon} size={24} /></span><h3>{b.title}</h3><p>{b.line}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section section--dark" aria-labelledby="tools-title">
        <div className="hero-glow hero-glow--soft" aria-hidden="true" />
        <div className="container">
          <SectionHead id="tools-title" eyebrow="The Partner app" title={<span className="h2--light">Everything to run your business on Click.</span>}
            lead="One workspace on your phone or computer, shaped around your type of business." />
          <div className="ptools">
            {PARTNER_TOOLS.map((t, i) => (
              <div key={t.title} className="ptool reveal" style={vars({ '--d': `${i * 60}ms` })}>
                <span className="ptool__icon"><Icon name={t.icon} size={22} /></span><h3>{t.title}</h3><p>{t.line}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <SectionHead center eyebrow="Getting started" title="Live in four steps." />
          <ol className="timeline">
            {PARTNER_STEPS.map((s, i) => (
              <li key={s.title} className="timeline__item reveal" style={vars({ '--d': `${i * 90}ms` })}>
                <span className="timeline__dot">{i + 1}</span><div><h3>{s.title}</h3><p>{s.line}</p></div>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="section section--mist" aria-labelledby="docs-title">
        <div className="container">
          <SectionHead id="docs-title" eyebrow="Be ready" title="What you’ll need for verification." lead="Start without them; you go live once they’re checked. The Partner app shows exactly what your business type needs." />
          <div className="pdocs">
            {PARTNER_DOCS.map((d, i) => (
              <div key={d.type} className="pdoc reveal" style={vars({ '--d': `${(i % 3) * 70}ms` })}>
                <h3><span><Icon name={d.icon} size={18} /></span>{d.type}</h3>
                <ul>{d.docs.map((x) => <li key={x}><Icon name="check" size={14} />{x}</li>)}</ul>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section" aria-labelledby="pfaq-title">
        <div className="container pfaq">
          <SectionHead id="pfaq-title" eyebrow="Questions" title="Partner FAQ" />
          <div className="pfaq__list">
            {PARTNER_FAQ.map((f) => (
              <details key={f.q} className="pfaq__item"><summary>{f.q}<Icon name="chevron" size={18} /></summary><p>{f.a}</p></details>
            ))}
          </div>
        </div>
      </section>

      <section className="section section--tight section--mist" aria-labelledby="network-title">
        <div className="container">
          <div className="network reveal">
            <div>
              <p className="eyebrow">Partner network</p>
              <h2 id="network-title" className="h3">{PARTNER_SHOWCASE.length ? 'Trusted by local businesses' : `Building our partner network in ${cityList()}`}</h2>
              <p>{PARTNER_SHOWCASE.length
                ? 'Some of the businesses serving customers on Click.'
                : 'We’re onboarding our first partners now. Businesses appear here once they’re live and have agreed to be shown.'}</p>
            </div>
            {PARTNER_SHOWCASE.length > 0 && (
              <ul className="logos">
                {PARTNER_SHOWCASE.map((p) => (
                  <li key={p.name} className="logo-tile">
                    {p.logo ? <img src={p.logo} alt={p.name} loading="lazy" /> : <strong>{p.name}</strong>}
                    <small>{p.type} · {p.city}</small>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </section>

      <CtaBand title="Ready to join?" lead="Open Click. Partner and sign up with your phone. You get a Partner ID straight away.">
        <a href={PARTNER.join} className="cta cta--amber">Join as a partner</a>
        <Link to="/faq#partners" className="cta cta--ghost-dark">Partner FAQ</Link>
      </CtaBand>
    </>
  );
}

/** An illustration of the Partner app's home (sample figures, not real data). */
function PartnerCard() {
  return (
    <figure className="partner-card-wrap">
      <div className="partner-card" aria-hidden="true">
        <div className="partner-card__head"><span className="partner-card__logo"><Icon name="food" size={20} /></span><div><strong>Your Kitchen</strong><small>Partner ID · Verified</small></div><span className="live-dot">Open</span></div>
        <div className="partner-card__stats">
          <div><small>Today’s orders</small><strong>12</strong></div>
          <div><small>Rating</small><strong>4.5 ★</strong></div>
          <div><small>Avg. prep</small><strong>15 min</strong></div>
        </div>
        <div className="partner-card__order"><span className="pulse" /><div><strong>New order · 2 items</strong><small>Accept within 2:00</small></div><span className="mini-btn">Accept</span></div>
        <div className="partner-card__order"><Icon name="check" size={16} /><div><strong>Order picked up</strong><small>Rider on the way to the customer</small></div></div>
      </div>
      <figcaption>Illustration of the Click. Partner app</figcaption>
    </figure>
  );
}
