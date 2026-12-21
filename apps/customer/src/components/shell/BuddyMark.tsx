import { useId } from 'react';

/**
 * Buddy's mark: a small 3D character. A glossy Click.-gradient sphere head with a dark glass visor, glowing eyes,
 * an antenna with a warm light, ear pods and a soft floor shadow. Light comes from the top left (specular highlight,
 * rim light and a shaded underside), so it reads as an object, not a flat badge.
 * It blinks, breathes and floats gently; while Buddy listens or thinks (`state`) the face responds.
 * Pure SVG + CSS: crisp at any size, no downloads, and motion stops for people who ask for reduced motion.
 */
export function BuddyMark({ size = 28, state = 'idle', className = '' }: { size?: number; state?: 'idle' | 'listening' | 'thinking'; className?: string }) {
  const u = useId().replace(/:/g, '');
  const g = (n: string) => `bm-${n}-${u}`;
  const url = (n: string) => `url(#${g(n)})`;
  return (
    <svg className={`buddy-mark buddy-mark--${state} ${className}`} width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <defs>
        {/* Head: lit sphere (light from top left) */}
        <radialGradient id={g('body')} cx="0.36" cy="0.3" r="0.78">
          <stop offset="0" stopColor="#a5f3fc" />
          <stop offset="0.22" stopColor="#5b8cff" />
          <stop offset="0.62" stopColor="#4338ca" />
          <stop offset="1" stopColor="#2a0f6e" />
        </radialGradient>
        {/* Underside shade (ambient occlusion) */}
        <linearGradient id={g('shade')} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0.55" stopColor="#1e0b52" stopOpacity="0" />
          <stop offset="1" stopColor="#1e0b52" stopOpacity="0.55" />
        </linearGradient>
        {/* Rim light on the right edge */}
        <linearGradient id={g('rim')} x1="0" y1="0" x2="1" y2="0.4">
          <stop offset="0.6" stopColor="#f0abfc" stopOpacity="0" />
          <stop offset="1" stopColor="#f0abfc" stopOpacity="0.85" />
        </linearGradient>
        <linearGradient id={g('visor')} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#1b2160" />
          <stop offset="1" stopColor="#070a24" />
        </linearGradient>
        <linearGradient id={g('pod')} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#818cf8" />
          <stop offset="1" stopColor="#3b1d9a" />
        </linearGradient>
        <radialGradient id={g('bulb')} cx="0.35" cy="0.35" r="0.7">
          <stop offset="0" stopColor="#fff7d6" />
          <stop offset="0.45" stopColor="#fbbf24" />
          <stop offset="1" stopColor="#f97316" />
        </radialGradient>
        <radialGradient id={g('aura')} cx="0.5" cy="0.5" r="0.5">
          <stop offset="0.55" stopColor="#6d5dfc" stopOpacity="0.55" />
          <stop offset="1" stopColor="#22d3ee" stopOpacity="0" />
        </radialGradient>
        <radialGradient id={g('spec')} cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#fff" stopOpacity="0.95" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </radialGradient>
        <filter id={g('glow')} x="-60%" y="-60%" width="220%" height="220%">
          <feGaussianBlur stdDeviation="0.9" result="b" />
          <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
        </filter>
      </defs>

      <ellipse className="buddy-mark__shadow" cx="24" cy="45.2" rx="11" ry="1.9" fill="#0b1030" opacity="0.22" />
      <circle className="buddy-mark__glow" cx="24" cy="25" r="22.5" fill={url('aura')} />

      <g className="buddy-mark__body">
        {/* Antenna */}
        <path d="M24 9.2V5.6" stroke="#c7d2fe" strokeWidth="1.6" strokeLinecap="round" />
        <circle className="buddy-mark__spark" cx="24" cy="4.4" r="2.4" fill={url('bulb')} filter={url('glow')} />
        {/* Ear pods */}
        <rect x="4.6" y="21" width="4.6" height="9" rx="2.3" fill={url('pod')} />
        <rect x="38.8" y="21" width="4.6" height="9" rx="2.3" fill={url('pod')} />
        {/* Head */}
        <circle cx="24" cy="25.5" r="16.6" fill={url('body')} />
        <circle cx="24" cy="25.5" r="16.6" fill={url('shade')} />
        <circle cx="24" cy="25.5" r="16.6" fill={url('rim')} />
        <circle className="buddy-mark__ring" cx="24" cy="25.5" r="16.6" fill="none" strokeWidth="0.8" />
        {/* Visor */}
        <rect x="12.4" y="18.2" width="23.2" height="13.4" rx="6.7" fill={url('visor')} />
        <rect x="12.4" y="18.2" width="23.2" height="13.4" rx="6.7" fill="none" stroke="#a5b4fc" strokeOpacity="0.45" strokeWidth="0.7" />
        <path d="M15.2 21.4c2.2-1.9 5.6-2.4 9-2.4" stroke="#fff" strokeOpacity="0.28" strokeWidth="1.1" strokeLinecap="round" fill="none" />
        <g className="buddy-mark__eyes" fill="#67e8f9" filter={url('glow')}>
          <rect x="17.3" y="21.6" width="3.9" height="6.4" rx="1.95" />
          <rect x="26.8" y="21.6" width="3.9" height="6.4" rx="1.95" />
        </g>
        <path className="buddy-mark__smile" d="M20.6 34.6c2 1.5 4.8 1.5 6.8 0" fill="none" stroke="#e0f2fe" strokeWidth="1.6" strokeLinecap="round" />
        {/* Specular highlights */}
        <ellipse cx="16.6" cy="14.6" rx="5.4" ry="3" transform="rotate(-32 16.6 14.6)" fill={url('spec')} opacity="0.85" />
        <circle cx="13.2" cy="19" r="0.9" fill="#fff" opacity="0.8" />
      </g>
    </svg>
  );
}
