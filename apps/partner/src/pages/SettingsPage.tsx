import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import { AppShell } from '../components/AppShell';
import { useSettings, useUpdateSettings } from '../features/account/queries';
import { http } from '../lib/api';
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
              <p className="small muted">To change your sign-in phone, contact Click support from Help & support.</p>
            </section>
            <LegalSection owner={owner} />
          </>
        )}
      </div>
    </AppShell>
  );
}

const WEBSITE = ((import.meta.env.VITE_WEBSITE_URL as string | undefined) ?? 'http://localhost:5178').replace(/\/$/, '');
type LegalState = { termsVersion: string; privacyVersion: string; accepted: boolean; acceptedAt: string | null };

/** Privacy & legal: which terms apply and when they were accepted, the owner's copy of their data (DPDP Act 2023),
 *  and a request to close the account. Bank and document numbers stay masked in the copy. */
function LegalSection({ owner }: { owner: boolean }) {
  const toast = useToast();
  const qc = useQueryClient();
  const legal = useQuery({ queryKey: ['partner', 'legal'], queryFn: () => http.request<LegalState>('/partner/legal') });
  const [busy, setBusy] = useState<'' | 'data' | 'accept' | 'close'>('');
  const [closing, setClosing] = useState(false);
  const [reason, setReason] = useState('');
  const l = legal.data;

  async function download() {
    setBusy('data');
    try {
      const data = await http.request<unknown>('/partner/account/my-data');
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `click-partner-data-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); }
  }
  async function accept() {
    setBusy('accept');
    try { qc.setQueryData(['partner', 'legal'], await http.request<LegalState>('/partner/legal', { method: 'POST', body: { accept: true } })); toast('Thanks — your acceptance is recorded'); }
    catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); }
  }
  async function close() {
    setBusy('close');
    try {
      await http.request('/partner/account/close', { method: 'POST', body: { reason } });
      setClosing(false); setReason('');
      toast('Request sent. Click support will contact you about payouts and records before closing.');
      void qc.invalidateQueries({ queryKey: ['partner', 'support'] });
    } catch (e) { toast(apiMessage(e), 'error'); } finally { setBusy(''); }
  }

  return (
    <section className="mod">
      <h2 className="mod__title"><Icon name="shield" size={18} />Privacy & legal</h2>
      <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
        <li><a href={`${WEBSITE}/terms`} target="_blank" rel="noreferrer">Click Partner Terms</a>{l ? ` · version ${l.termsVersion}` : ''}</li>
        <li><a href={`${WEBSITE}/privacy`} target="_blank" rel="noreferrer">Privacy Notice</a>{l ? ` · version ${l.privacyVersion}` : ''}</li>
      </ul>
      {l && (l.accepted
        ? <p className="small muted">Accepted for this business{l.acceptedAt ? ` on ${new Date(l.acceptedAt).toLocaleDateString()}` : ''}.</p>
        : <div className="notice notice--warning"><Icon name="alert" size={18} /><span>The terms were updated. {owner ? 'Please read and accept them.' : 'Ask the business owner to accept them.'}</span>
            {owner && <Button size="sm" loading={busy === 'accept'} onClick={() => void accept()}>I accept</Button>}</div>)}
      {owner ? (
        <>
          <div className="work__actions">
            <Button size="sm" variant="outline" loading={busy === 'data'} onClick={() => void download()}><Icon name="download" size={16} /> Download my data</Button>
            <Button size="sm" variant="ghost" onClick={() => setClosing((v) => !v)}>Close my Partner account</Button>
          </div>
          <p className="small muted">Your copy has your business details, team, documents (numbers partly hidden), settings and support requests. Orders, payouts and tax records are kept as long as the law requires.</p>
          {closing && (
            <form className="stack" onSubmit={(e) => { e.preventDefault(); void close(); }}>
              <label className="field">
                <span className="field__label">Why do you want to close it?</span>
                <textarea className="field__input" rows={3} maxLength={1500} value={reason} onChange={(e) => setReason(e.target.value)} />
                <span className="small muted">Click support checks pending orders and payouts, then closes the account and removes personal data. Nothing is closed until then.</span>
              </label>
              <div className="work__actions">
                <Button type="submit" size="sm" loading={busy === 'close'} disabled={reason.trim().length < 10}>Send request</Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setClosing(false)}>Cancel</Button>
              </div>
            </form>
          )}
        </>
      ) : <p className="small muted">The business owner can download the business’s data or ask to close the account.</p>}
    </section>
  );
}
