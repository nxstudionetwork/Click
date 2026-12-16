import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../auth/AuthProvider';
import { api } from '../lib/api';
import { en, type Key } from './en';
import { hi } from './hi';
import { te } from './te';
import { ta } from './ta';
import { kn } from './kn';
import { mr } from './mr';
import { bn } from './bn';
import { gu } from './gu';

/**
 * Click. internationalisation. Strings live in per-language dictionaries (en is the source of truth and complete;
 * other languages fall back to English key by key, never to an empty string). The chosen language is stored on the
 * customer's account (/customer/preferences) and mirrored locally for signed-out screens. Add a language by adding a
 * dictionary here and its code to the backend's CustomerProfile.language choices; only languages with a dictionary
 * are offered.
 */
export const DICTIONARIES = { en, hi, te, ta, kn, mr, bn, gu } as const;
export type Lang = keyof typeof DICTIONARIES;
export const LANGUAGES: { code: Lang; label: string; native: string; english: string }[] = [
  { code: 'en', label: 'English', native: 'English', english: 'English' },
  { code: 'hi', label: 'हिन्दी', native: 'हिन्दी', english: 'Hindi' },
  { code: 'te', label: 'తెలుగు', native: 'తెలుగు', english: 'Telugu' },
  { code: 'ta', label: 'தமிழ்', native: 'தமிழ்', english: 'Tamil' },
  { code: 'kn', label: 'ಕನ್ನಡ', native: 'ಕನ್ನಡ', english: 'Kannada' },
  { code: 'mr', label: 'मराठी', native: 'मराठी', english: 'Marathi' },
  { code: 'bn', label: 'বাংলা', native: 'বাংলা', english: 'Bengali' },
  { code: 'gu', label: 'ગુજરાતી', native: 'ગુજરાતી', english: 'Gujarati' },
];
const KEY = 'click.lang';

type Vars = Record<string, string | number>;
interface I18n { lang: Lang; setLang: (l: Lang) => void; t: (k: Key, vars?: Vars) => string }

/** Fills {placeholders}; shared by the provider and the English fallback used outside it (tests, early errors). */
const fill = (s: string, vars?: Vars) => { let out = s; if (vars) for (const [n, v] of Object.entries(vars)) out = out.replaceAll(`{${n}}`, String(v)); return out; };
let currentLang: Lang = 'en';
/** For plain helpers outside components (e.g. order status labels): translates in the language currently in use. */
/** The language in use, for plain helpers that format dates. */
export const currentLanguage = (): Lang => currentLang;
export const tr = (k: Key, vars?: Vars) => fill((DICTIONARIES[currentLang] as Partial<Record<Key, string>>)[k] ?? en[k] ?? k, vars);
const Ctx = createContext<I18n>({ lang: 'en', setLang: () => {}, t: (k, vars) => fill(en[k] ?? k, vars) });

function readLocal(): Lang {
  try { const v = localStorage.getItem(KEY); return v && v in DICTIONARIES ? (v as Lang) : 'en'; } catch { return 'en'; }
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  const [lang, setLangState] = useState<Lang>(readLocal);
  const prefs = useQuery({ queryKey: ['customer', 'preferences'], queryFn: api.money.preferences.get, enabled: status === 'authenticated', staleTime: 5 * 60_000 });
  // After sign-in the account's language wins, except when the account still has the default and the customer already
  // chose a language on this device (e.g. before signing in): then that choice is saved to the account instead.
  useEffect(() => {
    const server = prefs.data?.language;
    if (!server || server === lang) return;
    if (server === 'en' && lang !== 'en') { void api.money.preferences.set({ language: lang }).catch(() => undefined); return; }
    if (server in DICTIONARIES) setLangState(server as Lang);
  }, [prefs.data?.language]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    document.documentElement.lang = lang;
    try { localStorage.setItem(KEY, lang); } catch { /* private mode */ }
  }, [lang]);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    if (status === 'authenticated') void api.money.preferences.set({ language: l }).catch(() => undefined);
  }, [status]);
  currentLang = lang; // keep plain helpers (tr) in step with what this provider renders
  const t = useCallback((k: Key, vars?: Vars) => {
    return fill((DICTIONARIES[lang] as Partial<Record<Key, string>>)[k] ?? en[k] ?? k, vars);
  }, [lang]);
  const value = useMemo(() => ({ lang, setLang, t }), [lang, setLang, t]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useI18n = () => useContext(Ctx);
export const useT = () => useContext(Ctx).t;
