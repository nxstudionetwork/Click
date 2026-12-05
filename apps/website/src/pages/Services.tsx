import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { CtaBand, Glyph, PageHero, SectionHead } from '../components/blocks';
import { CONNECTED, GROUPS, SERVICES, photoSrc, photoSrcSet } from '../content/services';
import { appLink, CUSTOMER } from '../lib/config';
import { vars } from '../lib/style';

export function ServicesPage() {
  return (
    <>
      <PageHero eyebrow="What you can do" title={<>A lot of everyday.<br /><span className="grad-text">One app.</span></>}
        lead="Everything on Click. is provided by independent local partners, and works with the same account, addresses, wallet and rewards. Click. connects you with them.">
        <a href={CUSTOMER.home} className="cta cta--amber">Use Click. <Icon name="right" size={18} /></a>
        <Link to="/signup" className="cta cta--ghost-dark">Create an account</Link>
      </PageHero>

      <nav className="jump container" aria-label="Service groups">
        {GROUPS.map((g) => <a key={g.id} href={`#${g.id}`} className="jump__link">{g.title}</a>)}
      </nav>

      {GROUPS.map((g, gi) => (
        <section key={g.id} id={g.id} className={`section ${gi % 2 ? 'section--mist' : ''}`} aria-labelledby={`${g.id}-title`}>
          <div className="container">
            <SectionHead id={`${g.id}-title`} eyebrow={`0${gi + 1}`} title={g.title} lead={g.blurb} />
            <div className="svc-grid">
              {SERVICES.filter((s) => s.group === g.id).map((s, i) => (
                <article key={s.id} id={s.id} className={`svc-card reveal ${s.photo ? 'svc-card--photo' : ''}`} style={vars({ '--c': s.color, '--d': `${i * 70}ms` })}>
                  {s.photo && (
                    <div className="svc-card__media">
                      <img src={photoSrc(s.photo, 640)} srcSet={photoSrcSet(s.photo)} sizes="(max-width: 760px) 100vw, 33vw" alt="" loading="lazy" decoding="async" />
                    </div>
                  )}
                  <div className="svc-card__body">
                    <Glyph icon={s.icon} color={s.color} />
                    <h3>{s.name}</h3>
                    <p className="svc-card__line">{s.line}</p>
                    <p>{s.detail}</p>
                    <a href={appLink(s.appPath)} className="arrow-link" aria-label={`Open ${s.name} in Click`}>Open {s.name}<Icon name="right" size={16} /></a>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </section>
      ))}

      <section className="section section--dark">
        <div className="hero-glow hero-glow--soft" aria-hidden="true" />
        <div className="container">
          <SectionHead eyebrow="Included with every service" title={<span className="h2--light">The parts you never have to set up twice.</span>} />
          <div className="feature-grid">
            {CONNECTED.map((c, i) => (
              <div key={c.id} className="feature reveal" style={vars({ '--d': `${i * 50}ms` })}><Glyph icon={c.icon} color={c.color} /><h3>{c.name}</h3><p>{c.line}</p></div>
            ))}
          </div>
        </div>
      </section>

      <CtaBand title="Have a business that belongs here?" lead="Restaurants, shops, drivers, professionals, hotels and more can join Click. and reach customers across every service.">
        <Link to="/partners" className="cta cta--amber">Partner with Click.</Link>
      </CtaBand>
    </>
  );
}
