/**
 * Which pages each team role can open — the app's mirror of the server's rules (backend apps/partners/urls.py ACCESS).
 * Used only to hide links and explain a locked page; the server refuses anything a role may not do.
 *
 * 1 = staff (orders, bookings, check-in, stock), 2 = manager (offerings, prices, offers, Buzz, insights, team),
 * 3 = owner (money, documents, business profile, the driver's own account).
 */
import type { PartnerState } from '@click/api';

export type Level = 1 | 2 | 3;

const OWNER_ONLY = [/^\/payments/, /^\/wallet/, /^\/documents/, /^\/profile/, /^\/driver\//, /^\/services\//, /^\/events\//, /^\/bus\//, /^\/onboarding/];
const MANAGER_UP = [/^\/earnings/, /\/insights$/, /\/offers$/, /^\/buzz/, /^\/settings/, /^\/team/, /^\/reviews/, /^\/help\/requests/,
  /^\/parcel\/(preferences|earnings)/, /^\/pharmacy\/compliance/, /^\/trips\/photos/];

export function levelFor(path: string): Level {
  if (OWNER_ONLY.some((r) => r.test(path))) return 3;
  if (MANAGER_UP.some((r) => r.test(path))) return 2;
  return 1;
}

/** The signed-in person's level; a business without team data (older server) is treated as the owner's. */
export function levelOf(state: PartnerState | undefined): Level {
  return state?.membership?.level ?? 3;
}

export const canOpen = (state: PartnerState | undefined, path: string) => levelOf(state) >= levelFor(path);

export const NEEDS: Record<Level, string> = { 1: 'staff', 2: 'a manager or the owner', 3: 'the business owner' };
