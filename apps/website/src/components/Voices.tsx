import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { SectionHead } from './blocks';
import { VideoPlayer } from './VideoPlayer';
import { initials } from '../auth/AuthProvider';
import { VOICES, type Voice } from '../content/voices';
import { cityList } from '../content/site';
import { api } from '../lib/api';
import { vars } from '../lib/style';

/**
 * Voices of Click. Two real sources only: entries in content/voices.ts (video/audio stories the team adds) and feedback
 * sent through the contact form whose author ticked "Click. may show my words" and the team then published in the
 * admin (GET /site/voices; first name and city only). Nothing is invented: with no voices yet, the section explains how
 * to add yours. More than three voices scroll sideways.
 */
export function VoicesSection() {
  const [live, setLive] = useState<Voice[]>([]);
  useEffect(() => {
    let on = true;
    void api.site.voices().then((r) => {
      if (on) setLive(r.voices.map((v) => ({ kind: 'customer' as const, name: v.name, context: v.context, quote: v.quote, rating: v.rating ?? undefined })));
    }).catch(() => undefined);
    return () => { on = false; };
  }, []);
  const voices = [...VOICES, ...live];

  return (
    <section className="section section--mist" id="voices" aria-labelledby="voices-title">
      <div className="container">
        <SectionHead id="voices-title" eyebrow="People of Click." title="Voices of Click."
          lead={voices.length ? `What customers and partners in ${cityList()} say, in their own words.` : undefined} />
        {voices.length > 0 ? (
          <>
            <div className={`voices ${voices.length > 3 ? 'voices--scroll' : ''}`} tabIndex={voices.length > 3 ? 0 : undefined} aria-label="Voices of Click.">
              {voices.map((v, i) => <VoiceCard key={`${v.name}-${i}`} v={v} i={i} />)}
            </div>
            <p className="voices__more"><Link to="/contact?topic=feedback" className="arrow-link">Add your voice<Icon name="right" size={16} /></Link></p>
          </>
        ) : (
          <div className="voices-empty reveal">
            <div className="voices-empty__copy">
              <span className="voices-empty__quote" aria-hidden="true">“</span>
              <h3>Your story could be the first one here.</h3>
              <p>We’re collecting the first stories from customers and partners in {cityList()}. We only ever show real people, with their permission.</p>
              <Link to="/contact?topic=feedback" className="cta">Share your experience <Icon name="right" size={16} /></Link>
            </div>
            <ol className="voices-empty__how">
              <li><span>1</span><div><strong>Tell us how Click. went</strong><small>Choose “Feedback” on the contact form.</small></div></li>
              <li><span>2</span><div><strong>Tick “Click. may show my words”</strong><small>Only if you’re happy to. It’s optional.</small></div></li>
              <li><span>3</span><div><strong>We publish it here</strong><small>First name and city only. Ask us to remove it any time.</small></div></li>
            </ol>
          </div>
        )}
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
