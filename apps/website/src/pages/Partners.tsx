import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { CtaBand, PageHero, SectionHead } from '../components/blocks';
import { PARTNER_BENEFITS, PARTNER_STEPS, PARTNER_TYPES } from '../content/partners';
import { partnerLink } from '../lib/config';
import { vars } from '../lib/style';

export function PartnersPage() {
  return (
    <>
      <PageHero eyebrow="Click. Partner" title={<>Grow your business with <span className="grad-text">Click.</span></>}
        lead="Join the platform your customers already use for everything else. Sign up with your phone, get verified, and start receiving orders and bookings."
        art={<PartnerCard />}>
        <a href={partnerLink('/')} className="cta cta--amber">Become a partner <Icon name="right" size={18} /></a>
        <Link to="/contact?topic=become_partner" className="cta cta--ghost-dark">Talk to our team</Link>
      </PageHero>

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

      <CtaBand title="Ready to join?" lead="Open the Click. Partner app and sign up with your phone. You get a Partner ID straight away.">
        <a href={partnerLink('/')} className="cta cta--amber">Open Click. Partner</a>
        <Link to="/faq#partners" className="cta cta--ghost-dark">Partner FAQ</Link>
      </CtaBand>
    </>
  );
}

function PartnerCard() {
  return (
    <div className="partner-card" aria-hidden="true">
      <div className="partner-card__head"><span className="partner-card__logo"><Icon name="food" size={20} /></span><div><strong>Your Kitchen</strong><small>CLK-PT-000042 · Verified</small></div><span className="live-dot">Open</span></div>
      <div className="partner-card__stats">
        <div><small>Today’s orders</small><strong>38</strong></div>
        <div><small>Rating</small><strong>4.6 ★</strong></div>
        <div><small>Avg. prep</small><strong>14 min</strong></div>
      </div>
      <div className="partner-card__order"><span className="pulse" /><div><strong>New order · 2 items</strong><small>Accept within 2:00</small></div><span className="mini-btn">Accept</span></div>
      <div className="partner-card__order"><Icon name="check" size={16} /><div><strong>Order picked up</strong><small>Rider on the way to the customer</small></div></div>
    </div>
  );
}
