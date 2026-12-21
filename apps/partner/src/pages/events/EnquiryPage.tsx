import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { EventsEnquiry, EventsQuoteInput } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { api } from '../../lib/api';
import { apiMessage } from '../../lib/format';

/**
 * One customer's quote request: what they're planning (date, guests, services, budget, requirements, photos), the
 * conversation, every quote sent so far, and an itemised quote form. Sending a quote or a message notifies the customer;
 * the customer accepts and pays in the Customer App, and the booking then appears under Requests → Bookings.
 */
const rupees = (v: string | number | null | undefined) =>
  v === null || v === undefined || v === '' ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
const day = (d: string | null) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) : 'Date flexible');
const OPEN = ['requested', 'revision'];
const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

type Line = { label: string; amount: string; optional: boolean };

function QuoteForm({ e, onSent }: { e: EventsEnquiry; onSent: (x: EventsEnquiry) => void }) {
  const toast = useToast();
  const last = e.quotes[0];
  const [lines, setLines] = useState<Line[]>(() => last?.items.length
    ? last.items.map((i) => ({ label: i.label, amount: String(i.amount), optional: !!i.optional }))
    : (e.plan.services.length ? e.plan.services : ['Event service']).map((s) => ({ label: s, amount: '', optional: false })));
  const [hours, setHours] = useState(last?.durationHours ? String(last.durationHours) : '');
  const [team, setTeam] = useState(last?.teamSize ? String(last.teamSize) : '');
  const [notes, setNotes] = useState('');
  const [terms, setTerms] = useState(last?.terms ?? '');
  const [valid, setValid] = useState('');
  const total = useMemo(() => lines.filter((l) => !l.optional).reduce((s, l) => s + (Number(l.amount) || 0), 0), [lines]);
  const send = useMutation({
    mutationFn: (b: EventsQuoteInput) => api.events.sendQuote(e.id, b),
    onSuccess: (x) => { toast('Quote sent. The customer has been notified.'); onSent(x); },
    onError: (er) => toast(apiMessage(er), 'error'),
  });
  const set = (i: number, k: keyof Line, v: string | boolean) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  const ok = lines.some((l) => l.label.trim() && Number(l.amount) > 0 && !l.optional);
  return (
    <form className="mod editor" onSubmit={(ev) => {
      ev.preventDefault();
      send.mutate({
        items: lines.filter((l) => l.label.trim() && l.amount !== '').map((l) => ({ label: l.label.trim(), amount: l.amount, optional: l.optional })),
        durationHours: hours || null, teamSize: team ? Number(team) : null, notes: notes.trim(), terms: terms.trim(), validUntil: valid || null,
      });
    }}>
      <h2 className="mod__title"><Icon name="receipt" size={18} />{last ? 'Send a revised quote' : 'Send a quote'}</h2>
      <ul className="qlines">
        {lines.map((l, i) => (
          <li key={i} className="qline">
            <input className="field__input" aria-label={`Item ${i + 1}`} placeholder="e.g. Stage décor" maxLength={120} value={l.label} onChange={(x) => set(i, 'label', x.target.value)} />
            <input className="field__input qline__amt" aria-label={`Price for item ${i + 1} (₹)`} inputMode="decimal" placeholder="₹" value={l.amount}
              onChange={(x) => set(i, 'amount', x.target.value.replace(/[^\d.]/g, ''))} />
            <label className="qline__opt small"><input type="checkbox" checked={l.optional} onChange={(x) => set(i, 'optional', x.target.checked)} /> Optional</label>
            <button type="button" className="icon-btn icon-btn--sm" aria-label={`Remove item ${i + 1}`} disabled={lines.length === 1}
              onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}><Icon name="close" size={16} /></button>
          </li>
        ))}
      </ul>
      <Button type="button" variant="ghost" size="sm" disabled={lines.length >= 30} onClick={() => setLines((ls) => [...ls, { label: '', amount: '', optional: false }])}>
        <Icon name="plus" size={16} /> Add item
      </Button>
      <div className="form-row">
        <label className="field"><span className="field__label">Hours on site</span>
          <input className="field__input" inputMode="decimal" value={hours} onChange={(x) => setHours(x.target.value.replace(/[^\d.]/g, ''))} /></label>
        <label className="field"><span className="field__label">Team size</span>
          <input className="field__input" type="number" min={1} value={team} onChange={(x) => setTeam(x.target.value)} /></label>
        <label className="field"><span className="field__label">Valid until</span>
          <input className="field__input" type="date" value={valid} onChange={(x) => setValid(x.target.value)} /></label>
      </div>
      <label className="field"><span className="field__label">Note to the customer</span>
        <textarea className="field__input" rows={2} maxLength={2000} value={notes} onChange={(x) => setNotes(x.target.value)} placeholder="What's included, what you need from them…" /></label>
      <label className="field"><span className="field__label">Terms (optional)</span>
        <textarea className="field__input" rows={2} maxLength={2000} value={terms} onChange={(x) => setTerms(x.target.value)} /></label>
      <div className="spread">
        <p className="qtotal"><span className="small muted">Total before tax</span> <strong>{rupees(total)}</strong></p>
        <Button type="submit" loading={send.isPending} disabled={!ok}>{last ? 'Send revised quote' : 'Send quote'}</Button>
      </div>
      <p className="small muted">GST is added for the customer as Click shows it. Optional items are shown as add-ons the customer can pick.</p>
    </form>
  );
}

