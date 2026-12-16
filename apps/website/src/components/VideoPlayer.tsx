import { useEffect, useRef, useState } from 'react';
import { Icon } from '@click/ui';
import type { SiteVideo } from '../content/media';

/**
 * A real video, loaded only when needed: nothing but the poster image is downloaded until the visitor presses play
 * (or, for `ambient` clips, until the video scrolls into view, muted and looping, and never with reduced motion).
 */
export function VideoPlayer({ video, ambient, className = '' }: { video: SiteVideo; ambient?: boolean; className?: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  const [started, setStarted] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!ambient || !el || matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) return;
    const io = new IntersectionObserver(([e]) => {
      if (e?.isIntersecting) { setStarted(true); void el.play().catch(() => undefined); } else el.pause();
    }, { threshold: 0.35 });
    io.observe(el);
    return () => io.disconnect();
  }, [ambient]);

  const start = () => { setStarted(true); requestAnimationFrame(() => void ref.current?.play().catch(() => undefined)); };

  return (
    <div className={`vid ${className}`}>
      <video ref={ref} poster={video.poster} preload="none" playsInline muted={ambient} loop={ambient}
        controls={started && !ambient} aria-label={video.title}>
        {video.webm && <source src={video.webm} type="video/webm" />}
        <source src={video.src} type="video/mp4" />
        {video.captions && <track kind="captions" src={video.captions} srcLang="en" label="English" default />}
      </video>
      {!started && !ambient && (
        <button type="button" className="vid__play" onClick={start} aria-label={`Play video: ${video.title}`}>
          <span><Icon name="play" size={26} /></span>
        </button>
      )}
    </div>
  );
}
