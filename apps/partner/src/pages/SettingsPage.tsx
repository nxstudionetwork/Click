import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import { AppShell } from '../components/AppShell';
import { useSettings, useUpdateSettings } from '../features/account/queries';
import { apiMessage } from '../lib/format';
import { setLanguage } from '../lib/i18n';
import { canOpen } from '../lib/access';
import { usePartnerSession } from '../session/PartnerSession';

function Toggle({ label, hint, on, disabled, onChange }: { label: string; hint?: string; on: boolean; disabled?: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="setting">
      <span><strong>{label}</strong>{hint && <span className="small muted">{hint}</span>}</span>
      <span className="switch">
        <input type="checkbox" role="switch" checked={on} disabled={disabled} aria-label={label} onChange={(e) => onChange(e.target.checked)} />
        <span className="switch__track" aria-hidden="true" />
      </span>
    </label>
  );
}

/** The partner's own preferences and account. Business rules (commission, approvals) are Click's and aren't here. */
export function SettingsPage() {
  const q = useSettings();
  const save = useUpdateSettings();
  const toast = useToast();
  const { logout, partner } = usePartnerSession();
  const owner = canOpen(partner.state, '/payments');
  const update = (body: Parameters<typeof save.mutate>[0]) => save.mutate(body, { onError: (e) => toast(apiMessage(e), 'error') });
  const d = q.data;
  // The saved language follows the person to this device (the menu and navigation read it).
  useEffect(() => { if (owner && d?.language) setLanguage(d.language); }, [owner, d?.language]);
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Settings</h1></div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d && (
          <>
            <section className="mod">
              <h2 className="mod__title"><Icon name="bell" size={18} />Notifications</h2>
              {!owner && <p className="small muted">Only the business owner can change these. Your language choice below applies to this device.</p>}
              {d.notify.map((n) => (
                <Toggle key={n.key} label={n.label} on={n.on} disabled={n.locked || !owner}
                  hint={n.locked ? 'Always on: Click must be able to reach you about your account and money.' : undefined}
                  onChange={(v) => update({ notify: { [n.key]: v } })} />
              ))}
              <Toggle label="Sound for new work" hint="While the Partner app is open." on={d.sound} disabled={!owner} onChange={(v) => update({ sound: v })} />
              <Toggle label="Weekly summary email" hint="Sales, ratings and payouts, to your business email." on={d.emailSummary} disabled={!owner} onChange={(v) => update({ emailSummary: v })} />
            </section>
            <section className="mod">
              <h2 className="mod__title"><Icon name="compass" size={18} />Language</h2>
              <label className="field">
                <span className="field__label">App language</span>
                <select className="field__input" value={d.language} onChange={(e) => { setLanguage(e.target.value); if (owner) update({ language: e.target.value }); }}>
                  {d.languages.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
                </select>
                <span className="small muted">Saved to your account. Menus and navigation are translated into Hindi and Telugu; other screens and languages are rolling out and show English until then. Your business’s own names and menu items are never translated.</span>
              </label>
            </section>
            <section className="mod">
              <h2 className="mod__title"><Icon name="shield" size={18} />Account & security</h2>
              <dl className="ledger">
                <div><dt>Partner ID</dt><dd className="mono">{d.account.partnerCode}</dd></div>
                <div><dt>Status</dt><dd>{d.account.status}</dd></div>
                <div><dt>Sign-in phone</dt><dd>{d.account.phone || '—'}</dd></div>
                <div><dt>Sign-in method</dt><dd>One-time code (OTP) to your phone</dd></div>
              </dl>
              <div className="work__actions">
                {canOpen(partner.state, '/profile') && <Link className="btn btn--outline btn--sm" to="/profile">Business profile</Link>}
                {canOpen(partner.state, '/payments') && <Link className="btn btn--outline btn--sm" to="/payments">Payout account</Link>}
                <button type="button" className="btn btn--outline btn--sm" onClick={() => void logout()}><Icon name="logout" size={16} /> Sign out</button>
              </div>
              <p className="small muted">To change your sign-in phone or close your Partner account, contact Click support from Help & support.</p>
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}
