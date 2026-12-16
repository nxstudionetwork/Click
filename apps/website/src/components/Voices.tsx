import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { SectionHead } from './blocks';
import { VideoPlayer } from './VideoPlayer';
import { initials } from '../auth/AuthProvider';
import { PARTNER_SHOWCASE, PARTNER_TYPES } from '../content/partners';
import { VOICES, type Voice } from '../content/voices';
import { cityList } from '../content/site';
import { vars } from '../lib/style';

/**
 * Voices of Click. + Growing with Click. Both read from content files that only ever hold real, approved entries;
 * while they are empty, each side shows an honest invitation instead of placeholder people or logos.
 */
export function VoicesAndPartners() {
  return (
    <section className="section section--mist" id="voices" aria-labelledby="voices-title">
      <div className="container">
        <SectionHead id="voices-title" eyebrow="People & partners" title="Voices of Click." />
        {VOICES.length > 0 ? (
          <div className="voices">{VOICES.map((v, i) => <VoiceCard key={`${v.name}-${i}`} v={v} i={i} />)}</div>
        ) : (
          <div className="voices-empty reveal">
            <span className="voices-empty__quote" aria-hidden="true">“</span>
            <div>
              <h3>Real stories, from real people.</h3>
              <p>We’re collecting the first stories from customers and partners in {cityList()}. Only real, approved voices will appear here.</p>
            </div>
            <Link to="/contact?topic=feedback" className="cta">Share your experience</Link>
          </div>
        )}

        <div className="grow reveal" id="partners-network">
          <div className="grow__head">
            <p className="eyebrow">Partner network</p>
            <h3 className="h3">Growing with Click.</h3>
            <p>{PARTNER_SHOWCASE.length ? 'Local businesses already serving customers on Click.' : 'Local businesses of every kind can serve customers on Click.'}</p>
          </div>
          {PARTNER_SHOWCASE.length > 0 ? (
            <ul className="logos">
              {PARTNER_SHOWCASE.map((p) => (
                <li key={p.name} className="logo-tile" title={`${p.name} · ${p.type}, ${p.city}`}>
                  {p.logo ? <img src={p.logo} alt={p.name} loading="lazy" /> : <strong>{p.name}</strong>}
                  <small>{p.type} · {p.city}</small>
                </li>
              ))}
            </ul>
          ) : (
            <ul className="grow__types" aria-label="Kinds of partner businesses">
              {PARTNER_TYPES.slice(0, 8).map((t) => <li key={t.name}><Icon name={t.icon} size={16} />{t.name}</li>)}
            </ul>
          )}
          <Link to="/partners" className="cta cta--outline">Become a partner <Icon name="right" size={16} /></Link>
        </div>
      </div>
    </section>
  );
}

function VoiceCard({ v, i }: { v: Voice; i: number }) {
  return (
    <figure className="voice reveal" style={vars({ '--d': `${(i % 3) * 80}ms` })}>
      {v.video && <VideoPlayer video={{ src: v.video.src, poster: v.video.poster, captions: v.video.captions, title: `${v.name}, ${v.context}` }} className="vid--voice" />}
      {v.rating && <p className="voice__stars" aria-label={`Rated ${v.rating} out of 5`}>{'★'.repeat(v.rating)}<span>{'★'.repeat(5 - v.rating)}</span></p>}
      <blockquote>{v.quote}</blockquote>
      {v.audio && <audio controls preload="none" src={v.audio} aria-label={`Listen to ${v.name}`} />}
      <figcaption>
        <span className={`voice__mono voice__mono--${v.kind}`}>{initials(v.name)}</span>
        <span><strong>{v.name}</strong><small>{v.context}</small></span>
      </figcaption>
    </figure>
  );
}
