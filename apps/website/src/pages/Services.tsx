import { Link } from 'react-router-dom';
import { Icon, type IconName } from '@click/ui';
import { CtaBand, Glyph, PageHero, SectionHead } from '../components/blocks';
import { BuddyMark } from '../components/Buddy';
import { ServiceOrbit } from '../components/ServiceOrbit';
import { CONNECTED, GROUPS, SERVICES, photoSrc, photoSrcSet } from '../content/services';
import { cityList } from '../content/site';
import { appLink, CUSTOMER } from '../lib/config';
import { vars } from '../lib/style';

export function ServicesPage() {
  return (
    <>
      <PageHero eyebrow="What you can do" title={<>A lot of everyday.<br /><span className="grad-text">One app.</span></>}
        lead="Everything on Click. is provided by independent local partners, and works with the same account, addresses, wallet and rewards. Click. connects you with them."
        art={<ServiceOrbit />}>
        <a href={CUSTOMER.home} className="cta cta--amber">Use Click. <Icon name="right" size={18} /></a>
        <Link to="/signup" className="cta cta--ghost-dark">Create an account</Link>
      </PageHero>

      <nav className="xnav" aria-label="Jump to a service">
        <div className="container xnav__inner">
          {SERVICES.map((sv) => (
            <a key={sv.id} href={`#${sv.id}`} className="xnav__chip" style={vars({ '--c': sv.color })}><span><Icon name={sv.icon} size={16} /></span>{sv.name}</a>
          ))}
        </div>
      </nav>

      <DayWithClick />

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

      <Plans />
      <AskBuddy />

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

const DAY: { time: string; icon: IconName; title: string; line: string; id: string }[] = [
  { time: '8:00', icon: 'ride', title: 'Ride to work', line: 'Book a cab, auto or bike with the fare up front.', id: 'rides' },
  { time: '11:30', icon: 'grocery', title: 'Restock the kitchen', line: 'Groceries from the store down the road.', id: 'groceries' },
  { time: '14:00', icon: 'parcel', title: 'Send a parcel', line: 'Picked up and handed over with a PIN.', id: 'parcels' },
  { time: '18:30', icon: 'wrench', title: 'Fix that tap', line: 'A verified plumber, at a time that suits you.', id: 'services' },
  { time: '20:00', icon: 'food', title: 'Dinner in', line: 'From the kitchen you love, tracked to the door.', id: 'food' },
  { time: '21:30', icon: 'film', title: 'A late show', line: 'Seats booked, ticket in Activity.', id: 'movies' },
];

/** "A day with Click.": the services in the order people actually use them. */
function DayWithClick() {
  return (
    <section className="section section--tight" aria-labelledby="day-title">
      <div className="container">
        <SectionHead id="day-title" eyebrow="A day with Click." title="One app, from morning to midnight." lead={`What a normal day in ${cityList()} can look like, all from one account.`} />
        <ol className="day">
          {DAY.map((d, i) => (
            <li key={d.time} className="day__step reveal" style={vars({ '--d': `${i * 70}ms` })}>
              <a href={`#${d.id}`}>
                <time>{d.time}</time>
                <span className="day__icon"><Icon name={d.icon} size={20} /></span>
                <strong>{d.title}</strong>
                <small>{d.line}</small>
              </a>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

const PLANS: { title: string; line: string; uses: string[]; ask: string }[] = [
  { title: 'A weekend away', line: 'Bus or train there, a stay with breakfast, a ride from the station.', uses: ['travel', 'hotels', 'rides'], ask: 'Plan a weekend trip for two' },
  { title: 'A birthday at home', line: 'Cake and food delivered, decor and a cleaner booked for the morning after.', uses: ['food', 'events', 'services'], ask: 'Plan a birthday party for 20 at home' },
  { title: 'Moving in', line: 'Groceries, a plumber, an electrician and parcels from your old place.', uses: ['groceries', 'services', 'parcels'], ask: 'I just moved in, help me set up' },
  { title: 'A night out', line: 'Movie tickets, dinner before and a ride home after.', uses: ['movies', 'food', 'rides'], ask: 'Plan a movie night out' },
];

/** Plans that combine services: what "connected" means in practice. */
function Plans() {
  const byId = (id: string) => SERVICES.find((x) => x.id === id);
  return (
    <section className="section" aria-labelledby="plans-title">
      <div className="container">
        <SectionHead id="plans-title" eyebrow="Better together" title="Plans, not just orders." lead="Because everything shares one account, one wallet and one Activity timeline, bigger plans take a few taps." />
        <div className="plans">
          {PLANS.map((p, i) => (
            <article key={p.title} className="plan reveal" style={vars({ '--d': `${i * 70}ms` })}>
              <ul className="plan__uses" aria-label="Uses">
                {p.uses.map((u) => { const sv = byId(u); return sv ? <li key={u} style={vars({ '--c': sv.color })} title={sv.name}><Icon name={sv.icon} size={18} /><span className="sr-only">{sv.name}</span></li> : null; })}
              </ul>
              <h3>{p.title}</h3>
              <p>{p.line}</p>
              <a href={`${CUSTOMER.buddy}?q=${encodeURIComponent(p.ask)}`} className="arrow-link">Ask Buddy to plan it<Icon name="right" size={16} /></a>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

const ASKS = ['Biryani near me under ₹300', 'A cab to the airport at 5 am', 'An electrician today evening', 'Hotels in Mumbai this weekend', 'Where is my parcel?', 'Movies tonight in Telugu'];

/** Buddy prompts to try, opening Buddy in the app with the question ready. */
function AskBuddy() {
  return (
    <section className="section section--tight" aria-labelledby="ask-title">
      <div className="container">
        <div className="askb reveal">
          <BuddyMark size={56} />
          <div className="askb__copy">
            <h2 id="ask-title" className="h3">Not sure where to start? Ask Buddy.</h2>
            <p>Type or speak in English, Hindi or Telugu. Try one of these:</p>
          </div>
          <ul className="askb__list">
            {ASKS.map((a) => <li key={a}><a href={`${CUSTOMER.buddy}?q=${encodeURIComponent(a)}`}>“{a}”</a></li>)}
          </ul>
        </div>
      </div>
    </section>
  );
}
