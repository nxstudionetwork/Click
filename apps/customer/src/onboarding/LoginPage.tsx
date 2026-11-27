import { useEffect, useState, type FormEvent } from 'react';
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { onboarding } from '../auth/onboarding';
import { formatIndianMobile, INDIA, nationalDigits, phoneAuth, PhoneAuthError, toE164 } from '@click/phone-auth';
import { Button, Icon } from '../components/ui';
import { AuthLayout } from './AuthLayout';

export function safeNext(next: string | null) {
  // Only same-app relative paths (prevents open redirects).
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/';
}

/** The last number that signed in on this device (like Amazon / Zepto), so a returning customer just taps Continue. */
const LAST = 'click.lastPhone';
export const rememberPhone = (digits: string) => { try { localStorage.setItem(LAST, digits); } catch { /* storage off */ } };
const lastPhone = () => { try { return localStorage.getItem(LAST) ?? ''; } catch { return ''; } };

export function LoginPage() {
  const { status } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const prefill = (useLocation().state as { phone?: string; iso?: string } | null) ?? {};
  const next = safeNext(params.get('next'));
  const [number, setNumber] = useState(nationalDigits(prefill.phone ?? lastPhone()));
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  // WhatsApp is the first choice for the code; the help text says where it will arrive.
  const [onWhatsApp, setOnWhatsApp] = useState(false);
  useEffect(() => { let live = true; void phoneAuth.channels?.().then((c) => { if (live) setOnWhatsApp(c.whatsapp); }); return () => { live = false; }; }, []);

  if (status === 'authenticated') return <Navigate to={next} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const digits = nationalDigits(number);
    if (digits.length < 10) { setError('Enter your 10-digit mobile number.'); return; }
    if (!INDIA.pattern.test(digits)) { setError('Indian mobile numbers start with 6, 7, 8 or 9.'); return; }
    setError(''); setSending(true);
    try {
      const pending = await phoneAuth.start(toE164(INDIA, digits));
      onboarding.setPending(pending);
      navigate(`/login/verify${next !== '/' ? `?next=${encodeURIComponent(next)}` : ''}`, { state: { iso: 'IN', phone: digits } });
    } catch (err) {
      setError(err instanceof PhoneAuthError ? err.message
        : err instanceof ApiError && err.code === 'network_error' ? 'We couldn’t reach Click. Check your connection and try again.'
          : err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setSending(false);
    }
  }

  return (
    <AuthLayout>
      <div className="auth-intro">
        <h1>Welcome to Click<span className="brand-dot">.</span></h1>
        <p>Everything you need. One Click. away.</p>
      </div>
      <form className="stack" onSubmit={submit} noValidate>
        <div className="field">
          <label className="field__label" htmlFor="phone">Mobile number</label>
          <div className={`phone-input ${error ? 'phone-input--error' : ''}`}>
            <span className="phone-input__dial" aria-label="India, plus 91"><span className="flag-in" aria-hidden="true" /> +91</span>
            <input id="phone" type="tel" inputMode="numeric" autoComplete="tel-national" placeholder={INDIA.example} maxLength={11}
              value={formatIndianMobile(number)} onChange={(e) => { setNumber(nationalDigits(e.target.value)); setError(''); }}
              aria-invalid={!!error} aria-describedby={error ? 'phone-error' : 'phone-help'} disabled={sending} autoFocus />
          </div>
          {error ? <span id="phone-error" className="field__error" role="alert">{error}</span>
            : <span id="phone-help" className="small muted">{onWhatsApp ? 'We’ll send a 6-digit code on WhatsApp to verify it’s you.' : 'We’ll text you a 6-digit code to verify it’s you.'}</span>}
        </div>
        <Button type="submit" block loading={sending} className="btn--lg">{sending ? 'Sending code…' : 'Continue'}</Button>
        <ul className="auth-trust" aria-label="Why sign in with your number">
          <li><Icon name="lock" size={16} /> No password to remember</li>
          <li><Icon name="shield" size={16} /> Your number is never shown to shops or drivers</li>
          <li><Icon name="check" size={16} /> New or returning, the same quick step</li>
        </ul>
        <p className="small muted auth-legal">By continuing you agree to Click.’s <Link to="/terms">Terms of use</Link> and <Link to="/privacy">Privacy policy</Link>.</p>
      </form>
      <Link to="/?guest=1" className="auth-skip">Explore Click. first</Link>
    </AuthLayout>
  );
}
