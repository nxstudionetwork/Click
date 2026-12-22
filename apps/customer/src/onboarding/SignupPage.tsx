import { tr } from '../i18n';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { REFERRAL_KEY, readReferral } from '../pages/ReferralsPage';
import { Navigate, useNavigate } from 'react-router-dom';
import { ApiError, type AddressInput, type AddressLabel } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { onboarding } from '../auth/onboarding';
import { maskPhone } from '@click/phone-auth';
import { Button, Icon, TextArea, TextField } from '../components/ui';
import { api } from '../lib/api';
import { AuthLayout } from './AuthLayout';
import { addressLabel } from '../location/addressLabel';

const MAX = 5;
const LABELS: { id: AddressLabel; text: string }[] = [
  { id: 'home', get text() { return tr('nav.home'); } }, { id: 'work', get text() { return tr('s.work'); } }, { id: 'college', get text() { return tr('s.k_college'); } }, { id: 'family', get text() { return tr('s.k_family'); } }, { id: 'other', get text() { return tr('s.other'); } },
];
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
type Draft = AddressInput & { key: number };

const emptyDraft = (name: string, phone: string): Draft => ({
  key: Date.now(), label: 'home', recipientName: name, phone, line1: '', line2: '', landmark: '', city: '', state: '',
  postalCode: '', country: 'IN', isDefault: false, deliveryInstructions: '', latitude: null, longitude: null,
});

