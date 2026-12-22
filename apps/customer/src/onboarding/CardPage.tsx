import { tr } from '../i18n';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthProvider';
import { Button, Icon, useToast } from '../components/ui';
import { AuthLayout } from './AuthLayout';
import { CustomerCard, renderCardPng, shareText } from './CustomerCard';

/** Shown right after signup (/welcome/card) and from Account (/account/card). */
export function CardPage({ onboardingStep = true }: { onboardingStep?: boolean }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [busy, setBusy] = useState<'save' | 'share' | null>(null);
  if (!user?.customerCode) return null;
  const fileName = `click-id-${user.customerCode}.png`;

  async function save() {
    setBusy('save');
    try {
      const blob = await renderCardPng(user!);
      const url = URL.createObjectURL(blob);
      const a = Object.assign(document.createElement('a'), { href: url, download: fileName });
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      toast(tr('s.p_card_saved_to_your_device'));
    } catch { toast(tr('s.p_couldnt_save_the_card_please_try'), 'error'); } finally { setBusy(null); }
  }

  async function share() {
    setBusy('share');
    try {
      const text = shareText(user!);
      const blob = await renderCardPng(user!);
      const file = new File([blob], fileName, { type: 'image/png' });
      if (navigator.canShare?.({ files: [file] })) await navigator.share({ files: [file], get title() { return tr('s.k_my_click_id'); }, text });
      else if (navigator.share) await navigator.share({ get title() { return tr('s.k_my_click_id'); }, text });
      else { await navigator.clipboard.writeText(text); toast(tr('s.p_click_id_copied_to_clipboard')); }
    } catch (e) {
      if ((e as Error).name !== 'AbortError') toast(tr('s.p_sharing_isnt_available_here_use_save'), 'error');
    } finally { setBusy(null); }
  }

  const body = (
    <div className="stack card-reveal">
      <div className="auth-intro">
        <h1>{onboardingStep ? tr('s.p_youre_in') : tr('s.p_your_click_card')}</h1>
        <p>{onboardingStep ? tr('s.p_this_is_your_click_identity_your') : tr('s.p_your_permanent_click_identity')}</p>
      </div>
      <CustomerCard user={user} />
      <div className="row card-actions">
        <Button variant="outline" onClick={save} loading={busy === 'save'}><Icon name="plus" size={18} /> {tr('common.save')}</Button>
        <Button variant="outline" onClick={share} loading={busy === 'share'}><Icon name="send" size={18} /> {tr('s.share')}</Button>
      </div>
      <p className="small muted">{tr('s.saving_or_sharing_includes_only_your')}</p>
      {onboardingStep ? <Button block className="btn--lg" onClick={() => navigate('/', { replace: true })}>{tr('s.start_exploring_click')}</Button>
        : <Link to="/account" className="btn btn--ghost">{tr('s.back_to_account')}</Link>}
    </div>
  );
  return onboardingStep ? <AuthLayout visual={false}>{body}</AuthLayout> : <div style={{ maxWidth: 560, margin: '0 auto' }}>{body}</div>;
}
