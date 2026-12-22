import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type NotificationPrefs } from '@click/api';
import { maskPhone } from '@click/phone-auth';
import { useAuth } from '../auth/AuthProvider';
import { useAppearance, type Appearance } from '../appearance';
import { BackBar } from '../components/layout/BackBar';
import { Button, Icon, Sheet, Skeleton, TextField, useToast, type IconName } from '../components/ui';
import { DeleteAccount } from '../features/profile/DeleteAccount';
import { iconFor } from '../features/money/parts';
import { LANGUAGES, useI18n, type Lang } from '../i18n';
import type { Key } from '../i18n/en';
import { api } from '../lib/api';

const APPEARANCES: { id: Appearance; key: Key; icon: IconName }[] = [
  { id: 'light', key: 'appearance.light', icon: 'eye' },
  { id: 'dark', key: 'appearance.dark', icon: 'eyeOff' },
  { id: 'system', key: 'appearance.system', icon: 'device' },
];

/**
 * Settings: one place for the customer's account, preferences, notifications, privacy and help. Grouped rows that
 * read top to bottom; every change saves straight away (no hidden "save" step), except editing the name.
 */
export function SettingsPage() {
  const { user, logout } = useAuth();
  const { t, lang } = useI18n();
  const [langOpen, setLangOpen] = useState(false);
  const current = LANGUAGES.find((l) => l.code === lang);
  useEffect(() => { if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView(); }, []);

  return (
    <div className="set-page">
      <BackBar fallback="/account" />
      <header className="set-head">
        <h1>{t('settings.title')}</h1>
        <p>{t('settings.subtitle')}</p>
      </header>

      <ProfileCard />

      <Group id="preferences" title={t('settings.preferences')}>
        <Row icon="globe" title={t('settings.language')} value={current ? `${current.native} · ${current.english}` : ''} onClick={() => setLangOpen(true)} />
        <AppearanceRow />
        <PersonaliseRow />
      </Group>

      <NotificationGroup />

      <Group id="privacy" title={t('settings.privacySecurity')}>
        <Row icon="shield" title={t('settings.signIns')} hint={t('settings.signInsHint')} to="/safety" />
        <Row icon="pin" title={t('account.addresses')} hint={t('account.addressesHint')} to="/account/addresses" />
        <Row icon="card" title={t('account.payments')} hint={t('account.paymentsHint')} to="/account/payments" />
        <BuddyMemoryRow />
        <div className="set-row set-row--static"><span className="set-row__icon set-row__icon--danger"><Icon name="alert" size={18} /></span>
          <span className="set-row__text"><strong>{t('settings.deleteAccount')}</strong><span>{t('settings.deleteAccountHint')}</span></span>
          <DeleteAccount /></div>
      </Group>

      <Group id="help" title={t('settings.help')}>
        <Row icon="help" title={t('quick.help')} to="/help" />
        <Row icon="book" title={t('account.about')} to="/about" />
        <Row icon="receipt" title={t('account.terms')} to="/terms" />
        <Row icon="eye" title={t('account.privacy')} to="/privacy" />
      </Group>

      <section className="set-signout">
        <Button variant="outline" block onClick={() => void logout()}><Icon name="logout" size={18} /> {t('settings.signOut')}</Button>
        <p className="small muted">{t('settings.signOutHint')}{user?.customerCode ? ` · ${user.customerCode}` : ''}</p>
      </section>

      <LanguageSheet open={langOpen} onClose={() => setLangOpen(false)} />
    </div>
  );
}

