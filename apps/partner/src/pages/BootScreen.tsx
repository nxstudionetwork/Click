import { useEffect, useState } from 'react';
import { Logo } from '@click/ui';
import { StoryReel } from '../components/StoryReel';
import { ECOSYSTEM_STORY } from '../config/visuals';

/**
 * The start screen, shown only while Click restores the partner's session: photos of the businesses Click Partner
 * runs (the first one is preloaded by index.html, so it paints at once), no minimum time — it fades out as soon as
 * the first page is ready. If the server is slow to answer, it says so instead of looking frozen.
 */
export function BootScreen({ leaving = false }: { leaving?: boolean }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const id = window.setTimeout(() => setSlow(true), 3000);
    return () => window.clearTimeout(id);
  }, []);
  return (
    <div className={`boot ${leaving ? 'is-leaving' : ''}`} role="status" aria-live="polite" aria-label="Opening Click Partner" aria-hidden={leaving || undefined}>
      <div className="boot__inner">
        <Logo tone="dark" product="Partner" size={36} />
        <p className="boot__tagline">Your business. Your services. Your Click.</p>
        <StoryReel scenes={ECOSYSTEM_STORY} interval={1600} label="Businesses on Click Partner" sizes="(min-width: 720px) 360px, 72vw" eagerFirst className="reel--boot" />
        <div className="boot__bar" aria-hidden="true"><span /></div>
        {slow && !leaving && <p className="boot__note">Still connecting to Click… this can take a few seconds on a slow network.</p>}
      </div>
    </div>
  );
}
