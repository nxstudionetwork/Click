/**
 * The Click logo, from the official brand board (assets/Click Brand Style Guide Board.png): the supplied glossy app
 * icon (blue "C" with the amber dot, cropped into each app's public/brand/) and the lowercase navy "click" wordmark.
 * Never redraw, recolour or stretch the icon; only the wordmark colour adapts to the background (`tone`).
 * Apps that use this component ship /brand/click-icon-{48,96,192,512}.png in their public folder.
 */
export const CLICK_BRAND = {
  blue: '#2F3CFF', blueLight: '#4F6BFF', amber: '#FBBF24', navy: '#0B1F44', mist: '#F8FAFC',
  icon: '/brand/click-icon-192.png',
} as const;

function iconSources(size: number) {
  if (size <= 24) return { src: '/brand/click-icon-48.png', srcSet: '/brand/click-icon-48.png 1x, /brand/click-icon-96.png 2x' };
  if (size <= 48) return { src: '/brand/click-icon-96.png', srcSet: '/brand/click-icon-96.png 1x, /brand/click-icon-192.png 2x' };
  return { src: '/brand/click-icon-192.png', srcSet: '/brand/click-icon-192.png 1x, /brand/click-icon-512.png 2x' };
}

export function ClickMark({ size = 28, title }: { size?: number; title?: string }) {
  return (
    <img className="click-mark" {...iconSources(size)} width={size} height={size} decoding="async" draggable={false}
      alt={title ?? ''} aria-hidden={title ? undefined : true} />
  );
}

export interface LogoProps {
  /** `light` = on light surfaces (navy wordmark); `dark` = on dark surfaces (white wordmark). */
  tone?: 'light' | 'dark';
  size?: number;
  /** Product name shown beside the logo, e.g. "Partner". It is a label, not part of the logo. */
  product?: string;
  className?: string;
}

export function Logo({ tone = 'light', size = 28, product, className = '' }: LogoProps) {
  return (
    <span className={`logo click-logo click-logo--${tone} ${className}`} aria-label={product ? `Click ${product}` : 'Click'} role="img">
      <ClickMark size={size} />
      <span className="click-logo__word" aria-hidden="true" style={{ fontSize: size * 0.8 }}>click</span>
      {product && <span className="click-logo__product" aria-hidden="true">{product}</span>}
    </span>
  );
}
