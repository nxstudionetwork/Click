import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError, type AddressLabel, type User } from '@click/api';
import { formatIndianMobile, INDIA, maskPhone, nationalDigits, phoneAuth, PhoneAuthError, toE164, type OtpChannel } from '@click/phone-auth';
import { ClickMark, Icon, Logo } from '@click/ui';
import { useAuth } from '../../auth/AuthProvider';
import { authFlow, safeNext } from '../../auth/flow';
import { SERVICES, photoSrc } from '../../content/services';
import { api } from '../../lib/api';
import { CUSTOMER } from '../../lib/config';
import { vars } from '../../lib/style';
import { OtpInput } from './OtpInput';

type Mode = 'login' | 'signup';
type Step = 'phone' | 'code' | 'profile' | 'address' | 'done';
const RESEND_AFTER = 30;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const LABELS: { id: AddressLabel; text: string }[] = [{ id: 'home', text: 'Home' }, { id: 'work', text: 'Work' }, { id: 'college', text: 'College' }, { id: 'family', text: 'Family' }, { id: 'other', text: 'Other' }];

const apiMessage = (err: unknown, fallback: string) =>
  err instanceof PhoneAuthError ? err.message
    : err instanceof ApiError && err.code === 'network_error' ? 'We couldn’t reach Click. Check your connection and try again.'
      : err instanceof ApiError ? err.message : fallback;

/**
 * Sign in and create an account on the shared Click identity: phone → one-time code → (new customers) profile → first
 * address → done. The resulting session is the same one the Click app uses.
 */
export function AuthPage({ mode }: { mode: Mode }) {
  const { status, startSession } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get('next'));
  // ?next=app: the visitor came to use Click., so after signing in they go straight to the Click. app (same session).
  const toApp = params.get('next') === 'app';
  const resumable = typeof window !== 'undefined' ? authFlow.getSignup() : null;

  const [step, setStep] = useState<Step>(resumable ? 'profile' : 'phone');
  const [phone, setPhone] = useState(resumable?.phoneNumber ?? '');
  const [created, setCreated] = useState<User | null>(null);
  const [welcomeBack, setWelcomeBack] = useState(false);

  // Already signed in (and not in the middle of finishing sign-up here): go to the account page.
  if (status === 'authenticated' && step === 'phone') return toApp ? <GoToApp /> : <Navigate to={next} replace />;

  const finishSignIn = (signedUp: boolean) => {
    if (signedUp) return;
    setWelcomeBack(true);
    if (toApp) window.location.assign(CUSTOMER.home);
    else navigate(next, { replace: true, state: { welcome: true } });
  };

  const stepsOf = ['phone', 'code', 'profile', 'address'] as const;
  const progress = step === 'done' ? 4 : stepsOf.indexOf(step as (typeof stepsOf)[number]);
  const isNewAccount = step === 'profile' || step === 'address' || step === 'done';

  return (
    <AuthShell>
      <div className="auth-top">
        <Link to="/" className="auth-top__back"><Icon name="back" size={18} /> Back to site</Link>
        {step === 'phone' && (mode === 'login'
          ? <span className="auth-top__switch">New here? <Link to={`/signup${params.toString() ? `?${params}` : ''}`}>Create account</Link></span>
          : <span className="auth-top__switch">Have an account? <Link to={`/login${params.toString() ? `?${params}` : ''}`}>Sign in</Link></span>)}
      </div>

      <div className="auth-card">
        {(mode === 'signup' || isNewAccount) && step !== 'done' && (
          <ol className="auth-steps" aria-label="Account creation steps">
            {['Phone', 'Verify', 'Profile', 'Address'].map((s, i) => (
              <li key={s} className={i < progress ? 'done' : i === progress ? 'current' : ''} aria-current={i === progress ? 'step' : undefined}>
                <span>{i < progress ? <Icon name="check" size={12} /> : i + 1}</span>{s}
              </li>
            ))}
          </ol>
        )}

        {step === 'phone' && (
          <PhoneStep mode={mode} onSent={(p) => { setPhone(p); setStep('code'); }} />
        )}
        {step === 'code' && (
          <CodeStep phone={phone} onBack={() => setStep('phone')}
            onAuthenticated={(s) => { authFlow.clear(); startSession(s); finishSignIn(false); }}
            onNewCustomer={(token, phoneNumber) => { authFlow.setPending(null); authFlow.saveSignup(token, phoneNumber); setPhone(phoneNumber); setStep('profile'); }} />
        )}
        {(step === 'profile' || step === 'address') && (
          <ProfileSteps step={step} phone={phone} setStep={setStep}
            onCreated={(u) => { setCreated(u); setStep('done'); }}
            onRestart={() => { authFlow.clear(); setStep('phone'); }} />
        )}
        {step === 'done' && created && <DoneStep user={created} />}
        {welcomeBack && <p className="sr-only" role="status">Signed in</p>}
      </div>
    </AuthShell>
  );
}