export function EventsEnquiryPage() {
  const { id = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const key = ['partner', 'events', 'enquiry', id];
  const q = useQuery({ queryKey: key, queryFn: () => api.events.enquiry(id), enabled: !!id });
  const [msg, setMsg] = useState('');
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState('');
  const put = (x: EventsEnquiry) => { qc.setQueryData(key, x); void qc.invalidateQueries({ queryKey: ['partner', 'home'] }); void qc.invalidateQueries({ queryKey: ['partner', 'work'] }); };
  const message = useMutation({ mutationFn: (t: string) => api.events.sendMessage(id, t), onSuccess: (x) => { put(x); setMsg(''); }, onError: (er) => toast(apiMessage(er), 'error') });
  const decline = useMutation({ mutationFn: (r: string) => api.events.declineEnquiry(id, r), onSuccess: (x) => { put(x); setDeclining(false); toast('The customer has been told you’re not available.'); }, onError: (er) => toast(apiMessage(er), 'error') });
  const e = q.data;
  const past = !!e?.plan.date && e.plan.date < todayIso();
  const open = !!e && OPEN.includes(e.status) && !past;
  return (
    <AppShell>
      <div className="page page--wide">
        <Link className="text-btn" to="/work?view=requests"><Icon name="back" size={16} /> Quote requests</Link>
        {q.isPending ? <Skeleton height={320} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : e && (
          <>
            <div className="page__head spread">
              <div><h1>{e.plan.eventType} · {e.plan.guests} guests</h1><p className="muted small">{e.plan.number} · {day(e.plan.date)}{e.plan.dateNote ? ` · ${e.plan.dateNote}` : ''}</p></div>
              <span className={`tag tag--${OPEN.includes(e.status) ? 'urgent' : e.bookingId ? 'success' : 'muted'}`}>{e.statusLabel}</span>
            </div>

            <section className="mod">
              <h2 className="mod__title"><Icon name="sparkle" size={18} />What they’re planning</h2>
              <dl className="work__fields">
                <div><dt>Area</dt><dd>{e.plan.area || '—'}</dd></div>
                <div><dt>Services</dt><dd>{e.plan.services.join(', ') || '—'}</dd></div>
                <div><dt>Budget</dt><dd>{e.plan.budget.max ? `${rupees(e.plan.budget.min ?? 0)} – ${rupees(e.plan.budget.max)}` : e.plan.budget.flexible ? 'Flexible' : 'Not set'}</dd></div>
                {e.package && <div><dt>Package asked about</dt><dd>{e.package.name}</dd></div>}
              </dl>
              {e.plan.requirements && <p className="enq__req">{e.plan.requirements}</p>}
              {e.message && <p className="enq__req"><strong>Message: </strong>{e.message}</p>}
              {e.plan.attachments.length > 0 && (
                <ul className="pf-grid">{e.plan.attachments.map((a) => <li key={a.id} className="pf"><a href={a.src} target="_blank" rel="noopener noreferrer"><img src={a.thumb || a.src} alt="Customer’s reference photo" loading="lazy" /></a></li>)}</ul>
              )}
            </section>

            {e.quotes.length > 0 && (
              <section className="mod">
                <h2 className="mod__title"><Icon name="receipt" size={18} />Quotes sent</h2>
                <ul className="mlist">{e.quotes.map((x) => (
                  <li key={x.id} className="mitem"><div className="mitem__main"><div className="mitem__text">
                    <p className="mitem__name">Version {x.version} · {rupees(x.total)} incl. tax <span className="tag">{x.statusLabel}{x.expired ? ' · expired' : ''}</span></p>
                    <p className="small muted">{x.items.map((i) => `${i.label} ${rupees(i.amount)}${i.optional ? ' (optional)' : ''}`).join(' · ')}</p>
                    {x.customerNote && <p className="small"><strong>Customer: </strong>{x.customerNote}</p>}
                  </div></div></li>))}</ul>
              </section>
            )}

            {past && OPEN.includes(e.status) && (
              <div className="notice notice--info" role="status"><Icon name="clock" size={18} /><span>This event date has passed, so it can’t be quoted any more.</span></div>
            )}
            {open && <QuoteForm key={e.quotes.length} e={e} onSent={put} />}

            <section className="mod">
              <h2 className="mod__title"><Icon name="chat" size={18} />Messages</h2>
              {e.messages.length === 0 ? <p className="small muted">No messages yet. Ask anything you need to quote accurately.</p> : (
                <ul className="enq__msgs">{e.messages.map((m) => (
                  <li key={m.id} className={`enq__msg ${m.fromCustomer ? '' : 'enq__msg--me'}`}>
                    <span>{m.body}</span><time className="small muted" dateTime={m.at}>{m.fromCustomer ? 'Customer' : 'You'} · {new Date(m.at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}</time>
                  </li>))}</ul>
              )}
              {e.status !== 'withdrawn' && (
                <form className="search-row" onSubmit={(x) => { x.preventDefault(); if (msg.trim().length >= 2) message.mutate(msg.trim()); }}>
                  <input className="field__input" aria-label="Message to the customer" maxLength={1000} placeholder="Message the customer…" value={msg} onChange={(x) => setMsg(x.target.value)} />
                  <Button type="submit" size="sm" loading={message.isPending} disabled={msg.trim().length < 2}>Send</Button>
                </form>
              )}
            </section>

            {open && (
              <section className="mod">
                {!declining ? <Button variant="ghost" size="sm" onClick={() => setDeclining(true)}>Not available for this event</Button> : (
                  <form onSubmit={(x) => { x.preventDefault(); decline.mutate(reason.trim()); }}>
                    <label className="field"><span className="field__label">Tell the customer why (optional)</span>
                      <input className="field__input" maxLength={300} value={reason} onChange={(x) => setReason(x.target.value)} placeholder="e.g. Fully booked that weekend" /></label>
                    <div className="dialog__actions">
                      <Button type="button" variant="ghost" size="sm" onClick={() => setDeclining(false)}>Cancel</Button>
                      <Button type="submit" variant="danger" size="sm" loading={decline.isPending}>Decline request</Button>
                    </div>
                  </form>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