function Group({ id, title, hint, children }: { id: string; title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="set-group" id={id} aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`} className="set-group__h">{title}</h2>
      {hint && <p className="set-group__hint small">{hint}</p>}
      <div className="set-card">{children}</div>
    </section>
  );
}

function Row({ icon, title, hint, value, to, onClick }: { icon: IconName; title: string; hint?: string; value?: string; to?: string; onClick?: () => void }) {
  const body = (
    <>
      <span className="set-row__icon"><Icon name={icon} size={18} /></span>
      <span className="set-row__text"><strong>{title}</strong>{hint && <span>{hint}</span>}</span>
      {value && <span className="set-row__value">{value}</span>}
      <Icon name="right" size={18} className="set-row__chev" />
    </>
  );
  return to ? <Link to={to} className="set-row">{body}</Link> : <button type="button" className="set-row" onClick={onClick}>{body}</button>;
}

/** Name, Click. ID, phone and email; the name can be edited here. */
function ProfileCard() {
  const { user, refreshUser } = useAuth();
  const { t } = useI18n();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(user?.fullName ?? '');
  const [error, setError] = useState('');
  const save = useMutation({
    mutationFn: () => api.auth.updateMe({ fullName: name.trim() }),
    onSuccess: (u) => { refreshUser(u); setEditing(false); toast(t('settings.nameSaved')); },
    onError: (e) => setError(e instanceof ApiError ? (e.fieldErrors().fullName ?? e.message) : t('common.error')),
  });
  useEffect(() => { if (!editing) setName(user?.fullName ?? ''); }, [user, editing]);
  if (!user) return <Skeleton height={120} radius={20} />;
  const submit = (e: FormEvent) => { e.preventDefault(); setError(''); if (name.trim().length < 2) { setError(t('settings.nameTooShort')); return; } save.mutate(); };
  return (
    <section className="set-profile" aria-label={t('settings.account')}>
      <span className="set-profile__avatar" aria-hidden="true">{user.avatarUrl ? <img src={user.avatarUrl} alt="" /> : (user.fullName || '?')[0]!.toUpperCase()}</span>
      <div className="set-profile__text">
        {editing ? (
          <form onSubmit={submit} className="set-profile__form" noValidate>
            <TextField label={t('settings.fullName')} value={name} onChange={(e) => setName(e.target.value)} error={error} autoComplete="name" maxLength={150} autoFocus />
            <div className="row" style={{ gap: 8 }}>
              <Button type="submit" size="sm" loading={save.isPending}>{t('common.save')}</Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => { setEditing(false); setError(''); }}>{t('common.cancel')}</Button>
            </div>
          </form>
        ) : (
          <>
            <strong className="set-profile__name">{user.fullName}</strong>
            <span className="set-profile__meta"><span className="mono">{user.customerCode}</span> · {maskPhone(user.phone)}{user.phoneVerified && <> · <Icon name="check" size={12} /> {t('settings.verified')}</>}</span>
            <span className="set-profile__meta">{user.email || t('settings.noEmail')}</span>
            <button type="button" className="set-link" onClick={() => setEditing(true)}><Icon name="edit" size={14} /> {t('settings.editName')}</button>
          </>
        )}
      </div>
      <Link to="/account" className="set-profile__go" aria-label={t('account.profile')}><Icon name="right" size={18} /></Link>
    </section>
  );
}

function AppearanceRow() {
  const { appearance, setAppearance } = useAppearance();
  const { t } = useI18n();
  return (
    <div className="set-row set-row--static set-row--stack">
      <span className="set-row__icon"><Icon name="settings" size={18} /></span>
      <span className="set-row__text"><strong id="appearance-h">{t('settings.appearance')}</strong><span>{t('settings.appearanceHint')}</span></span>
      <div className="set-seg" role="radiogroup" aria-labelledby="appearance-h">
        {APPEARANCES.map((a) => (
          <button key={a.id} type="button" role="radio" aria-checked={appearance === a.id} className="set-seg__opt" onClick={() => setAppearance(a.id)}>
            <Icon name={a.icon} size={16} /> {t(a.key)}
          </button>
        ))}
      </div>
    </div>
  );
}

function Switch({ checked, disabled, label, onChange }: { checked: boolean; disabled?: boolean; label: string; onChange: (v: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} className="set-switch" onClick={() => onChange(!checked)}>
      <span className="set-switch__knob" />
    </button>
  );
}

function PersonaliseRow() {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const prefs = useQuery({ queryKey: ['customer', 'preferences'], queryFn: api.money.preferences.get });
  const save = useMutation({
    mutationFn: (v: boolean) => api.money.preferences.set({ personalized: v }),
    onSuccess: (d) => { qc.setQueryData(['customer', 'preferences'], d); void qc.invalidateQueries({ queryKey: ['search'] }); toast(t('settings.saved')); },
    onError: () => toast(t('common.error'), 'error'),
  });
  return (
    <div className="set-row set-row--static">
      <span className="set-row__icon"><Icon name="sparkle" size={18} /></span>
      <span className="set-row__text"><strong>{t('settings.personalised')}</strong><span>{t('settings.personalisedHint')}</span></span>
      <Switch checked={prefs.data?.personalized ?? true} disabled={!prefs.data || save.isPending} label={t('settings.personalised')} onChange={(v) => save.mutate(v)} />
    </div>
  );
}

/** Notification categories with on/off switches (the server decides which are always on). */
function NotificationGroup() {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const p = useQuery({ queryKey: ['notifications', 'prefs'], queryFn: api.money.notifications.prefs });
  const save = useMutation({
    mutationFn: api.money.notifications.setPrefs,
    onSuccess: (d) => { qc.setQueryData(['notifications', 'prefs'], d); toast(t('settings.saved')); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t('common.error'), 'error'),
  });
  return (
    <Group id="notifications" title={t('settings.notifications')} hint={t('settings.notificationsHint')}>
      {p.isError ? <p className="set-row set-row--static small">{t('common.error')}</p> : !p.data ? <Skeleton height={160} /> : p.data.categories.map((c) => {
        const on = !p.data.muted.includes(c.code);
        return (
          <div key={c.code} className="set-row set-row--static">
            <span className="set-row__icon"><Icon name={iconFor(c.code)} size={18} /></span>
            <span className="set-row__text"><strong>{c.label}</strong>{!c.mutable && <span>{t('settings.alwaysOn')}</span>}</span>
            <Switch checked={on} disabled={!c.mutable || save.isPending} label={c.label}
              onChange={() => save.mutate(on ? [...p.data.muted, c.code] : p.data.muted.filter((m) => m !== c.code))} />
          </div>
        );
      })}
      {p.data?.whatsapp?.available && <WhatsAppRows prefs={p.data} />}
    </Group>
  );
}

/** WhatsApp is opt-in (WhatsApp's rule and ours): updates and offers are separate switches, both off until you turn them on. */
function WhatsAppRows({ prefs }: { prefs: NotificationPrefs }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: api.money.notifications.setWhatsApp,
    onSuccess: (d) => { qc.setQueryData(['notifications', 'prefs'], d); toast(t('settings.saved')); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t('common.error'), 'error'),
  });
  const rows = [
    { key: 'updates' as const, title: t('settings.waUpdates'), hint: t('settings.waUpdatesHint') },
    { key: 'offers' as const, title: t('settings.waOffers'), hint: t('settings.waOffersHint') },
  ];
  return <>{rows.map((r) => (
    <div key={r.key} className="set-row set-row--static">
      <span className="set-row__icon set-row__icon--wa"><Icon name="chat" size={18} /></span>
      <span className="set-row__text"><strong>{r.title}</strong><span>{r.hint}</span></span>
      <Switch checked={prefs.whatsapp[r.key]} disabled={save.isPending} label={r.title} onChange={() => save.mutate({ [r.key]: !prefs.whatsapp[r.key] })} />
    </div>
  ))}</>;
}

function LanguageSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { lang, setLang, t } = useI18n();
  const toast = useToast();
  const pick = (code: Lang) => { setLang(code); onClose(); toast(t('settings.saved')); };
  return (
    <Sheet open={open} onClose={onClose} label={t('settings.chooseLanguage')}>
      <div className="set-sheet">
        <div className="spread"><h2>{t('settings.chooseLanguage')}</h2><button className="icon-btn" aria-label={t('common.close')} onClick={onClose}><Icon name="close" /></button></div>
        <ul className="set-langs" role="radiogroup" aria-label={t('settings.chooseLanguage')}>
          {LANGUAGES.map((l) => (
            <li key={l.code}>
              <button type="button" role="radio" aria-checked={lang === l.code} className="set-lang" lang={l.code} onClick={() => pick(l.code)}>
                <span className="set-lang__native">{l.native}</span>
                <span className="set-lang__en" lang="en">{l.english}</span>
                {lang === l.code && <Icon name="check" size={18} />}
              </button>
            </li>
          ))}
        </ul>
        <p className="small muted">{t('settings.languageHint')}</p>
      </div>
    </Sheet>
  );
}

/** What Buddy learned about this customer (trip style, ride type, phrasings they taught it) — visible and forgettable. */
function BuddyMemoryRow() {
  const { t } = useI18n();
  const toast = useToast();
  const qc = useQueryClient();
  const memory = useQuery({ queryKey: ['buddy', 'memory'], queryFn: () => api.buddy.memory() });
  const forget = useMutation({
    mutationFn: () => api.buddy.forget(),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['buddy', 'memory'] }); toast(t('settings.buddyForgotten')); },
    onError: () => toast(t('common.error')),
  });
  const lines = memory.data?.lines ?? [];
  return (
    <div className="set-row set-row--static"><span className="set-row__icon"><Icon name="sparkle" size={18} /></span>
      <span className="set-row__text"><strong>{t('settings.buddyMemory')}</strong>
        <span>{memory.isLoading ? t('settings.buddyMemoryHint') : lines.length ? lines.join(' ') : t('settings.buddyNothing')}</span></span>
      {lines.length > 0 && <Button variant="outline" size="sm" loading={forget.isPending} onClick={() => forget.mutate()}>{t('settings.buddyForget')}</Button>}
    </div>
  );
}
