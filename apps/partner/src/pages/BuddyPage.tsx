import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import { ApiError, type PartnerBuddyAnswer } from '@click/api';
import { Icon } from '@click/ui';
import { AppShell } from '../components/AppShell';
import { api } from '../lib/api';

type Turn = { id: number; q: string; a?: PartnerBuddyAnswer; error?: string };

const REASONS = [{ key: 'misunderstood', label: 'Didn’t understand me' }, { key: 'wrong_info', label: 'Wrong information' },
  { key: 'not_helpful', label: 'Not helpful' }] as const;

/** 👍/👎 on an answer. A 👎 “didn’t understand me” teaches Buddy: say it another way next and the rephrasing is
 *  suggested to Click’s reviewers. Nothing changes for other partners until a reviewer approves it. */
function Rate({ id }: { id: string }) {
  const [state, setState] = useState<{ helpful: boolean; reason: string } | null>(null);
  const [why, setWhy] = useState(false);
  const [error, setError] = useState(false);
  const send = async (helpful: boolean, reason: '' | (typeof REASONS)[number]['key'] = '') => {
    setError(false);
    try {
      const r = await api.account.rateAssistant(id, { helpful, reason });
      setState({ helpful: r.helpful ?? helpful, reason: r.reason });
      setWhy(false);
    } catch { setError(true); }
  };
  return (
    <div className="work__actions" role="group" aria-label="Rate this answer">
      <button type="button" className={`btn btn--sm ${state?.helpful === true ? 'btn--primary' : 'btn--outline'}`} aria-pressed={state?.helpful === true}
        aria-label="Helpful" onClick={() => void send(true)}>👍</button>
      <button type="button" className={`btn btn--sm ${state?.helpful === false ? 'btn--primary' : 'btn--outline'}`} aria-pressed={state?.helpful === false}
        aria-label="Not helpful" onClick={() => setWhy((w) => !w)}>👎</button>
      {why && REASONS.map((r) => <button key={r.key} type="button" className="btn btn--outline btn--sm" onClick={() => void send(false, r.key)}>{r.label}</button>)}
      {state && !why && <span className="small muted">{state.helpful ? 'Thanks!' : state.reason === 'misunderstood' ? 'Got it — ask it another way and I’ll learn.' : 'Thanks — noted.'}</span>}
      {error && <span className="small mod__note--error" role="alert">Couldn’t save that. Try again.</span>}
    </div>
  );
}

const QUICK = ['How’s today going?', 'Is anything delayed?', 'Show me today’s bookings', 'Which products are running low?', 'Where should I go next?'];

/**
 * Buddy for partners: answers come from this business's own workspace on the server, within the signed-in member's
 * role. Buddy here only reads and points to the right screen — actions happen on the Work page with its own checks.
 */
export function BuddyPage() {
  const nav = useNavigate();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState('');
  const end = useRef<HTMLDivElement>(null);
  const ask = useMutation({ mutationFn: (q: string) => api.account.assistant(q) });

  useEffect(() => { end.current?.scrollIntoView?.({ block: 'end' }); }, [turns.length, ask.isPending]);

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || ask.isPending) return;
    const id = Date.now();
    setTurns((t) => [...t, { id, q }]);
    setDraft('');
    try {
      const a = await ask.mutateAsync(q);
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, a } : x)));
    } catch (e) {
      const offline = typeof navigator !== 'undefined' && navigator.onLine === false;
      const msg = offline ? 'You’re offline. Ask again when you’re back online.'
        : e instanceof ApiError && e.status === 403 ? 'Your role in this business doesn’t include this. Ask the owner.'
          : e instanceof ApiError ? e.message : 'Buddy couldn’t answer right now. Try again.';
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, error: msg } : x)));
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void send(draft); };

  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1><Icon name="sparkle" size={22} /> Ask Buddy</h1>
          <p className="muted small">About your own business only — today’s work, delays, stock, bookings and, for managers, earnings.</p></div>
        {turns.length === 0 && (
          <section className="mod">
            <h2 className="mod__title">Try</h2>
            <div className="chips">{QUICK.map((q) => <button key={q} type="button" className="btn btn--outline btn--sm" onClick={() => void send(q)}>{q}</button>)}</div>
          </section>
        )}
        <div className="pbuddy" aria-live="polite">
          {turns.map((t) => (
            <div key={t.id} className="pbuddy__turn">
              <p className="pbuddy__q">{t.q}</p>
              {t.a ? (
                <section className={`mod${t.a.denied ? ' mod--action' : ''}`}>
                  <p>{t.a.answer}</p>
                  {t.a.items.length > 0 && (
                    <ul className="pbuddy__items">{t.a.items.map((it, i) => (
                      <li key={i}><Link to={it.path}><strong>{it.title}</strong>{it.subtitle && <span className="small muted"> · {it.subtitle}</span>}</Link></li>
                    ))}</ul>
                  )}
                  {t.a.actions.length > 0 && (
                    <div className="work__actions">{t.a.actions.map((x, i) => 'path' in x
                      ? <button key={i} type="button" className="btn btn--outline btn--sm" onClick={() => nav(x.path)}>{x.label}</button>
                      : <button key={i} type="button" className="btn btn--outline btn--sm" onClick={() => void send(x.prompt)}>{x.label}</button>)}</div>
                  )}
                  {t.a.id && !t.a.denied && <Rate id={t.a.id} />}
                </section>
              ) : t.error ? (
                <p className="mod__note mod__note--error" role="alert">{t.error} <button type="button" className="btn btn--outline btn--sm" onClick={() => void send(t.q)}>Retry</button></p>
              ) : <p className="muted small">Checking your workspace…</p>}
            </div>
          ))}
          <div ref={end} />
        </div>
        <form className="pbuddy__form" onSubmit={submit}>
          <label className="visually-hidden" htmlFor="pbuddy-q">Ask Buddy</label>
          <input id="pbuddy-q" className="field__input" value={draft} maxLength={500} placeholder="e.g. Today’s orders are getting delayed" onChange={(e) => setDraft(e.target.value)} />
          <button type="submit" className="btn btn--primary" disabled={!draft.trim() || ask.isPending}>Ask</button>
        </form>
      </div>
    </AppShell>
  );
}