function PhoneStep({ mode, onSent }: { mode: Mode; onSent: (phoneE164: string) => void }) {
  const [number, setNumber] = useState(() => (typeof window !== 'undefined' ? nationalDigits(authFlow.lastPhone()) : ''));
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [onWhatsApp, setOnWhatsApp] = useState(false);
  useEffect(() => { let live = true; void phoneAuth.channels?.().then((c) => { if (live) setOnWhatsApp(c.whatsapp); }); return () => { live = false; }; }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const digits = nationalDigits(number);
    if (digits.length < 10) { setError('Enter your 10-digit mobile number.'); return; }
    if (!INDIA.pattern.test(digits)) { setError('Indian mobile numbers start with 6, 7, 8 or 9.'); return; }
    setError(''); setSending(true);
    try {
      const pending = await phoneAuth.start(toE164(INDIA, digits));
      authFlow.setPending(pending);
      onSent(pending.phoneNumber);
    } catch (err) {
      setError(apiMessage(err, 'Something went wrong. Please try again.'));
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="auth-form step-in" onSubmit={submit} noValidate>
      <div className="auth-intro">
        <h1>{mode === 'login' ? <>Welcome back to Click<span className="brand-dot">.</span></> : <>Create your Click<span className="brand-dot">.</span> account</>}</h1>
        <p>{mode === 'login' ? 'Sign in with your mobile number. No password needed.' : 'One account for everything on Click. It takes less than a minute.'}</p>
      </div>
      <div className="fld">
        <label className="label" htmlFor="phone">Mobile number</label>
        <div className={`phone-field ${error ? 'phone-field--error' : ''}`}>
          <span className="phone-field__dial"><span className="flag-in" aria-hidden="true" /> +91</span>
          <input id="phone" type="tel" inputMode="numeric" autoComplete="tel-national" placeholder={INDIA.example} maxLength={11}
            value={formatIndianMobile(number)} onChange={(e) => { setNumber(nationalDigits(e.target.value)); setError(''); }}
            aria-invalid={!!error} aria-describedby={error ? 'phone-error' : 'phone-help'} disabled={sending} autoFocus />
        </div>
        {error ? <span id="phone-error" className="field-error" role="alert">{error}</span>
          : <span id="phone-help" className="field-hint">{onWhatsApp ? 'We’ll send a 6-digit code on WhatsApp.' : 'We’ll text you a 6-digit code.'} Standard rates may apply.</span>}
      </div>
      <button type="submit" className="cta cta--lg cta--block" disabled={sending} aria-busy={sending}>
        {sending ? <><span className="spinner" aria-hidden="true" /> Sending code…</> : <>Continue <Icon name="right" size={18} /></>}
      </button>
      <ul className="auth-trust">
        <li><Icon name="lock" size={16} /> No password to remember</li>
        <li><Icon name="eyeOff" size={16} /> Your number is never shown to shops or drivers</li>
        <li><Icon name="check" size={16} /> New or returning, it’s the same quick step</li>
      </ul>
      <p className="auth-legal">By continuing you agree to Click’s <Link to="/terms">Terms of use</Link> and <Link to="/privacy">Privacy policy</Link>.</p>
    </form>
  );
}

function CodeStep({ phone, onBack, onAuthenticated, onNewCustomer }: {
  phone: string; onBack: () => void;
  onAuthenticated: (s: Parameters<ReturnType<typeof useAuth>['startSession']>[0]) => void;
  onNewCustomer: (token: string, phoneNumber: string) => void;
}) {
  const [pending, setPending] = useState(authFlow.getPending());
  const [code, setCode] = useState('');
  const [phase, setPhase] = useState<'enter' | 'verifying' | 'success'>('enter');
  const [error, setError] = useState('');
  const [wait, setWait] = useState(RESEND_AFTER);
  const [resending, setResending] = useState(false);

  useEffect(() => {
    if (wait <= 0) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);
  useEffect(() => { if (!pending) onBack(); }, [pending, onBack]);
  if (!pending) return null;

  async function verify(value: string) {
    if (value.length !== 6 || phase !== 'enter') return;
    setError(''); setPhase('verifying');
    try {
      const credential = await pending!.confirm(value);
      const result = await api.auth.exchangeIdentity(credential);
      setPhase('success');
      authFlow.rememberPhone(nationalDigits(phone));
      await new Promise((r) => setTimeout(r, 600));
      if (result.status === 'authenticated') onAuthenticated(result);
      else onNewCustomer(result.signupToken, result.phoneNumber);
    } catch (err) {
      setPhase('enter'); setCode('');
      setError(err instanceof PhoneAuthError ? err.message
        : err instanceof ApiError && ['invalid_code', 'code_expired', 'too_many_attempts'].includes(err.code) ? err.message
          : apiMessage(err, 'We couldn’t sign you in. Please request a new code and try again.'));
    }
  }

  async function resend(channel?: OtpChannel) {
    setResending(true); setError('');
    try {
      const p = await phoneAuth.start(phone, undefined, channel ? { channel } : undefined);
      authFlow.setPending(p); setPending(p); setCode(''); setWait(RESEND_AFTER);
    } catch (err) {
      setError(apiMessage(err, 'Couldn’t resend the code. Please try again.'));
    } finally {
      setResending(false);
    }
  }

  const change = () => { void phoneAuth.reset(); authFlow.setPending(null); onBack(); };
  const busy = phase !== 'enter';

  return (
    <div className="auth-form step-in">
      <div className="auth-intro">
        <h1>Enter your code</h1>
        <p>We sent a 6-digit code {pending.channel === 'whatsapp' ? 'on WhatsApp' : 'by SMS'} to <strong>{maskPhone(phone)}</strong>.{' '}
          <button type="button" className="link-btn" onClick={change} disabled={busy}>Change</button></p>
      </div>
      {phase === 'success' ? (
        <div className="verified" role="status"><span className="verified__check"><Icon name="check" size={32} /></span><strong>Phone verified</strong></div>
      ) : (
        <>
          <OtpInput value={code} onChange={(v) => { setCode(v); setError(''); }} onComplete={verify} disabled={busy} invalid={!!error} />
          {error ? <p className="field-error center" role="alert">{error}</p>
            : <p className="field-hint center">{pending.channel === 'whatsapp' ? 'Open the Click. message on WhatsApp and copy the code.' : 'On most phones the code fills in by itself.'} Click will never call to ask for it.</p>}
          <button type="button" className="cta cta--lg cta--block" disabled={code.length !== 6 || busy} aria-busy={busy} onClick={() => verify(code)}>
            {busy ? <><span className="spinner" aria-hidden="true" /> Verifying…</> : 'Verify'}
          </button>
          <div className="auth-row">
            <button type="button" className="link-btn" onClick={change} disabled={busy}>Wrong number?</button>
            {wait > 0 ? <span className="muted" aria-live="polite">Resend in 0:{String(wait).padStart(2, '0')}</span>
              : <button type="button" className="link-btn" onClick={() => resend()} disabled={resending || busy}>{resending ? 'Sending…' : pending.channel === 'whatsapp' ? 'Resend on WhatsApp' : 'Resend code'}</button>}
          </div>
          {wait <= 0 && pending.channel === 'whatsapp' && pending.channels?.sms && (
            <button type="button" className="link-btn center" onClick={() => resend('sms')} disabled={resending || busy}>Didn’t get it? Send by SMS instead</button>
          )}
        </>
      )}
    </div>
  );
}

function ProfileSteps({ step, phone, setStep, onCreated, onRestart }: {
  step: 'profile' | 'address'; phone: string; setStep: (s: Step) => void; onCreated: (u: User) => void; onRestart: () => void;
}) {
  const { startSession } = useAuth();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [label, setLabel] = useState<AddressLabel>('home');
  const [addr, setAddr] = useState({ line1: '', line2: '', landmark: '', city: '', state: '', postalCode: '' });
  const [coords, setCoords] = useState<{ lat: string; lng: string } | null>(null);
  const [locating, setLocating] = useState<'idle' | 'busy' | 'denied' | 'unavailable'>('idle');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);

  const signup = authFlow.getSignup();
  useEffect(() => { if (!signup) onRestart(); }, [signup, onRestart]);
  if (!signup) return null;

  const setA = (k: keyof typeof addr) => (e: { target: { value: string } }) => { setAddr((a) => ({ ...a, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: '' })); };

  function toAddress(e: FormEvent) {
    e.preventDefault();
    const err: Record<string, string> = {};
    if (name.trim().length < 2) err.name = 'Enter your full name.';
    if (!EMAIL.test(email.trim())) err.email = 'Enter a valid email address.';
    setErrors(err);
    if (!Object.keys(err).length) setStep('address');
  }

  function locate() {
    if (!('geolocation' in navigator)) { setLocating('unavailable'); return; }
    setLocating('busy');
    navigator.geolocation.getCurrentPosition(
      (pos) => { setCoords({ lat: pos.coords.latitude.toFixed(6), lng: pos.coords.longitude.toFixed(6) }); setLocating('idle'); },
      (err) => setLocating(err.code === err.PERMISSION_DENIED ? 'denied' : 'unavailable'),
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    const err: Record<string, string> = {};
    if (!addr.line1.trim()) err.line1 = 'Add your house, flat or floor.';
    if (!addr.city.trim()) err.city = 'Add your city.';
    if (!/^\d{6}$/.test(addr.postalCode.trim())) err.postalCode = 'Enter a 6-digit PIN code.';
    setErrors(err);
    if (Object.keys(err).length) return;
    setSubmitting(true);
    try {
      const session = await api.auth.completeSignup({
        signupToken: signup!.token, fullName: name.trim(), email: email.trim(),
        addresses: [{ label, recipientName: name.trim(), phone: signup!.phoneNumber, line1: addr.line1.trim(), line2: addr.line2.trim(), landmark: addr.landmark.trim(),
          city: addr.city.trim(), state: addr.state.trim(), postalCode: addr.postalCode.trim(), country: 'IN', isDefault: true,
          latitude: coords?.lat ?? null, longitude: coords?.lng ?? null }],
      });
      authFlow.clear();
      startSession(session);
      onCreated(session.user);
    } catch (ex) {
      if (ex instanceof ApiError && (ex.code === 'signup_expired' || ex.code === 'signup_invalid')) { onRestart(); return; }
      if (ex instanceof ApiError && ex.code === 'email_taken') { setStep('profile'); setErrors({ email: ex.message }); }
      else setErrors({ _: apiMessage(ex, 'We couldn’t create your account. Please try again.') });
    } finally {
      setSubmitting(false);
    }
  }

  if (step === 'profile') return (
    <form className="auth-form step-in" onSubmit={toAddress} noValidate>
      <div className="auth-intro">
        <h1>Nice to meet you.</h1>
        <p>Your number <strong>{maskPhone(phone || signup.phoneNumber)}</strong> is verified. Tell us who you are.</p>
      </div>
      <AuthField id="name" label="Full name" error={errors.name}>
        <input id="name" value={name} onChange={(e) => { setName(e.target.value); setErrors((x) => ({ ...x, name: '' })); }} autoComplete="name" maxLength={150} autoFocus aria-invalid={!!errors.name} />
      </AuthField>
      <AuthField id="email" label="Email" error={errors.email} hint="For receipts and account messages. We don’t send spam.">
        <input id="email" type="email" value={email} onChange={(e) => { setEmail(e.target.value); setErrors((x) => ({ ...x, email: '' })); }} autoComplete="email" inputMode="email" maxLength={254} aria-invalid={!!errors.email} />
      </AuthField>
      <button type="submit" className="cta cta--lg cta--block">Continue <Icon name="right" size={18} /></button>
    </form>
  );

  return (
    <form className="auth-form step-in" onSubmit={create} noValidate>
      <div className="auth-intro">
        <h1>Where should we deliver?</h1>
        <p>Add your first place. You can save more in the app later.</p>
      </div>
      <div className="label-chips" role="radiogroup" aria-label="Place label">
        {LABELS.map((l) => <button key={l.id} type="button" role="radio" aria-checked={label === l.id} className={`chip-opt ${label === l.id ? 'chip-opt--on' : ''}`} onClick={() => setLabel(l.id)}>{l.text}</button>)}
      </div>
      <button type="button" className="locate" onClick={locate} disabled={locating === 'busy'}>
        <Icon name="locate" size={18} />
        {coords ? `Location pinned (${Number(coords.lat).toFixed(4)}, ${Number(coords.lng).toFixed(4)})` : locating === 'busy' ? 'Finding your location…' : 'Pin my current location (optional)'}
      </button>
      {locating === 'denied' && <span className="field-hint">Location is off. No problem, just type your address.</span>}
      {locating === 'unavailable' && <span className="field-hint">Couldn’t get your location. Type your address below.</span>}
      <div className="auth-grid">
        <AuthField id="line1" label="House / flat / floor" error={errors.line1} wide><input id="line1" value={addr.line1} onChange={setA('line1')} autoComplete="address-line1" aria-invalid={!!errors.line1} /></AuthField>
        <AuthField id="line2" label="Street and area" wide><input id="line2" value={addr.line2} onChange={setA('line2')} autoComplete="address-line2" /></AuthField>
        <AuthField id="city" label="City" error={errors.city}><input id="city" value={addr.city} onChange={setA('city')} autoComplete="address-level2" aria-invalid={!!errors.city} /></AuthField>
        <AuthField id="postalCode" label="PIN code" error={errors.postalCode}><input id="postalCode" value={addr.postalCode} onChange={setA('postalCode')} inputMode="numeric" maxLength={6} autoComplete="postal-code" aria-invalid={!!errors.postalCode} /></AuthField>
        <AuthField id="state" label="State (optional)"><input id="state" value={addr.state} onChange={setA('state')} autoComplete="address-level1" /></AuthField>
        <AuthField id="landmark" label="Landmark (optional)"><input id="landmark" value={addr.landmark} onChange={setA('landmark')} /></AuthField>
      </div>
      {errors._ && <p className="form-error" role="alert"><Icon name="alert" size={18} />{errors._}</p>}
      <button type="submit" className="cta cta--lg cta--block" disabled={submitting} aria-busy={submitting}>
        {submitting ? <><span className="spinner" aria-hidden="true" /> Creating your account…</> : 'Create my Click. account'}
      </button>
      <button type="button" className="link-btn center" onClick={() => setStep('profile')} disabled={submitting}><Icon name="back" size={14} /> Back to profile</button>
    </form>
  );
}

/** Signed in already and heading for the app: leave the website for the Click. app. */
function GoToApp() {
  useEffect(() => { window.location.replace(CUSTOMER.home); }, []);
  return <AuthShell><div className="auth-card"><p className="auth-intro center" role="status"><span className="spinner" aria-hidden="true" /> Opening Click.…</p></div></AuthShell>;
}

function DoneStep({ user }: { user: User }) {
  return (
    <div className="auth-form step-in done">
      <div className="confetti" aria-hidden="true">{Array.from({ length: 14 }, (_, i) => <i key={i} style={vars({ '--i': i })} />)}</div>
      <div className="id-card" aria-label="Your Click ID card">
        <div className="id-card__top"><ClickMark size={36} /><span>Click ID</span></div>
        <div className="id-card__name">{user.fullName}</div>
        <div className="id-card__code">{user.customerCode ?? 'Ready'}</div>
        <div className="id-card__row"><span><Icon name="check" size={14} /> Phone verified</span><span>{maskPhone(user.phone)}</span></div>
      </div>
      <div className="auth-intro center" role="status">
        <h1>You’re in, {user.fullName.split(' ')[0]}!</h1>
        <p>Your Click. account is ready. It works across every service, on the web today and in the apps when they launch.</p>
      </div>
      <a href={CUSTOMER.home} className="cta cta--lg cta--block">Open Click. <Icon name="right" size={18} /></a>
      <Link to="/account" className="cta cta--outline cta--block">Go to your account</Link>
    </div>
  );
}

function AuthField({ id, label, error, hint, wide, children }: { id: string; label: string; error?: string; hint?: string; wide?: boolean; children: ReactNode }) {
  return (
    <div className={`fld ${error ? 'fld--error' : ''} ${wide ? 'fld--wide' : ''}`}>
      <label className="label" htmlFor={id}>{label}</label>
      {children}
      {error ? <span className="field-error" role="alert">{error}</span> : hint ? <span className="field-hint">{hint}</span> : null}
    </div>
  );
}

/** Split layout: brand story on the left, the form on the right (stacked on phones). */
export function AuthShell({ children }: { children: ReactNode }) {
  const photos = SERVICES.filter((s) => s.photo).slice(0, 4);
  const [i, setI] = useState(0);
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const t = setInterval(() => setI((n) => (n + 1) % photos.length), 4200);
    return () => clearInterval(t);
  }, [photos.length]);
  return (
    <div className="auth">
      <aside className="auth__brand">
        {photos.map((p, n) => (
          <img key={p.id} className={`auth__photo ${n === i ? 'auth__photo--on' : ''}`} src={photoSrc(p.photo!, 1280)} alt="" aria-hidden="true" decoding="async" />
        ))}
        <div className="auth__veil" />
        <div className="auth__brand-inner">
          <Link to="/" aria-label="Click. home"><Logo tone="dark" size={38} /></Link>
          <div>
            <p className="auth__kicker" key={i} style={vars({ '--c': photos[i]!.color })}><span><Icon name={photos[i]!.icon} size={16} /></span>{photos[i]!.name} · {photos[i]!.line}</p>
            <h2>Everything you need.<br /><span className="grad-text">One Click<span className="brand-dot">.</span></span> away.</h2>
            <ul>
              <li><Icon name="check" size={18} /> One account for 14 services</li>
              <li><Icon name="check" size={18} /> One wallet for refunds, cashback and rewards</li>
              <li><Icon name="check" size={18} /> Every order and booking on one timeline</li>
            </ul>
          </div>
          <p className="auth__venture">A venture of IFX Group</p>
        </div>
      </aside>
      <main id="main" className="auth__main">{children}</main>
    </div>
  );
}
