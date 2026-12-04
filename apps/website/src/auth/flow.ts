/**
 * In-progress sign-up state. The pending OTP lives in memory only; the backend-signed signup token (valid 20 minutes)
 * is kept in sessionStorage so a refresh during profile setup doesn't force a new code. Cleared when sign-up completes.
 */
import type { PhoneVerification } from '@click/phone-auth';

let pending: PhoneVerification | null = null;
const KEY = 'click.web.signup';
const LAST = 'click.lastPhone'; // shared with the Click app: the number that last signed in on this device

export const authFlow = {
  setPending(v: PhoneVerification | null) { pending = v; },
  getPending: () => pending,
  saveSignup(token: string, phoneNumber: string) {
    try { sessionStorage.setItem(KEY, JSON.stringify({ token, phoneNumber, at: Date.now() })); } catch { /* storage off */ }
  },
  getSignup(): { token: string; phoneNumber: string } | null {
    try {
      const v = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
      return v && Date.now() - v.at < 19 * 60_000 ? v : null;
    } catch { return null; }
  },
  clear() { pending = null; try { sessionStorage.removeItem(KEY); } catch { /* ignore */ } },
  rememberPhone(digits: string) { try { localStorage.setItem(LAST, digits); } catch { /* ignore */ } },
  lastPhone() { try { return localStorage.getItem(LAST) ?? ''; } catch { return ''; } },
};

/** Only same-site relative paths (no open redirects). */
export const safeNext = (next: string | null) => (next && next.startsWith('/') && !next.startsWith('//') ? next : '/account');
