import { useEffect, useState } from 'react';
import { Icon } from '@click/ui';
import { Link } from 'react-router-dom';
import { QrCode } from './QrCode';
import { SocialLinks } from './SocialLinks';
import { cityList } from '../content/site';
import { shareLinks } from '../lib/attribution';
import { SITE_URL } from '../lib/config';

const TEXT = `Click. puts food, rides, groceries, stays, shows and services from local businesses in one app. Live in ${cityList()}.`;
const ICONS: Record<string, string> = {
  whatsapp: 'M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2c-1.5 0-3-.4-4.3-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.5-.3Z',
  x: 'M17.8 3h3.1l-6.7 7.6L22 21h-6.2l-4.8-6.3L5.5 21H2.4l7.2-8.2L2 3h6.3l4.4 5.8L17.8 3Zm-1.1 16.2h1.7L7.4 4.7H5.6l11.1 14.5Z',
  facebook: 'M14 8.5V6.8c0-.8.5-1 1-1h2.3V2.1L14.2 2C10.7 2 10 4.6 10 6.3v2.2H8v3.8h2V22h4v-9.7h3l.4-3.8H14Z',
  linkedin: 'M6.9 21H3.2V9h3.7v12ZM5 7.4a2.2 2.2 0 1 1 0-4.3 2.2 2.2 0 0 1 0 4.3ZM21 21h-3.7v-5.8c0-1.4 0-3.2-2-3.2s-2.2 1.5-2.2 3.1V21H9.4V9h3.5v1.6h.1a3.9 3.9 0 0 1 3.5-1.9c3.7 0 4.4 2.4 4.4 5.6V21Z',
};

/**
 * "Spread the word": share Click. on WhatsApp, X, Facebook and LinkedIn through each platform's own share page (tagged
 * so the visits they bring are attributed), the phone's share sheet where available, copy link, and the official
 * profiles once they exist.
 */
export function ShareClick() {
  const [native, setNative] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => { setNative(typeof navigator !== 'undefined' && typeof navigator.share === 'function'); }, []);
  const url = `${SITE_URL}/`;

  const copy = async () => {
    try { await navigator.clipboard.writeText(`${url}?utm_source=copy&utm_medium=social&utm_campaign=share`); setCopied(true); setTimeout(() => setCopied(false), 2200); } catch { /* clipboard blocked */ }
  };

  const tagged = `${url}?utm_source=qr&utm_medium=offline&utm_campaign=share`;
  const links = shareLinks(url, TEXT);
  const wa = links.find((l) => l.id === 'whatsapp');
  const partnerText = encodeURIComponent(`You should put your business on Click. Customers in ${cityList()} order, book and ride on it. ${SITE_URL}/partners?utm_source=whatsapp&utm_medium=social&utm_campaign=refer_partner`);

  return (
    <section className="section" id="share" aria-labelledby="share-title">
      <div className="container">
        <div className="share2 reveal">
          <div className="share2__head">
            <p className="eyebrow eyebrow--dark">Spread the word</p>
            <h2 id="share-title" className="h2 h2--light">Know someone who’d love Click.?</h2>
            <p className="lead lead--dark">Click. grows city by city through people telling people. Share it in one tap.</p>
          </div>

          <div className="share2__grid">
            <article className="share2__card">
              <span className="share2__num">1</span>
              <h3>Tell your friends</h3>
              <p>Send Click. to a friend or a family group.</p>
              {wa && <a className="share2__main share__btn--whatsapp" href={wa.href} target="_blank" rel="noopener noreferrer"><Svg id="whatsapp" />Share on WhatsApp</a>}
              <ul className="share2__row" aria-label="Share Click. on other apps">
                {links.filter((l) => l.id !== 'whatsapp').map((s) => (
                  <li key={s.id}><a className={`share2__icon share__btn--${s.id}`} href={s.href} target="_blank" rel="noopener noreferrer" aria-label={`Share on ${s.name} (opens in a new tab)`} title={s.name}><Svg id={s.id} /></a></li>
                ))}
                {native && (
                  <li><button type="button" className="share2__icon" title="More apps" aria-label="Share with another app"
                    onClick={() => void navigator.share({ title: 'Click.', text: TEXT, url: `${url}?utm_source=native_share&utm_medium=social&utm_campaign=share` }).catch(() => undefined)}><Icon name="share" size={18} /></button></li>
                )}
                <li><button type="button" className="share2__icon" onClick={() => void copy()} aria-label={copied ? 'Link copied' : 'Copy link'} title="Copy link"><Icon name={copied ? 'check' : 'copy'} size={18} /></button></li>
              </ul>
              <p className="share2__status" aria-live="polite">{copied ? 'Link copied. Paste it anywhere.' : ''}</p>
            </article>

            <article className="share2__card">
              <span className="share2__num">2</span>
              <h3>Invite a local business</h3>
              <p>Your favourite kitchen, shop or salon could be on Click.</p>
              <a className="share2__main" href={`https://wa.me/?text=${partnerText}`} target="_blank" rel="noopener noreferrer"><Icon name="store" size={18} />Invite on WhatsApp</a>
              <Link to="/partners" className="arrow-link arrow-link--light">What partners get<Icon name="right" size={16} /></Link>
            </article>

            <article className="share2__card share2__card--qr">
              <span className="share2__num">3</span>
              <h3>Show the QR code</h3>
              <p>Friends scan it with their phone camera to open Click.</p>
              <QrCode value={tagged} label="QR code that opens the Click. website" />
            </article>
          </div>

          <div className="share__follow share__follow--dark"><span>Follow Click.</span><SocialLinks note /></div>
        </div>
      </div>
    </section>
  );
}

function Svg({ id }: { id: string }) {
  return <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d={ICONS[id]} /></svg>;
}
