import { Icon } from '@click/ui';
import { STORES } from '../content/site';
import { CUSTOMER } from '../lib/config';

const APPLE = 'M16.4 12.6c0-2.2 1.8-3.2 1.9-3.3-1-1.5-2.6-1.7-3.2-1.7-1.4-.1-2.6.8-3.3.8s-1.7-.8-2.9-.8C7.4 7.6 6 8.5 5.2 9.9c-1.6 2.8-.4 6.9 1.1 9.1.8 1.1 1.7 2.3 2.9 2.3 1.1 0 1.6-.7 2.9-.7s1.7.7 2.9.7c1.2 0 2-1.1 2.7-2.2.9-1.3 1.2-2.5 1.2-2.6-.1 0-2.5-.9-2.5-3.9ZM14.2 6.1c.6-.8 1-1.8.9-2.8-.9 0-2 .6-2.7 1.4-.6.7-1.1 1.7-1 2.7 1 .1 2.1-.5 2.8-1.3Z';

/** The four-colour Google Play mark. */
function PlayMark() {
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      <path fill="#00c3ff" d="M3.6 2.2 13.4 12l-9.8 9.8c-.4-.2-.6-.7-.6-1.2V3.4c0-.5.2-1 .6-1.2Z" />
      <path fill="#00e676" d="M3.6 2.2c.4-.2.9-.2 1.4.1l11.6 6.6-3.2 3.1Z" />
      <path fill="#ff3d57" d="m13.4 12 3.2 3.1L5 21.7c-.5.3-1 .3-1.4.1Z" />
      <path fill="#ffd400" d="m16.6 8.9 3.5 2c.9.5.9 1.8 0 2.3l-3.5 1.9-3.2-3.1Z" />
    </svg>
  );
}
const AppleMark = () => <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path fill="currentColor" d={APPLE} /></svg>;

const STORE_LIST = [
  { id: 'android', url: STORES.android, mark: <PlayMark />, over: 'Get it on', name: 'Google Play' },
  { id: 'ios', url: STORES.ios, mark: <AppleMark />, over: 'Download on the', name: 'App Store' },
] as const;

/**
 * Where to get Click.: Google Play and the App Store (linked only once a real listing is set in content/site.ts;
 * until then each button says "Coming soon" and goes nowhere) plus, optionally, the web app that works today.
 */
export function StoreBadges({ dark, web = true }: { dark?: boolean; web?: boolean }) {
  return (
    <div className={`badges ${dark ? 'badges--dark' : ''}`}>
      {STORE_LIST.map((s) => s.url ? (
        <a key={s.id} className="store-badge" href={s.url} target="_blank" rel="noopener noreferrer">
          {s.mark}<span><small>{s.over}</small><strong>{s.name}</strong></span>
        </a>
      ) : (
        <span key={s.id} className="store-badge store-badge--soon" aria-label={`${s.name}: coming soon`}>
          {s.mark}<span><small>Coming soon to</small><strong>{s.name}</strong></span>
        </span>
      ))}
      {web && (
        <a className="store-badge store-badge--web" href={CUSTOMER.home}>
          <Icon name="globe" size={22} /><span><small>Available now</small><strong>Click. on the web</strong></span>
        </a>
      )}
    </div>
  );
}

/** True while there are no store listings yet (copy can then mention that the native apps are on the way). */
export const storesPending = !STORES.android && !STORES.ios;
