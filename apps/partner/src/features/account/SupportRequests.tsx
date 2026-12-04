import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton, TextArea, TextField, useToast } from '@click/ui';
import { Empty } from '../home/sections';
import { apiMessage } from '../../lib/format';
import { useSupportMutations, useSupportRequests } from './queries';

export const requestDate = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

/** Raise a request with Click. Partner support and see every request this business has made. */
export function SupportRequests() {
  const q = useSupportRequests();
  const { raise } = useSupportMutations();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [category, setCategory] = useState('');
  const [subject, setSubject] = useState('');
  const [message, setMessage] = useState('');
  const [touched, setTouched] = useState(false);
  const errors = {
    category: !category ? 'Choose what it’s about.' : undefined,
    subject: subject.trim().length < 4 ? 'Add a short title (at least 4 characters).' : undefined,
    message: message.trim().length < 10 ? 'Tell us what happened (at least 10 characters).' : undefined,
  };
  const invalid = Object.values(errors).some(Boolean);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (invalid || raise.isPending) return;
    raise.mutate({ category, subject: subject.trim(), message: message.trim() }, {
      onSuccess: (r) => {
        toast(`Request ${r.reference} sent. Click partner support replies here and in your notifications.`);
        setOpen(false); setCategory(''); setSubject(''); setMessage(''); setTouched(false);
      },
    });
  };

  return (
    <section className="mod" aria-labelledby="req-h">
      <div className="spread">
        <h2 id="req-h" className="mod__title"><Icon name="receipt" size={18} />Your support requests</h2>
        {!open && <Button size="sm" onClick={() => setOpen(true)}><Icon name="plus" size={16} /> New request</Button>}
      </div>
      {open && q.data && (
        <form onSubmit={submit} noValidate className="req-form">
          <label className={`field ${touched && errors.category ? 'field--error' : ''}`}>
            <span className="field__label">What is it about?</span>
            <select className="field__input" value={category} onChange={(e) => setCategory(e.target.value)} aria-invalid={touched && !!errors.category}>
              <option value="">Choose…</option>
              {q.data.categories.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
            {touched && errors.category && <span className="field__error">{errors.category}</span>}
          </label>
          <TextField label="Title" value={subject} maxLength={150} onChange={(e) => setSubject(e.target.value)} error={touched ? errors.subject : undefined}
            placeholder="e.g. Payout for 12 Nov not received" />
          <TextArea label="What happened?" value={message} maxLength={4000} rows={5} onChange={(e) => setMessage(e.target.value)}
            error={touched ? errors.message : undefined} placeholder="Include the order, booking or trip number if there is one." />
          {raise.isError && <p className="field__error" role="alert">{apiMessage(raise.error)}</p>}
          <div className="form-actions">
            <Button variant="outline" onClick={() => { setOpen(false); setTouched(false); raise.reset(); }}>Cancel</Button>
            <Button type="submit" loading={raise.isPending}>Send to Click</Button>
          </div>
        </form>
      )}
      {q.isPending ? <Skeleton height={80} radius={12} /> : q.isError ? (
        <p className="small muted" role="alert">{apiMessage(q.error)} <button type="button" className="text-btn" onClick={() => void q.refetch()}>Try again</button></p>
      ) : q.data!.requests.length === 0 ? (
        !open && <Empty icon="help" title="No requests yet" message="If something isn’t right with an order, a payout or your listing, send a request and Click partner support will reply here." />
      ) : (
        <ul className="more">
          {q.data!.requests.map((r) => (
            <li key={r.id}>
              <Link to={`/help/requests/${r.id}`} className="more__item">
                <span className="quick__icon" aria-hidden="true"><Icon name={r.isOpen ? 'clock' : 'check'} size={20} /></span>
                <span><strong>{r.subject}</strong><span className="small muted">{r.reference} · {r.categoryLabel} · {requestDate(r.updatedAt)}</span></span>
                <span className={`tag tag--${r.status === 'awaiting_customer' ? 'urgent' : r.isOpen ? 'info' : 'muted'}`}>{r.statusLabel}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
