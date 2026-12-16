import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { Session, User } from '@click/api';
import { api, refreshSession, session } from '../lib/api';

type Status = 'loading' | 'authenticated' | 'anonymous';

interface AuthValue {
  status: Status;
  user: User | null;
  /** True after the visitor signs out in this tab (so pages can go home instead of asking them to sign in). */
  signedOut: boolean;
  startSession: (s: Session) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

/**
 * The visitor's Click session. Restored from the shared httpOnly refresh cookie, so someone signed in to the Click app
 * is signed in here too (and the other way round, on the same site).
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<Status>('loading');
  const [signedOut, setSignedOut] = useState(false);

  const apply = useCallback((s: Session | null) => {
    session.set(s?.access ?? null);
    setUser(s?.user ?? null);
    setStatus(s ? 'authenticated' : 'anonymous');
  }, []);

  useEffect(() => { void refreshSession().then(apply); }, [apply]);
  useEffect(() => session.subscribe((t) => { if (!t) { setUser(null); setStatus('anonymous'); } }), []);

  const value = useMemo<AuthValue>(() => ({
    status, user, signedOut,
    startSession: (s) => { setSignedOut(false); apply(s); },
    logout: async () => { await api.auth.logout().catch(() => undefined); setSignedOut(true); apply(null); },
  }), [status, user, signedOut, apply]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}

export const initials = (name: string) => name.trim().split(/\s+/).slice(0, 2).map((p) => p[0]?.toUpperCase() ?? '').join('') || 'C';
