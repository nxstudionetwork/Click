import { SERVICES } from './services';

/**
 * Company facts and public details used across the website. Everything here is shown to the public:
 * keep it true and checkable. Values left empty are simply not rendered (never a placeholder on the live site).
 */
export const COMPANY = {
  name: 'Click',
  brand: 'Click.',
  parent: 'IFX Group',
  tagline: 'Everything you need. One Click. away.',
  description:
    'Click. is a startup by IFX Group: one platform that connects people with the local businesses and service partners around them, for food, groceries, rides, shopping, parcels, travel, stays, shows and help at home.',
} as const;

/** Official contact details. Leave a value empty until it is real; empty values are hidden. */
export const CONTACT: { email: string; phone: string; hours: string; address: string } = {
  email: 'click.startup2026@gmail.com',
  /**
   * Full number in international form, e.g. '+91 98765 43210'. Set VITE_CONTACT_PHONE in the website's .env (or write
   * it here) once the official number is confirmed; empty hides the number and shows "opens soon".
   */
  phone: (import.meta.env.VITE_CONTACT_PHONE ?? '').trim(),
  /** When the phone line is answered, e.g. 'Mon–Sat, 9 am – 7 pm'. */
  hours: (import.meta.env.VITE_CONTACT_HOURS ?? '').trim(),
  /** Registered or office address, once it is public. */
  address: '',
};

/** Cities where Click. is live. Add a city here when it launches; `since` is optional, `lat`/`lon` place it on the globe. */
export interface City { name: string; region: string; since?: string; lat?: number; lon?: number }
export const CITIES: City[] = [
  { name: 'Hyderabad', region: 'Telangana', lat: 17.385, lon: 78.4867 },
  { name: 'Mumbai', region: 'Maharashtra', lat: 19.076, lon: 72.8777 },
];
export const cityList = () => {
  const n = CITIES.map((c) => c.name);
  return n.length < 2 ? n.join('') : `${n.slice(0, -1).join(', ')} & ${n[n.length - 1]}`;
};

/**
 * Official social accounts. Add the full URL once an account exists; platforms without a URL are not shown.
 * (No account is listed until it is real.)
 */
export type SocialId = 'instagram' | 'facebook' | 'x' | 'linkedin' | 'youtube';
export const SOCIALS: Record<SocialId, string> = {
  instagram: '',
  facebook: '',
  x: '',
  linkedin: '',
  youtube: '',
};
export const activeSocials = () => (Object.entries(SOCIALS) as [SocialId, string][]).filter(([, url]) => url);

/** Store listings. Buttons appear only once a real listing URL is set here. */
export const STORES: { android: string; ios: string } = { android: '', ios: '' };

/** Product facts (counted from the platform itself, not marketing estimates). */
export const FACTS = [
  { value: String(SERVICES.length), label: 'everyday services' },
  { value: '11', label: 'kinds of partner businesses' },
  { value: String(CITIES.length), label: CITIES.length === 1 ? 'city live' : 'cities live' },
  { value: '1', label: 'account for all of it' },
] as const;
