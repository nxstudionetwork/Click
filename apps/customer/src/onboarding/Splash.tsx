import { tr } from '../i18n';
import { useEffect, useState } from 'react';
import { SLIDES, slideSrc } from './slides';

const KEY = 'click.splashShown';
export const splashAlreadyShown = () => { try { return sessionStorage.getItem(KEY) === '1'; } catch { return true; } };

/**
 * Cold-start splash: logo reveal over a mosaic of the Click ecosystem, then fades out.
 * ~2.4s (0.8s with reduced motion), once per browser session. Images fall back to brand tints.
 */
export function Splash({ onDone }: { onDone: () => void }) {
  const reduce = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    try { sessionStorage.setItem(KEY, '1'); } catch { /* ignore */ }
    const total = reduce ? 800 : 2400;
    const t1 = setTimeout(() => setLeaving(true), total - 350);
    const t2 = setTimeout(onDone, total);
    return () => { clearTimeout(t1); clearTimeout(t2); };
  }, [onDone, reduce]);

  return (
    <div className={`splash ${leaving ? 'splash--out' : ''}`} role="status" aria-label={tr('s.loading_click')}>
      <div className="splash__mosaic" aria-hidden="true">
        {SLIDES.map((s, i) => (
          <div key={s.key} className="splash__tile" style={{ background: s.tint, animationDelay: `${i * 90}ms` }}>
            <img src={slideSrc(s.key, 640)} alt="" decoding="async" onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }} />
          </div>
        ))}
      </div>
      <div className="splash__veil" />
      <div className="splash__center">
        <div className="splash__mark">
          <img src="/brand/click-icon-192.png" srcSet="/brand/click-icon-192.png 1x, /brand/click-icon-512.png 2x" width={96} height={96} alt="" decoding="async" />
        </div>
        <div className="splash__word">Click<span>.</span></div>
        <p className="splash__tag">{tr('login.tagline')}</p>
        <div className="splash__bar"><span /></div>
      </div>
    </div>
  );
}