export function SignupPage() {
  const signup = onboarding.getSignup();
  const navigate = useNavigate();
  const { startSession, refreshUser } = useAuth();
  const [step, setStep] = useState<1 | 2>(1);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [avatar, setAvatar] = useState<File | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [addresses, setAddresses] = useState<Draft[]>([]);
  const [editing, setEditing] = useState<Draft | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const preview = useMemo(() => (avatar ? URL.createObjectURL(avatar) : null), [avatar]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  if (!signup) return <Navigate to="/login" replace />;
  const phone = signup.phoneNumber;

  function nextStep(e: FormEvent) {
    e.preventDefault();
    const err: Record<string, string> = {};
    if (name.trim().length < 2) err.name = tr('settings.nameTooShort');
    if (!EMAIL.test(email.trim())) err.email = tr('s.p_enter_a_valid_email_address');
    setErrors(err);
    if (Object.keys(err).length) return;
    setStep(2);
    if (!addresses.length) setEditing(emptyDraft(name.trim(), phone));
  }

  function pickAvatar(file: File | undefined) {
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) return setErrors((e) => ({ ...e, avatar: tr('s.p_use_a_jpg_png_or_webp') }));
    if (file.size > 5 * 1024 * 1024) return setErrors((e) => ({ ...e, avatar: tr('s.p_images_must_be_5_mb_or') }));
    setErrors((e) => ({ ...e, avatar: '' }));
    setAvatar(file);
  }

  function saveDraft(d: Draft) {
    setAddresses((list) => (list.some((a) => a.key === d.key) ? list.map((a) => (a.key === d.key ? d : a)) : [...list, d]));
    setEditing(null);
  }

  async function createAccount() {
    if (!addresses.length) return;
    setSubmitting(true); setErrors({});
    try {
      const session = await api.auth.completeSignup({
        signupToken: signup!.token, fullName: name.trim(), email: email.trim(),
        addresses: addresses.map(({ key: _k, ...a }) => a), ...(readReferral() ? { referralCode: readReferral() } : {}),
      });
      try { sessionStorage.removeItem(REFERRAL_KEY); } catch { /* ignore */ }
      startSession(session);
      onboarding.clear();
      // Photo is optional: if the upload fails the account still works and it can be added from Settings.
      if (avatar) await api.auth.uploadAvatar(avatar).then(refreshUser).catch(() => undefined);
      navigate('/welcome/card', { replace: true });
    } catch (err) {
      if (err instanceof ApiError && (err.code === 'signup_expired' || err.code === 'signup_invalid')) {
        onboarding.clear();
        navigate('/login', { replace: true, state: null });
        return;
      }
      if (err instanceof ApiError && err.code === 'email_taken') { setStep(1); setErrors({ email: err.message }); }
      else setErrors({ _: err instanceof Error ? err.message : tr('s.p_could_not_create_your_account') });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthLayout step={{ at: step, of: 2 }} back={step === 2 ? { to: '#', get label() { return tr('account.profile'); }, onClick: () => setStep(1) } : undefined}>
      {step === 1 ? (
        <form key="s1" className="stack step-in" onSubmit={nextStep} noValidate>
          <div className="auth-intro">
            <h1>{tr('s.welcome_to_click')}</h1>
            <p>{tr('s.let_s_create_your_profile')}</p>
          </div>
          <div className="avatar-pick">
            <label className="avatar-pick__circle" aria-label={tr('s.add_a_profile_photo_optional')}>
              {preview ? <img src={preview} alt={tr('s.your_profile_photo')} /> : <Icon name="camera" size={26} />}
              <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => pickAvatar(e.target.files?.[0])} />
            </label>
            <div className="small"><strong>{tr('s.profile_photo')}</strong><span className="muted" style={{ display: 'block' }}>{tr('s.optional_you_can_add_it_later')}</span></div>
          </div>
          {errors.avatar && <span className="field__error">{errors.avatar}</span>}
          <TextField label={tr('settings.fullName')} value={name} onChange={(e) => setName(e.target.value)} error={errors.name} autoComplete="name" maxLength={150} autoFocus />
          <TextField label={tr('help.email')} type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} autoComplete="email" inputMode="email" maxLength={254} />
          <div className="field">
            <span className="field__label">{tr('help.phone')}</span>
            <div className="verified-field"><span>{maskPhone(phone)}</span><span className="badge badge--accent"><Icon name="check" size={14} /> {tr('settings.verified')}</span></div>
          </div>
          <Button type="submit" block className="btn--lg">{tr('common.continue')}</Button>
        </form>
      ) : (
        <div key="s2" className="stack step-in">
          <div className="auth-intro">
            <h1>{tr('s.where_should_we_deliver')}</h1>
            <p>Add at least one place. You can save up to {MAX}.</p>
          </div>
          {addresses.map((a, idx) => (
            <div key={a.key} className="addr-card">
              <span className="list-row__icon"><Icon name="pin" size={18} /></span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <strong style={{ textTransform: 'capitalize' }}>{addressLabel(a.label)}</strong> {idx === 0 && <span className="badge">{tr('s.default')}</span>}
                <div className="small muted truncate">{[a.line1, a.line2, a.city, a.postalCode].filter(Boolean).join(', ')}</div>
              </div>
              <button className="icon-btn" aria-label={`Edit ${a.label} address`} onClick={() => setEditing(a)}><Icon name="settings" size={18} /></button>
              <button className="icon-btn" aria-label={`Remove ${a.label} address`} onClick={() => setAddresses((l) => l.filter((x) => x.key !== a.key))}><Icon name="close" size={18} /></button>
              {idx > 0 && <button className="link-btn small" onClick={() => setAddresses((l) => [a, ...l.filter((x) => x.key !== a.key)])}>{tr('s.make_default')}</button>}
            </div>
          ))}
          {editing ? (
            <AddressDraftForm draft={editing} onSave={saveDraft} onCancel={addresses.length ? () => setEditing(null) : undefined} />
          ) : addresses.length < MAX ? (
            <Button variant="outline" onClick={() => setEditing(emptyDraft(name.trim(), phone))}><Icon name="plus" size={18} /> {tr('s.add_another_place')}</Button>
          ) : <p className="small muted">You’ve added the maximum of {MAX} places.</p>}
          {errors._ && <p className="field__error" role="alert">{errors._}</p>}
          {!editing && (
            <Button block className="btn--lg" loading={submitting} disabled={!addresses.length} onClick={createAccount}>{tr('s.create_my_click_account')}</Button>
          )}
        </div>
      )}
    </AuthLayout>
  );
}

