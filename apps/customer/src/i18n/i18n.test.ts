import { describe, expect, it } from 'vitest';
import { en, type Key } from './en';
import { DICTIONARIES, LANGUAGES } from './index';

const placeholders = (s: string) => (s.match(/\{[a-z]+\}/g) ?? []).sort();

describe('translations', () => {
  it('offers the eight supported languages, each with a dictionary', () => {
    expect(LANGUAGES.map((l) => l.code)).toEqual(['en', 'hi', 'te', 'ta', 'kn', 'mr', 'bn', 'gu']);
    for (const l of LANGUAGES) expect(DICTIONARIES[l.code]).toBeTruthy();
  });

  it('every language translates every key and keeps the same placeholders', () => {
    const keys = Object.keys(en) as Key[];
    for (const [code, dict] of Object.entries(DICTIONARIES)) {
      const d = dict as Partial<Record<Key, string>>;
      const missing = keys.filter((k) => !d[k]?.trim());
      expect(missing, `${code} is missing keys`).toEqual([]);
      for (const k of keys) expect(placeholders(d[k]!), `${code} ${k}`).toEqual(placeholders(en[k]));
    }
  });

  it('never translates the Click. brand', () => {
    for (const [code, dict] of Object.entries(DICTIONARIES)) {
      const v = (dict as Partial<Record<Key, string>>)['explore.features'] ?? '';
      expect(v, code).toContain('Click.');
    }
  });
});
