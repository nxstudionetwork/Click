import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { initials } from '../auth/AuthProvider';
import type { Person } from '../content/team';
import { vars } from '../lib/style';

const HUES = ['#4f46e5', '#0ea5e9', '#f59e0b', '#10b981', '#ec4899', '#8b5cf6'];

function Portrait({ p, i, big }: { p: Person; i: number; big?: boolean }) {
  return p.photo
    ? <img className="tm-photo" src={p.photo} alt={big ? p.name : ''} loading="lazy" decoding="async" width={big ? 320 : 400} height={big ? 400 : 500} />
    : <span className="tm-photo tm-photo--mono" style={vars({ '--h': HUES[i % HUES.length]! })} aria-hidden="true">{initials(p.name)}</span>;
}

/**
 * Our Team: portrait cards (photo, or a monogram until a photo is added). Selecting a card opens the person's details
 * in a modal dialog (native <dialog>: focus stays inside, Esc and the backdrop close it, focus returns to the card).
 */
export function TeamGrid({ people }: { people: Person[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const dlg = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    const d = dlg.current;
    if (!d) return;
    if (open != null && !d.open) { if (typeof d.showModal === 'function') d.showModal(); else d.setAttribute('open', ''); }
    if (open == null && d.open) { if (typeof d.close === 'function') d.close(); else d.removeAttribute('open'); }
  }, [open]);

  const close = () => { setOpen(null); opener.current?.focus(); };
  const p = open != null ? people[open] : undefined;

  return (
    <>
      <ul className="tm-grid">
        {people.map((person, i) => (
          <li key={person.name} className="reveal" style={vars({ '--d': `${i * 70}ms` })}>
            <button type="button" className="tm-card" aria-haspopup="dialog"
              onClick={(e) => { opener.current = e.currentTarget; setOpen(i); }}>
              <span className="tm-card__media"><Portrait p={person} i={i} /></span>
              <span className="tm-card__body">
                <strong>{person.name}</strong>
                <span className="tm-card__role">{person.role}</span>
                <span className="tm-card__more">View profile <Icon name="right" size={14} /></span>
              </span>
            </button>
          </li>
        ))}
      </ul>

      <dialog ref={dlg} className="tm-dialog" aria-labelledby="tm-name" onCancel={(e) => { e.preventDefault(); close(); }}
        onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
        {p && open != null && (
          <div className="tm-dialog__inner">
            <button type="button" className="tm-dialog__close" onClick={close} aria-label="Close"><Icon name="close" size={20} /></button>
            <div className="tm-dialog__media"><Portrait p={p} i={open} big /></div>
            <div className="tm-dialog__body">
              <p className="eyebrow">Team Click.</p>
              <h2 id="tm-name" className="h3">{p.name}</h2>
              <p className="tm-dialog__role">{p.role}{p.city ? ` · ${p.city}` : ''}</p>
              <p className="tm-dialog__line">{p.line}</p>
              {p.bio && <p>{p.bio}</p>}
              {p.focus && p.focus.length > 0 && (
                <ul className="tm-dialog__focus" aria-label="Works on">{p.focus.map((f) => <li key={f}>{f}</li>)}</ul>
              )}
              <div className="tm-dialog__actions">
                {p.linkedin && <a href={p.linkedin} target="_blank" rel="noopener noreferrer" className="cta cta--sm">LinkedIn <Icon name="right" size={14} /></a>}
                {p.email && <a href={`mailto:${p.email}`} className="cta cta--sm cta--outline">Email</a>}
                <Link to="/contact?topic=general" className="arrow-link" onClick={close}>Contact the team<Icon name="right" size={16} /></Link>
              </div>
              {people.length > 1 && (
                <div className="tm-dialog__nav">
                  <button type="button" onClick={() => setOpen((open - 1 + people.length) % people.length)} aria-label={`Previous: ${people[(open - 1 + people.length) % people.length]!.name}`}><Icon name="back" size={18} /></button>
                  <span>{open + 1} / {people.length}</span>
                  <button type="button" onClick={() => setOpen((open + 1) % people.length)} aria-label={`Next: ${people[(open + 1) % people.length]!.name}`}><Icon name="right" size={18} /></button>
                </div>
              )}
            </div>
          </div>
        )}
      </dialog>
    </>
  );
}
