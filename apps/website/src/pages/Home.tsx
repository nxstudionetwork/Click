import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { ClickMark, Icon, type IconName } from '@click/ui';
import { ArrowLink, Glyph, SectionHead } from '../components/blocks';
import { AppDemo } from '../components/AppDemo';
import { EcosystemVisual } from '../components/EcosystemVisual';
import { Globe3D } from '../components/Globe3D';
import { PhoneMockup } from '../components/PhoneMockup';
import { QrCode } from '../components/QrCode';
import { StoreBadges } from '../components/StoreBadges';
import { VideoPlayer } from '../components/VideoPlayer';
import { BuddySection } from '../components/Buddy';
import { ShareClick } from '../components/ShareClick';
import { VoicesSection } from '../components/Voices';
import { PartnerMarquee } from '../components/PartnerMarquee';
import { ClickFilm } from '../components/ClickFilm';
import { VIDEOS } from '../content/media';
import { SERVICES, photoSrc, photoSrcSet } from '../content/services';
import { CITIES, COMPANY, FACTS, cityList } from '../content/site';
import { appLink, CUSTOMER } from '../lib/config';
import { vars } from '../lib/style';

/* The story: who it's for → watch it → what Click. is → what you can do → how it works → Buddy → why → where → people → use it. */
export function HomePage() {
  return (
    <>
      <Hero />
      <PartnerMarquee />
      <Paths />
      <ClickFilm />
      <WhatIsClick />
      <Explore />
      <HowItWorks />
      <BuddySection />
      <BeforeAfter />
      <WhyClick />
      <Cities />
      <VoicesSection />
      <ShareClick />
      <FinalCta />
    </>
  );
}

/** Tilts the hero phone toward the pointer (fine pointers only, never with reduced motion). */
function useTilt() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || !matchMedia('(pointer: fine)').matches || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const stage = el.querySelector<HTMLElement>('.phone-stage');
    const section = el.closest('section');
    if (!stage || !section) return;
    let raf = 0;
    const move = (e: PointerEvent) => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const r = el.getBoundingClientRect();
        const dx = (e.clientX - (r.left + r.width / 2)) / window.innerWidth, dy = (e.clientY - (r.top + r.height / 2)) / window.innerHeight;
        stage.style.setProperty('--ry', `${(-10 + dx * 22).toFixed(2)}deg`);
        stage.style.setProperty('--rx', `${(4 - dy * 14).toFixed(2)}deg`);
      });
    };
    const leave = () => { stage.style.removeProperty('--ry'); stage.style.removeProperty('--rx'); };
    section.addEventListener('pointermove', move);
    section.addEventListener('pointerleave', leave);
    return () => { cancelAnimationFrame(raf); section.removeEventListener('pointermove', move); section.removeEventListener('pointerleave', leave); };
  }, []);
  return ref;
}

function Hero() {
  const tilt = useTilt();
  return (
    <section className="hero">
      <div className="hero-glow" aria-hidden="true" />
      <div className="hero-grid" aria-hidden="true" />
      <div className="container hero__inner">
        <div className="hero__copy">
          <p className="pill-note reveal"><span className="pill-note__dot" /> A startup by {COMPANY.parent} · Live in {cityList()}</p>
          <h1 className="display display--xl reveal" style={vars({ '--d': '80ms' })}>
            Everything you need.<br /><span className="grad-text">One Click<span className="brand-dot">.</span></span> away.
          </h1>
          <p className="lead lead--dark reveal" style={vars({ '--d': '160ms' })}>
            Food, groceries, rides, shopping, parcels, travel, stays, shows and help at home, from businesses near you.
            More of everyday life, together in one place.
          </p>
          <div className="hero-actions reveal" style={vars({ '--d': '240ms' })}>
            <a href={CUSTOMER.home} className="cta cta--amber cta--lg">Use Click. <Icon name="right" size={18} /></a>
            <a href="#explore" className="cta cta--ghost-dark cta--lg">Explore Click.</a>
          </div>
          <p className="hero-links reveal" style={vars({ '--d': '300ms' })}>
            <Link to="/download"><Icon name="download" size={16} /> Download the app</Link>
            <span aria-hidden="true">·</span>
            <Link to="/login?next=app"><Icon name="user" size={16} /> Log in</Link>
          </p>
        </div>
        <div ref={tilt} className="hero__art reveal reveal--scale" style={vars({ '--d': '200ms' })}><PhoneMockup /></div>
      </div>
      <div className="container">
        <dl className="facts reveal">
          {FACTS.map((f) => <div key={f.label} className="fact"><dt>{f.label}</dt><dd>{f.value}</dd></div>)}
        </dl>
      </div>
    </section>
  );
}

