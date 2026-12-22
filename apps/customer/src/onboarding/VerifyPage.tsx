import { useEffect, useState } from 'react';
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { onboarding } from '../auth/onboarding';
import { maskPhone, phoneAuth, PhoneAuthError, type OtpChannel } from '@click/phone-auth';
import { Button, Icon } from '../components/ui';
import { api } from '../lib/api';
import { AuthLayout } from './AuthLayout';
import { OtpInput } from './OtpInput';
import { useT } from '../i18n';
import { withParts } from '../i18n/parts';
import { rememberPhone, safeNext } from './LoginPage';
import { nationalDigits } from '@click/phone-auth';
import { tr } from '../i18n';

const RESEND_AFTER = 30;
type Phase = 'enter' | 'verifying' | 'linking' | 'success';

export function VerifyPage() {
  const navigate = useNavigate();
  const { startSession } = useAuth();
  const location = useLocation();
  const [params] = useSearchParams();
  const next = safeNext(params.get('next'));
  const [pending, setPending] = useState(onboarding.getPending());
  const [code, setCode] = useState('');
  const [phase, setPhase] = useState<Phase>('enter');
  const [error, setError] = useState('');
  const [wait, setWait] = useState(RESEND_AFTER);
  const [resending, setResending] = useState(false);
  const t = useT();

  useEffect(() => {
    if (wait <= 0) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  if (!pending) return <Navigate to="/login" replace />;
  const phone = pending.phoneNumber;

  async function verify(value: string) {
    if (value.length !== 6 || phase !== 'enter') return;
    setError(''); setPhase('verifying');
    let credential;
    try {
      credential = await pending!.confirm(value);
    } catch (err) {
      setPhase('enter'); setCode('');
      setError(err instanceof PhoneAuthError ? err.message : tr('s.p_that_code_isnt_correct_please_try'));
      return;
    }
    setPhase('linking'); // the backend verifies the code here
    try {
      const result = await api.auth.exchangeIdentity(credential);
      setPhase('success');
      rememberPhone(nationalDigits(phone));
      await new Promise((r) => setTimeout(r, 650)); // let the success state register
      if (result.status === 'authenticated') {
        onboarding.clear();
        startSession(result);
        navigate(next, { replace: true });
      } else {
        onboarding.setPending(null);
        onboarding.saveSignup(result.signupToken, result.phoneNumber);
        navigate('/signup', { replace: true });
      }
    } catch (err) {
      setPhase('enter'); setCode('');
      // The code is checked by the Click backend during this step, so its answer (wrong / expired code) is shown as is.
      setError(err instanceof ApiError && ['invalid_code', 'code_expired', 'too_many_attempts'].includes(err.code) ? err.message
        : err instanceof ApiError && err.code === 'network_error' ? tr('s.p_we_couldnt_reach_click_check_your')
          : tr('s.p_we_couldnt_sign_you_in_please'));
    }
  }

  async function resend(channel?: OtpChannel) {
    setResending(true); setError('');
    try {
      const p = await phoneAuth.start(phone, undefined, channel ? { channel } : undefined);
      onboarding.setPending(p); setPending(p); setCode(''); setWait(RESEND_AFTER);
    } catch (err) {
      setError(err instanceof PhoneAuthError ? err.message : tr('s.p_couldnt_resend_the_code_please_try'));
    } finally {
      setResending(false);
    }
  }

  const busy = phase !== 'enter';
  return (
    <AuthLayout back={{ to: '/login', get label() { return tr('s.k_change_number'); }, onClick: () => { void phoneAuth.reset(); onboarding.setPending(null); } }}>
      <div className="auth-intro">
        <h1>{t('verify.title')}</h1>
        <p>{withParts(t(pending.channel === 'whatsapp' ? 'verify.sentWa' : 'verify.sentSms'), { phone: <strong>{maskPhone(phone)}</strong> })}{' '}
          <button type="button" className="link-btn" onClick={() => { void phoneAuth.reset(); onboarding.setPending(null); navigate('/login', { state: location.state }); }} disabled={busy}>{t('common.edit')}</button></p>
      </div>
      {phase === 'success' ? (
        <div className="verify-success" role="status"><span className="verify-success__check"><Icon name="check" size={34} /></span><strong>{t('verify.verified')}</strong></div>
      ) : (
        <div className="stack">
          <OtpInput value={code} onChange={(v) => { setCode(v); setError(''); }} onComplete={verify} disabled={busy} invalid={!!error} />
          {error ? <p className="field__error" role="alert" style={{ textAlign: 'center' }}>{error}</p>
            : <p className="small muted" style={{ textAlign: 'center' }}>{pending.channel === 'whatsapp' ? t('verify.hintWa') : t('verify.hintSms')} {t('verify.neverCall')}</p>}
          <Button block className="btn--lg" loading={busy} disabled={code.length !== 6} onClick={() => verify(code)}>
            {phase === 'verifying' ? t('verify.verifying') : phase === 'linking' ? t('verify.signingIn') : t('verify.verify')}
          </Button>
          <div className="spread small">
            <button type="button" className="link-btn" onClick={() => { void phoneAuth.reset(); onboarding.setPending(null); navigate('/login', { state: location.state }); }} disabled={busy}>{t('verify.wrongNumber')}</button>
            {wait > 0 ? <span className="muted" aria-live="polite">{t('verify.resendIn', { time: `0:${String(wait).padStart(2, '0')}` })}</span>
              : <button type="button" className="link-btn" onClick={() => resend()} disabled={resending || busy}>{resending ? t('verify.sending') : pending.channel === 'whatsapp' ? t('verify.resendWa') : t('verify.resend')}</button>}
          </div>
          {wait <= 0 && pending.channel === 'whatsapp' && pending.channels?.sms && (
            <button type="button" className="link-btn" style={{ alignSelf: 'center' }} onClick={() => resend('sms')} disabled={resending || busy}>{t('verify.smsInstead')}</button>
          )}
        </div>
      )}
    </AuthLayout>
  );
}