function AddressDraftForm({ draft, onSave, onCancel }: { draft: Draft; onSave: (d: Draft) => void; onCancel?: () => void }) {
  const [d, setD] = useState(draft);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [locating, setLocating] = useState<'idle' | 'busy' | 'denied' | 'unavailable'>('idle');
  const set = (k: keyof AddressInput) => (e: { target: { value: string } }) => setD((x) => ({ ...x, [k]: e.target.value }));

  function locate() {
    if (!('geolocation' in navigator)) return setLocating('unavailable');
    setLocating('busy');
    navigator.geolocation.getCurrentPosition(
      (pos) => { setD((x) => ({ ...x, latitude: pos.coords.latitude.toFixed(6), longitude: pos.coords.longitude.toFixed(6) })); setLocating('idle'); },
      (err) => setLocating(err.code === err.PERMISSION_DENIED ? 'denied' : 'unavailable'),
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    const req: (keyof AddressInput)[] = ['recipientName', 'phone', 'line1', 'city', 'postalCode'];
    const err = Object.fromEntries(req.filter((k) => !String(d[k] ?? '').trim()).map((k) => [k, tr('s.p_required')]));
    if (d.phone && !/^\+?[0-9 -]{7,20}$/.test(d.phone)) err.phone = tr('s.p_enter_a_valid_phone_number');
    setErrors(err);
    if (!Object.keys(err).length) onSave(d);
  }

  return (
    <form className="stack addr-form" onSubmit={submit} noValidate>
      <div className="chips" role="radiogroup" aria-label={tr('s.label')} style={{ flexWrap: 'wrap' }}>
        {LABELS.map((l) => <button key={l.id} type="button" className="chip" aria-pressed={d.label === l.id} onClick={() => setD((x) => ({ ...x, label: l.id }))}>{l.text}</button>)}
      </div>
      <button type="button" className="locate-btn" onClick={locate} disabled={locating === 'busy'}>
        <Icon name="pin" size={18} />
        {d.latitude ? `Location pinned (${Number(d.latitude).toFixed(4)}, ${Number(d.longitude).toFixed(4)})` : locating === 'busy' ? tr('s.p_finding_your_location') : tr('s.p_pin_my_current_location')}
      </button>
      {locating === 'denied' && <span className="small muted">{tr('s.location_permission_is_off_no_proble')}</span>}
      {locating === 'unavailable' && <span className="small muted">{tr('s.couldn_t_get_your_location_type_your')}</span>}
      <div className="form-grid">
        <TextField className="span-2" label={tr('s.house_flat_floor')} value={d.line1} onChange={set('line1')} error={errors.line1} autoComplete="address-line1" />
        <TextField className="span-2" label={tr('s.street_and_area')} value={d.line2} onChange={set('line2')} autoComplete="address-line2" />
        <TextField label={tr('s.city')} value={d.city} onChange={set('city')} error={errors.city} autoComplete="address-level2" />
        <TextField label={tr('s.pin_code')} value={d.postalCode} onChange={set('postalCode')} error={errors.postalCode} inputMode="numeric" autoComplete="postal-code" />
        <TextField label={tr('s.state')} value={d.state} onChange={set('state')} autoComplete="address-level1" />
        <TextField label={tr('s.landmark_optional')} value={d.landmark} onChange={set('landmark')} />
        <TextField label={tr('s.receiver_s_name')} value={d.recipientName} onChange={set('recipientName')} error={errors.recipientName} autoComplete="name" />
        <TextField label={tr('s.receiver_s_phone')} type="tel" value={d.phone} onChange={set('phone')} error={errors.phone} autoComplete="tel" />
        <TextArea className="span-2" label={tr('s.delivery_instructions_optional')} value={d.deliveryInstructions ?? ''} onChange={set('deliveryInstructions')} maxLength={200} rows={2} placeholder="e.g. Ring the bell twice" />
      </div>
      <div className="row">
        <Button type="submit">{tr('s.save_place')}</Button>
        {onCancel && <Button variant="ghost" onClick={onCancel}>{tr('common.cancel')}</Button>}
      </div>
    </form>
  );
}