/** Three ways into Click., like the "ride / drive / business" choice on the big platforms' home pages. */
function Paths() {
  const paths = [
    { icon: 'bag', kicker: 'For everyone', title: 'Use Click.', line: 'Order, ride, book and get help at home from businesses near you.', href: CUSTOMER.home, cta: 'Open Click.' },
    { icon: 'store', kicker: 'For businesses', title: 'Partner with Click.', line: 'Restaurants, drivers, shops, hotels and pros: reach customers across every service.', to: '/partners', cta: 'Become a partner' },
    { icon: 'briefcase', kicker: 'For builders', title: 'Work at Click.', line: 'Help build Click. from the early days, with a small team in India.', to: '/about#careers', cta: 'Join Click.' },
  ] as const;
  return (
    <section className="section section--tight paths-wrap" aria-label="Ways into Click.">
      <div className="container">
        <ul className="paths">
          {paths.map((p, i) => {
            const body = <><span className="paths__icon"><Icon name={p.icon} size={22} /></span><small>{p.kicker}</small><h2 className="h4">{p.title}</h2><p>{p.line}</p><span className="paths__go">{p.cta} <Icon name="right" size={16} /></span></>;
            return (
              <li key={p.title} className="reveal" style={vars({ '--d': `${i * 80}ms` })}>
                {'href' in p ? <a className="paths__card" href={p.href}>{body}</a> : <Link className="paths__card" to={p.to}>{body}</Link>}
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

function WhatIsClick() {
  return (
    <section className="section" id="what" aria-labelledby="what-title">
      <div className="container">
        <div className="what">
          <SectionHead id="what-title" eyebrow="What is Click." title={<>One platform between you and <em>the city around you.</em></>}
            lead="Click. connects people with local businesses and service partners: restaurants, stores, drivers, hotels, venues and professionals. They provide the service. Click. makes finding, ordering, booking and tracking it simple, in one familiar app." />
          <div className="what__vision reveal">
            <span>Starts with an app.</span>
            <strong>The vision is an ecosystem.</strong>
          </div>
        </div>
        <div className="reveal" id="ecosystem"><EcosystemVisual /></div>
      </div>
    </section>
  );
}

function Explore() {
  const featured = ['food', 'rides', 'groceries', 'movies', 'parcels', 'shopping'].map((id) => SERVICES.find((s) => s.id === id)!);
  const rest = SERVICES.filter((s) => !featured.includes(s));
  return (
    <section className="section section--mist" id="explore" aria-labelledby="explore-title">
      <div className="container">
        <div className="section-head-row">
          <SectionHead id="explore-title" eyebrow="What you can do" title="A lot of everyday, in one place."
            lead="From the morning’s groceries to a late ride home. Pick what you need; Click. connects you with the right partner nearby." />
          <div className="reveal"><ArrowLink to="/services">Everything on Click.</ArrowLink></div>
        </div>
        <div className="bento">
          {featured.map((s, i) => (
            <a key={s.id} href={appLink(s.appPath)} className={`bento__card bento__card--${i} reveal`} style={vars({ '--c': s.color, '--d': `${i * 60}ms` })}>
              <img src={photoSrc(s.photo!, 640)} srcSet={photoSrcSet(s.photo!)} sizes="(max-width: 760px) 100vw, 40vw" alt="" loading="lazy" decoding="async" />
              <div className="bento__shade" />
              <div className="bento__body">
                <Glyph icon={s.icon} color={s.color} size="sm" />
                <h3>{s.name}</h3>
                <p>{s.line}</p>
                <span className="bento__go">Open in Click.<Icon name="right" size={14} /></span>
              </div>
            </a>
          ))}
        </div>
        <div className="chip-row reveal">
          {rest.map((s) => (
            <a key={s.id} href={appLink(s.appPath)} className="svc-chip" style={vars({ '--c': s.color })}><Icon name={s.icon} size={18} />{s.name}</a>
          ))}
        </div>
      </div>
    </section>
  );
}

function HowItWorks() {
  const walkthrough = VIDEOS.walkthrough;
  return (
    <section className="section" id="how" aria-labelledby="how-title">
      <div className="container">
        <SectionHead id="how-title" center eyebrow="How Click. works" title="Open. Discover. Connect. Experience."
          lead="Four simple steps, the same for everything on Click." />
        <div className="reveal">{walkthrough ? <VideoPlayer video={walkthrough} className="vid--feature" /> : <AppDemo />}</div>
        <ul className="quick reveal" aria-label="Built to be quick">
          {([['lock', 'Code sign-in, no passwords'], ['pin', 'Saved addresses'], ['history', 'Order again in a tap'], ['route', 'Live tracking'], ['help', 'Help inside the app']] as [IconName, string][]).map(([icon, t]) => (
            <li key={t}><Icon name={icon} size={16} />{t}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function BeforeAfter() {
  const before = ['Different apps', 'Different accounts', 'Different experiences', 'Constant switching'];
  const after = ['One familiar platform', 'Easier discovery', 'Connected possibilities', 'A simpler experience'];
  const apps = SERVICES.slice(0, 8);
  return (
    <section className="section section--mist" aria-labelledby="ba-title">
      <div className="container">
        <SectionHead id="ba-title" center eyebrow="The difference" title="Before Click. With Click." />
        <div className="ba">
          <div className="ba__card ba__card--before reveal">
            <p className="ba__tag">Before</p>
            <div className="ba__apps" aria-hidden="true">
              {apps.map((s, i) => <span key={s.id} style={vars({ '--c': s.color, '--r': `${((i * 37) % 13) - 6}deg` })}><Icon name={s.icon} size={18} /><i /></span>)}
            </div>
            <ul>{before.map((t) => <li key={t}><Icon name="close" size={16} />{t}</li>)}</ul>
          </div>
          <span className="ba__arrow" aria-hidden="true"><Icon name="right" size={22} /></span>
          <div className="ba__card ba__card--after reveal" style={vars({ '--d': '120ms' })}>
            <p className="ba__tag">With Click.</p>
            <div className="ba__one" aria-hidden="true">
              <ClickMark size={56} />
              <div className="ba__ring">{apps.map((s, i) => <span key={s.id} style={vars({ '--c': s.color, '--a': `${i * 45}deg` })}><Icon name={s.icon} size={14} /></span>)}</div>
            </div>
            <ul>{after.map((t) => <li key={t}><Icon name="check" size={16} />{t}</li>)}</ul>
          </div>
        </div>
      </div>
    </section>
  );
}

const WHY: { icon: IconName; title: string; line: string; color: string }[] = [
  { icon: 'grid', title: 'Less switching', line: 'Food, rides, shopping and more without hopping between apps.', color: '#2f3cff' },
  { icon: 'search', title: 'Easier discovery', line: 'One search across what’s near you, from kitchens to cabs.', color: '#0ea5e9' },
  { icon: 'lock', title: 'Simpler access', line: 'Your number and a one-time code. Nothing to remember.', color: '#7047ff' },
  { icon: 'user', title: 'One familiar experience', line: 'The same addresses, wallet and tracking, everywhere.', color: '#f5a400' },
  { icon: 'shield', title: 'Customer-first', line: 'Verified partners, private numbers and help in the app.', color: '#14b8a6' },
  { icon: 'flow', title: 'A growing ecosystem', line: 'More partners and possibilities as Click. grows.', color: '#e5294b' },
];

function WhyClick() {
  return (
    <section className="section" aria-labelledby="why-title">
      <div className="container">
        <div className="section-head-row">
          <SectionHead id="why-title" eyebrow="Why Click." title="Built to make everyday simpler." />
          <div className="reveal"><ArrowLink to="/safety">How we keep it safe</ArrowLink></div>
        </div>
        <div className="why">
          {WHY.map((w, i) => (
            <div key={w.title} className="why__card reveal" style={vars({ '--c': w.color, '--d': `${(i % 3) * 70}ms` })}>
              <Glyph icon={w.icon} color={w.color} />
              <h3>{w.title}</h3>
              <p>{w.line}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function Cities() {
  return (
    <section className="section section--dark section--cities" id="cities" aria-labelledby="cities-title">
      <div className="hero-glow hero-glow--soft" aria-hidden="true" />
      <div className="container">
        <div className="section-head-row">
          <SectionHead id="cities-title" eyebrow="Where Click. is live" title={<span className="h2--light">Live in {cityList()}.</span>}
            lead="We open one city at a time, with the partners and support to do it well." />
        </div>
        <div className="cities-3d">
        <div className="globe-wrap reveal reveal--scale"><Globe3D /><span className="globe-hint" aria-hidden="true">Drag to turn · + / − or pinch to zoom</span></div>
        <div className="cities">
          {CITIES.map((c, i) => (
            <div key={c.name} className="city reveal" style={vars({ '--d': `${i * 90}ms` })}>
              <span className="city__live"><i />Live</span>
              <Icon name="pin" size={26} />
              <h3>{c.name}</h3>
              <p>{c.region}{c.since ? ` · since ${c.since}` : ''}</p>
            </div>
          ))}
          <Link to="/contact?topic=other&about=city" className="city city--next reveal" style={vars({ '--d': `${CITIES.length * 90}ms` })}>
            <Icon name="plus" size={26} />
            <h3>Your city next?</h3>
            <p>Tell us where you’d like Click.</p>
            <span className="arrow-link arrow-link--light">Request your city<Icon name="right" size={16} /></span>
          </Link>
        </div>
        </div>
      </div>
    </section>
  );
}

function FinalCta() {
  return (
    <section className="section section--tight" id="get" aria-labelledby="get-title">
      <div className="container">
        <div className="final reveal">
          <div className="final__glow" aria-hidden="true" />
          <div className="final__copy">
            <p className="eyebrow eyebrow--dark">Use Click.</p>
            <h2 id="get-title" className="h2 h2--light">Your everyday world is <span className="grad-text">one Click<span className="brand-dot">.</span></span> away.</h2>
            <p className="lead lead--dark">Open Click. in your browser on any phone or computer, or add it to your home screen. One account for all of it.</p>
            <div className="hero-actions">
              <a href={CUSTOMER.home} className="cta cta--amber cta--lg">Use Click. <Icon name="right" size={18} /></a>
              <Link to="/signup" className="cta cta--ghost-dark cta--lg">Create your account</Link>
            </div>
            <StoreBadges dark />
          </div>
          <div className="final__qr">
            <QrCode value={CUSTOMER.home} label="QR code that opens Click. on your phone" />
            <span>Scan to open Click. on your phone</span>
          </div>
        </div>
      </div>
    </section>
  );
}
