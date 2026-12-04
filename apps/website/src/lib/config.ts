/**
 * Where the website sends people. Everything is environment-driven (see .env.example) so the same build works
 * locally, on staging and in production.
 */
const trim = (u: string) => u.replace(/\/$/, '');

export const SITE_URL = trim(import.meta.env.VITE_SITE_URL ?? 'http://localhost:5178');
export const CUSTOMER_APP_URL = trim(import.meta.env.VITE_CUSTOMER_APP_URL ?? 'http://localhost:5173');
export const PARTNER_APP_URL = trim(import.meta.env.VITE_PARTNER_APP_URL ?? 'http://localhost:5174');

/** A link into the Click customer app, e.g. appLink('/food'). */
export const appLink = (path = '/') => `${CUSTOMER_APP_URL}${path}`;
export const partnerLink = (path = '/') => `${PARTNER_APP_URL}${path}`;
