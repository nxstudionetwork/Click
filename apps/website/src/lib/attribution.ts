/**
 * Social and campaign attribution. When someone arrives from a post or ad link that carries utm_* tags
 * (e.g. ?utm_source=instagram&utm_medium=social&utm_campaign=hyd_launch), the first set of tags in the visit is kept in
 * sessionStorage and added to the contact form's `page`. The API turns it into the lead's source and campaign in
 * Business OS, so Marketing can see which posts bring partners and customers. Nothing is sent anywhere else.
 */
const KEY = 'click.site.utm';
const TAGS = ['utm_source', 'utm_medium', 'utm_campaign', 'utm_content'] as const;

/** Call once on load: remembers the visit's first utm tags. */
export function captureAttribution(search = typeof window !== 'undefined' ? window.location.search : '') {
  if (typeof window === 'undefined') return;
  try {
    if (sessionStorage.getItem(KEY)) return;
    const q = new URLSearchParams(search);
    const kept = new URLSearchParams();
    TAGS.forEach((t) => { const v = q.get(t)?.trim().slice(0, 80); if (v) kept.set(t, v); });
    if ([...kept.keys()].length) sessionStorage.setItem(KEY, kept.toString());
  } catch { /* storage blocked: attribution is optional */ }
}

/** `path` with the visit's utm tags appended, e.g. '/contact?utm_source=instagram&…'. */
export function withAttribution(path: string) {
  if (typeof window === 'undefined') return path;
  let tags = '';
  try { tags = sessionStorage.getItem(KEY) ?? ''; } catch { /* ignore */ }
  if (!tags) return path;
  return `${path}${path.includes('?') ? '&' : '?'}${tags}`;
}

/**
 * Share links for promoting Click. These are the platforms' own share pages (no Click. account needed), so they work
 * before the official profiles exist. Shares are tagged so visits they bring are attributed.
 */
export function shareLinks(url: string, text: string) {
  const tag = (src: string) => `${url}${url.includes('?') ? '&' : '?'}utm_source=${src}&utm_medium=social&utm_campaign=share`;
  const e = encodeURIComponent;
  return [
    { id: 'whatsapp', name: 'WhatsApp', href: `https://wa.me/?text=${e(`${text} ${tag('whatsapp')}`)}` },
    { id: 'x', name: 'X', href: `https://x.com/intent/post?text=${e(text)}&url=${e(tag('x'))}` },
    { id: 'facebook', name: 'Facebook', href: `https://www.facebook.com/sharer/sharer.php?u=${e(tag('facebook'))}` },
    { id: 'linkedin', name: 'LinkedIn', href: `https://www.linkedin.com/sharing/share-offsite/?url=${e(tag('linkedin'))}` },
  ] as const;
}
