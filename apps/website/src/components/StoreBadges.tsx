import { Icon } from '@click/ui';
import { STORES } from '../content/site';
import { appLink } from '../lib/config';

const PLAY = 'M4 7.5 13.2 12 4 16.5V7.5Zm.9-1.6L15 10.9l2.6-1.3L6.3 3.7c-.5-.3-1-.2-1.4.2ZM15 13.1 4.9 18.1c.4.4.9.5 1.4.2l11.3-5.9-2.6-1.3Zm3.8-2.6 2 1c.6.3.6 1.1 0 1.5l-2 1-2.8-1.7 2.8-1.8Z';
const APPLE = 'M16.4 12.6c0-2.2 1.8-3.2 1.9-3.3-1-1.5-2.6-1.7-3.2-1.7-1.4-.1-2.6.8-3.3.8s-1.7-.8-2.9-.8C7.4 7.6 6 8.5 5.2 9.9c-1.6 2.8-.4 6.9 1.1 9.1.8 1.1 1.7 2.3 2.9 2.3 1.1 0 1.6-.7 2.9-.7s1.7.7 2.9.7c1.2 0 2-1.1 2.7-2.2.9-1.3 1.2-2.5 1.2-2.6-.1 0-2.5-.9-2.5-3.9ZM14.2 6.1c.6-.8 1-1.8.9-2.8-.9 0-2 .6-2.7 1.4-.6.7-1.1 1.7-1 2.7 1 .1 2.1-.5 2.8-1.3Z';

/** Where to get Click.: the web app (live) plus store listings only once they really exist (content/site.ts). */
export function StoreBadges({ dark }: { dark?: boolean }) {
  return (
    <div className={`badges ${dark ? 'badges--dark' : ''}`}>
      <a className="store-badge" href={appLink('/')}>
        <Icon name="globe" size={22} /><span><small>Available now</small><strong>Click. on the web</strong></span>
      </a>
      {STORES.android && (
        <a className="store-badge" href={STORES.android} target="_blank" rel="noopener noreferrer">
          <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d={PLAY} /></svg>
          <span><small>Get it on</small><strong>Google Play</strong></span>
        </a>
      )}
      {STORES.ios && (
        <a className="store-badge" href={STORES.ios} target="_blank" rel="noopener noreferrer">
          <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d={APPLE} /></svg>
          <span><small>Download on the</small><strong>App Store</strong></span>
        </a>
      )}
    </div>
  );
}

/** True while there are no store listings yet (copy can then mention that the native apps are on the way). */
export const storesPending = !STORES.android && !STORES.ios;
