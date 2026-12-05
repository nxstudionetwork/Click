import { SOCIALS, activeSocials, type SocialId } from '../content/site';
import { vars } from '../lib/style';

const NAMES: Record<SocialId, string> = { instagram: 'Instagram', facebook: 'Facebook', x: 'X', linkedin: 'LinkedIn', youtube: 'YouTube' };
const PATHS: Record<SocialId, string> = {
  instagram: 'M12 7.3A4.7 4.7 0 1 0 12 16.7 4.7 4.7 0 0 0 12 7.3Zm0 7.7a3 3 0 1 1 0-6 3 3 0 0 1 0 6Zm6-7.9a1.1 1.1 0 1 1-2.2 0 1.1 1.1 0 0 1 2.2 0ZM21 8.1c-.1-1.5-.4-2.8-1.5-3.8S17.2 3 15.7 2.9C14.2 2.8 9.8 2.8 8.3 2.9 6.8 3 5.5 3.3 4.5 4.3S3.1 6.6 3 8.1c-.1 1.5-.1 6.3 0 7.8.1 1.5.4 2.8 1.5 3.8s2.3 1.4 3.8 1.5c1.5.1 5.9.1 7.4 0 1.5-.1 2.8-.4 3.8-1.5s1.4-2.3 1.5-3.8c.1-1.5.1-6.3 0-7.8Zm-2 9.4a3 3 0 0 1-1.7 1.7c-1.2.5-4 .4-5.3.4s-4.1.1-5.3-.4a3 3 0 0 1-1.7-1.7c-.5-1.2-.4-4-.4-5.5s-.1-4.3.4-5.5a3 3 0 0 1 1.7-1.7c1.2-.5 4-.4 5.3-.4s4.1-.1 5.3.4a3 3 0 0 1 1.7 1.7c.5 1.2.4 4 .4 5.5s.1 4.3-.4 5.5Z',
  facebook: 'M14 8.5V6.8c0-.8.5-1 1-1h2.3V2.1L14.2 2C10.7 2 10 4.6 10 6.3v2.2H8v3.8h2V22h4v-9.7h3l.4-3.8H14Z',
  x: 'M17.8 3h3.1l-6.7 7.6L22 21h-6.2l-4.8-6.3L5.5 21H2.4l7.2-8.2L2 3h6.3l4.4 5.8L17.8 3Zm-1.1 16.2h1.7L7.4 4.7H5.6l11.1 14.5Z',
  linkedin: 'M6.9 21H3.2V9h3.7v12ZM5 7.4a2.2 2.2 0 1 1 0-4.3 2.2 2.2 0 0 1 0 4.3ZM21 21h-3.7v-5.8c0-1.4 0-3.2-2-3.2s-2.2 1.5-2.2 3.1V21H9.4V9h3.5v1.6h.1a3.9 3.9 0 0 1 3.5-1.9c3.7 0 4.4 2.4 4.4 5.6V21Z',
  youtube: 'M22.5 7.2a2.8 2.8 0 0 0-2-2C18.8 4.7 12 4.7 12 4.7s-6.8 0-8.5.5a2.8 2.8 0 0 0-2 2A29 29 0 0 0 1 12c0 1.6.2 3.2.5 4.8a2.8 2.8 0 0 0 2 2c1.7.5 8.5.5 8.5.5s6.8 0 8.5-.5a2.8 2.8 0 0 0 2-2c.3-1.6.5-3.2.5-4.8s-.2-3.2-.5-4.8ZM9.8 15V9l5.7 3-5.7 3Z',
};

const COLORS: Record<SocialId, string> = { instagram: '#e1306c', facebook: '#1877f2', x: '#000000', linkedin: '#0a66c2', youtube: '#ff0000' };

/**
 * The official Click. social accounts (content/site.ts). A platform with a URL is a real link in its brand colour on
 * hover; one without a URL is shown greyed out as "coming soon" and is not a link, so there is never a dead or
 * invented destination. `note` adds a one-line status while none of them is live yet.
 */
export function SocialLinks({ className = '', note = false }: { className?: string; note?: boolean }) {
  const live = activeSocials().length > 0;
  return (
    <div className={`socials-wrap ${className}`}>
      <ul className="socials" aria-label="Click. on social media">
        {(Object.keys(SOCIALS) as SocialId[]).map((id) => {
          const url = SOCIALS[id];
          const icon = <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path fill="currentColor" d={PATHS[id]} /></svg>;
          return (
            <li key={id} style={vars({ '--brand': COLORS[id] })}>
              {url
                ? <a href={url} target="_blank" rel="noopener noreferrer" aria-label={`Click. on ${NAMES[id]} (opens in a new tab)`} title={NAMES[id]}>{icon}</a>
                : <span className="socials__soon" role="img" aria-label={`${NAMES[id]}: coming soon`} title={`${NAMES[id]} · coming soon`}>{icon}</span>}
            </li>
          );
        })}
      </ul>
      {note && !live && <p className="socials__note">Our social pages are launching soon.</p>}
    </div>
  );
}
