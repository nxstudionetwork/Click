import { useEffect, useState, type FormEvent } from 'react';
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { onboarding } from '../auth/onboarding';
import { formatIndianMobile, INDIA, nationalDigits, phoneAuth, PhoneAuthError, toE164 } from '@click/phone-auth';
import { Button, Icon } from '../components/ui';
import { AuthLayout } from './AuthLayout';
import { useT, tr } from '../i18n';
import { withParts } from '../i18n/parts';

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
  const t = useT();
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
        <h1>{t('login.welcome')}</h1>
        <p>{t('login.tagline')}</p>
      </div>
      <form className="stack" onSubmit={submit} noValidate>
        <div className="field">
          <label className="field__label" htmlFor="phone">{t('login.mobile')}</label>
          <div className={`phone-input ${error ? 'phone-input--error' : ''}`}>
            <span className="phone-input__dial" aria-label={tr('s.india_plus_91')}><span className="flag-in" aria-hidden="true" /> +91</span>
            <input id="phone" type="tel" inputMode="numeric" autoComplete="tel-national" placeholder={INDIA.example} maxLength={11}
              value={formatIndianMobile(number)} onChange={(e) => { setNumber(nationalDigits(e.target.value)); setError(''); }}
              aria-invalid={!!error} aria-describedby={error ? 'phone-error' : 'phone-help'} disabled={sending} autoFocus />
          </div>
          {error ? <span id="phone-error" className="field__error" role="alert">{error}</span>
            : <span id="phone-help" className="small muted">{onWhatsApp ? t('login.helpWa') : t('login.helpSms')}</span>}
        </div>
        <Button type="submit" block loading={sending} className="btn--lg">{sending ? t('login.sending') : t('common.continue')}</Button>
        <ul className="auth-trust" aria-label={tr('s.why_sign_in_with_your_number')}>
          <li><Icon name="lock" size={16} /> {t('login.trustNoPassword')}</li>
          <li><Icon name="shield" size={16} /> {t('login.trustPrivate')}</li>
          <li><Icon name="check" size={16} /> {t('login.trustSame')}</li>
        </ul>
        <p className="small muted auth-legal">{withParts(t('login.legal'), { terms: <Link to="/terms">{t('login.terms')}</Link>, privacy: <Link to="/privacy">{t('login.privacy')}</Link> })}</p>
      </form>
      <Link to="/?guest=1" className="auth-skip">{t('login.explore')}</Link>
    </AuthLayout>
  );
}
