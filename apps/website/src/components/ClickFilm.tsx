import { useEffect, useRef, useState } from 'react';
import { Icon, type IconName } from '@click/ui';
import { VideoPlayer } from './VideoPlayer';
import { VIDEOS } from '../content/media';
import { cityList } from '../content/site';

type Scene = { photo: string; kicker: string; title: string; line: string; chip: { icon: IconName; text: string } };
const SCENES: Scene[] = [
  { photo: 'rides', kicker: '8:10 am', title: 'A ride when you need it', line: 'Cab, auto or bike, with the fare shown before you book.', chip: { icon: 'ride', text: 'Driver arriving · 3 min' } },
  { photo: 'groceries', kicker: '11:00 am', title: 'Groceries without the queue', line: 'Your neighbourhood stores, delivered.', chip: { icon: 'grocery', text: '14 items · packed' } },
  { photo: 'parcels', kicker: '2:45 pm', title: 'Send a parcel across town', line: 'Picked up, tracked and handed over with a PIN.', chip: { icon: 'parcel', text: 'Delivered · PIN verified' } },
  { photo: 'food', kicker: '7:30 pm', title: 'Dinner from the place you love', line: 'Order from local kitchens and follow it to your door.', chip: { icon: 'food', text: 'Order on the way · 12 min' } },
  { photo: 'entertainment', kicker: 'Saturday', title: 'Shows, stays and weekends', line: 'Book seats, rooms and plans in the same app.', chip: { icon: 'film', text: '2 seats · Row F' } },
  { photo: 'services', kicker: 'Any day', title: 'Help at home', line: 'Verified professionals for repairs, cleaning and more.', chip: { icon: 'wrench', text: 'Electrician booked · 4 pm' } },
];
const SCENE_MS = 4200;

/**
 * "Click. in 30 seconds" on the home page. A real film (content/media.ts → VIDEOS.home) plays here when one is set;
 * until then this animated film tells the same story with the site's own photography: six everyday moments, one app.
 * It plays only while on screen, has play/pause and chapter controls, and never moves with reduced motion.
 */
export function ClickFilm() {
  if (VIDEOS.home) {
    return (
      <section className="section film-sec" aria-labelledby="film-title">
        <div className="container">
          <FilmHead />
          <VideoPlayer video={VIDEOS.home} className="vid--film" />
        </div>
      </section>
    );
  }
  return <AnimatedFilm />;
}

function FilmHead() {
  return (
    <div className="film-head">
      <p className="eyebrow">Watch</p>
      <h2 id="film-title" className="h2">Click. in 30 seconds.</h2>
      <p className="lead">One app for the everyday, from morning ride to midnight snack. Live in {cityList()}.</p>
    </div>
  );
}

function AnimatedFilm() {
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [userPaused, setUserPaused] = useState(false);
  const [onScreen, setOnScreen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const still = typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const ended = i === SCENES.length;

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(([e]) => setOnScreen(!!e?.isIntersecting), { threshold: 0.45 });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  useEffect(() => { setPlaying(onScreen && !userPaused && !still && !ended); }, [onScreen, userPaused, still, ended]);
  useEffect(() => {
    if (!playing) return;
    const t = setTimeout(() => setI((n) => n + 1), SCENE_MS);
    return () => clearTimeout(t);
  }, [playing, i]);

  const shown = Math.min(i, SCENES.length - 1);
  const toggle = () => {
    if (ended) { setI(0); setUserPaused(false); return; }
    setUserPaused((p) => !p);
  };

  return (
    <section className="section film-sec" aria-labelledby="film-title">
      <div className="container">
        <FilmHead />
        <div ref={ref} className={`film ${playing ? 'is-playing' : ''} ${ended ? 'is-ended' : ''}`} role="region" aria-roledescription="film" aria-label="Click. in 30 seconds">
          {SCENES.map((s, n) => (
            <div key={s.photo} className={`film__scene ${n === shown && !ended ? 'is-on' : ''}`} aria-hidden={n !== shown || ended}>
              <img src={`/media/${s.photo}-1280.webp`} srcSet={`/media/${s.photo}-640.webp 640w, /media/${s.photo}-1280.webp 1280w`} sizes="(max-width: 900px) 100vw, 1100px" alt="" loading="lazy" decoding="async" />
              <div className="film__shade" />
              <div className="film__text">
                <small>{s.kicker}</small>
                <h3>{s.title}</h3>
                <p>{s.line}</p>
              </div>
              <span className="film__chip"><span><Icon name={s.chip.icon} size={16} /></span>{s.chip.text}</span>
            </div>
          ))}
          <div className={`film__end ${ended ? 'is-on' : ''}`} aria-hidden={!ended}>
            <span className="film__logo">Click<b>.</b></span>
            <p>Everything you need. One Click. away.</p>
          </div>
          <p className="sr-only" aria-live="polite">{ended ? 'End of film.' : `Scene ${shown + 1} of ${SCENES.length}: ${SCENES[shown]!.title}.`}</p>
          <div className="film__bar">
            <button type="button" className="film__btn" onClick={toggle} aria-label={ended ? 'Replay' : playing ? 'Pause' : 'Play'}>
              {ended ? <Glyph d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4" /> : playing ? <Glyph d="M8 5v14M16 5v14" /> : <Icon name="play" size={18} />}
            </button>
            <ol className="film__chapters">
              {SCENES.map((s, n) => (
                <li key={s.photo}>
                  <button type="button" onClick={() => { setI(n); setUserPaused(false); }} aria-label={`Scene ${n + 1}: ${s.title}`} aria-current={n === shown && !ended ? 'step' : undefined}
                    className={n < shown || ended ? 'is-done' : n === shown ? 'is-now' : ''}>
                    <i style={n === shown && playing ? { animationDuration: `${SCENE_MS}ms` } : undefined} key={`${n}-${i}-${playing}`} />
                  </button>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </section>
  );
}

/** Pause and replay, drawn here because the shared icon set has no stroke versions of them. */
export function Glyph({ d, size = 18 }: { d: string; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
}
