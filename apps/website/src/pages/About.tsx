import { Link } from 'react-router-dom';
import { ClickMark, Icon, type IconName } from '@click/ui';
import { PageHero, SectionHead } from '../components/blocks';
import { initials } from '../auth/AuthProvider';
import { PRINCIPLES, TEAM } from '../content/team';
import { COMPANY, cityList } from '../content/site';
import { vars } from '../lib/style';

const VISION: { icon: IconName; tag: string; title: string; line: string }[] = [
  { icon: 'phone', tag: 'Today', title: 'An app', line: `One app for everyday needs, live in ${cityList()}.` },
  { icon: 'flow', tag: 'Growing', title: 'A platform', line: 'Customers, partners and businesses connected in one place.' },
  { icon: 'globe', tag: 'The vision', title: 'An ecosystem', line: 'Everything a city offers, one Click. away, in city after city.' },
];

export function AboutPage() {
  return (
    <>
      <PageHero eyebrow={`About Click. · A startup by ${COMPANY.parent}`} title={<>Everyday life,<br /><span className="grad-text">without the juggling.</span></>}
        lead="Click. is a young startup and a venture of IFX Group. We’re building one platform that connects people with the businesses and service partners around them.">
        <a href="#team" className="cta cta--amber">Meet the team</a>
        <a href="#careers" className="cta cta--ghost-dark">Join Click.</a>
      </PageHero>

      <section className="section" aria-labelledby="story-title">
        <div className="container split">
          <div className="reveal">
            <p className="eyebrow">Our story</p>
            <h2 id="story-title" className="h2">City life shouldn’t need a dozen apps.</h2>
          </div>
          <div className="prose reveal">
            <p>Most of us switch between separate apps for food, groceries, rides, parcels, tickets and help at home, each with its own login and its own way of doing things. The local businesses behind them juggle just as much.</p>
            <p>Click. brings them together. People get one familiar place to find, order, book and track. Local partners get one way to reach customers across everything they need.</p>
            <p>We’re starting carefully, city by city, because a platform people rely on every day has to work every day.</p>
          </div>
        </div>
      </section>

      <section className="section section--dark" aria-labelledby="vision-title">
        <div className="hero-glow hero-glow--soft" aria-hidden="true" />
        <div className="container">
          <div className="vision reveal">
            <p className="eyebrow">Vision</p>
            <h2 id="vision-title" className="vision__line">Click. starts with an app.<br /><span className="grad-text">The vision is an ecosystem.</span></h2>
          </div>
          <ol className="vision__path">
            {VISION.map((v, i) => (
              <li key={v.title} className="reveal" style={vars({ '--d': `${i * 110}ms` })}>
                <span className="vision__icon"><Icon name={v.icon} size={22} /></span>
                <small>{v.tag}</small><h3>{v.title}</h3><p>{v.line}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="section" id="team" aria-labelledby="team-title">
        <div className="container">
          <SectionHead id="team-title" eyebrow="Our Team" title="The people building Click." lead="A small team that likes to build things properly." />
          <div className="people">
            {TEAM.map((p, i) => (
              <article key={p.name} className="person reveal" style={vars({ '--d': `${i * 70}ms` })}>
                {p.photo ? <img src={p.photo} alt={p.name} loading="lazy" width={96} height={96} /> : <span className="person__mono" aria-hidden="true">{initials(p.name)}</span>}
                <h3>{p.name}</h3>
                <p className="person__role">{p.role}</p>
                <p>{p.line}</p>
                {p.linkedin && <a href={p.linkedin} className="arrow-link" rel="noopener noreferrer" target="_blank">LinkedIn<Icon name="right" size={16} /></a>}
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="section section--mist" aria-labelledby="venture-title">
        <div className="container">
          <div className="venture reveal">
            <ClickMark size={64} />
            <div>
              <p className="eyebrow">A venture of {COMPANY.parent}</p>
              <h2 id="venture-title" className="h3">A startup, backed by {COMPANY.parent}.</h2>
              <p>Click. is built as an independent startup within {COMPANY.parent}: a small team with the freedom to move quickly and the backing to do things properly.</p>
            </div>
          </div>
          <div className="principles">
            {PRINCIPLES.map((p, i) => (
              <div key={p.title} className="principle reveal" style={vars({ '--d': `${i * 70}ms` })}><span>{String(i + 1).padStart(2, '0')}</span><h3>{p.title}</h3><p>{p.line}</p></div>
            ))}
          </div>
        </div>
      </section>

      <section className="section" id="careers" aria-labelledby="careers-title">
        <div className="container">
          <div className="join reveal">
            <div>
              <p className="eyebrow">Careers</p>
              <h2 id="careers-title" className="h2">Join Click.</h2>
              <p className="lead">Want to build something people use every day? Tell us what you do best, whether that’s engineering, design, operations, partnerships or support. We read every message.</p>
            </div>
            <div className="join__actions">
              <Link to="/contact?topic=careers" className="cta cta--lg">Join Click. <Icon name="right" size={18} /></Link>
              <small>Opens the contact form with “Careers” selected.</small>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
