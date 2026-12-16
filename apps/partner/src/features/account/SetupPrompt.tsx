import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Icon } from '@click/ui';
import type { Partner } from '@click/api';

const ASKED = 'click.partner.setupAsked';

/**
 * Partners whose public profile isn't complete are asked once per sign-in to set it up (new partners land here
 * right after verifying their phone and finishing sign-up); the card stays on Home until it's done.
 */
export function SetupPrompt({ partner }: { partner: Partner }) {
  const c = partner.profile?.completion;
  const navigate = useNavigate();
  const ref = useRef<HTMLDialogElement>(null);
  const [asked, setAsked] = useState(() => {
    try { return sessionStorage.getItem(ASKED) === partner.partnerCode; } catch { return true; }
  });
  const incomplete = !!c && c.percent < 100;

  useEffect(() => {
    if (!incomplete || asked) return;
    const d = ref.current;
    if (d && !d.open) d.showModal?.();
  }, [incomplete, asked]);

  if (!incomplete || !c) return null;
  const close = () => {
    try { sessionStorage.setItem(ASKED, partner.partnerCode ?? ''); } catch { /* private mode */ }
    ref.current?.close();
    setAsked(true);
  };

  return (
    <>
      <section className="setup-card" aria-labelledby="setup-t">
        <div>
          <strong id="setup-t">Finish your business profile ({c.percent}%)</strong>
          <div className="progress" aria-hidden="true"><span style={{ width: `${c.percent}%` }} /></div>
          <span className="small muted">{c.missing.map((m) => m.label).join(' · ')}</span>
        </div>
        <Link to="/profile/edit" className="btn btn--primary btn--sm"><Icon name="edit" size={16} /> Set up profile</Link>
      </section>
      {!asked && (
        <dialog ref={ref} className="dialog" aria-labelledby="setup-d" onCancel={(e) => { e.preventDefault(); close(); }}>
          <div className="dialog__body">
            <h2 id="setup-d">Set up your business profile</h2>
            <p>Customers choose partners with a logo, photos and clear details. Your profile is {c.percent}% complete.</p>
            <ul className="help">{c.missing.map((m) => <li key={m.key}>{m.label}</li>)}</ul>
            <p className="small muted">Click inspects your profile before customers see it.</p>
            <div className="dialog__actions">
              <button type="button" className="btn btn--ghost" onClick={close}>Later</button>
              <button type="button" className="btn btn--primary" onClick={() => { close(); navigate('/profile/edit'); }}>Set up now</button>
            </div>
          </div>
        </dialog>
      )}
    </>
  );
}
