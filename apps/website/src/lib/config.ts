/**
 * Every destination outside the website, in one place. URLs are environment-driven (see .env.example) so the same
 * build works locally, on staging and in production. Components import these names instead of writing URLs.
 *
 * Customer actions only ever point at the customer app; partner actions only ever at the partner app.
 */
const trim = (u: string) => u.replace(/\/$/, '');

export const SITE_URL = trim(import.meta.env.VITE_SITE_URL ?? 'http://localhost:5178');
export const CUSTOMER_APP_URL = trim(import.meta.env.VITE_CUSTOMER_APP_URL ?? 'http://localhost:5173');
export const PARTNER_APP_URL = trim(import.meta.env.VITE_PARTNER_APP_URL ?? 'http://localhost:5174');
/** Click. Business OS: the internal workspace for the Click. team (staff sign-in only; not promoted on the site). */
export const OS_APP_URL = trim(import.meta.env.VITE_OS_APP_URL ?? 'http://localhost:5177');

/** A link into the Click. customer app, e.g. appLink('/food'). */
export const appLink = (path = '/') => `${CUSTOMER_APP_URL}${path}`;
/** A link into the Click. Partner app. */
export const partnerLink = (path = '/') => `${PARTNER_APP_URL}${path}`;

/** The customer app (web). Routes exist in apps/customer/src/App.tsx. */
export const CUSTOMER = {
  home: appLink('/'),
  buddy: appLink('/buddy'),
  activity: appLink('/activity'),
  wallet: appLink('/wallet'),
  rewards: appLink('/rewards'),
  settings: appLink('/settings'),
  help: appLink('/help'),
} as const;

/** The Click. Partner app (web). Routes exist in apps/partner/src/App.tsx. */
export const PARTNER = {
  /** Signed-in partners land on their workspace; anyone else is taken to partner sign-in. */
  open: partnerLink('/'),
  /** Sign-up and sign-in are the same phone step; new partners continue into onboarding. */
  join: partnerLink('/login'),
} as const;

/** Click. Business OS (staff only). Website enquiries reach it as Sales leads and CRM feedback (backend apps/website/os_bridge.py). */
export const TEAM = {
  signIn: `${OS_APP_URL}/login`,
} as const;
