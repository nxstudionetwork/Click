import { useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Button, Icon, Skeleton, TextArea } from '@click/ui';
import { AppShell } from '../components/AppShell';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { requestDate } from '../features/account/SupportRequests';
import { useSupportMutations, useSupportRequest } from '../features/account/queries';
import { apiMessage } from '../lib/format';

/** One support request: the conversation with Click. Partner support, a reply box and closing it. */
export function SupportRequestPage() {
  const { id = '' } = useParams();
  const q = useSupportRequest(id);
  const { reply, close } = useSupportMutations();
  const [body, setBody] = useState('');
  const [confirmClose, setConfirmClose] = useState(false);
  const r = q.data;

  const send = (e: FormEvent) => {
    e.preventDefault();
    if (body.trim().length < 2 || reply.isPending) return;
    reply.mutate({ id, body: body.trim() }, { onSuccess: () => { setBody(''); void q.refetch(); } });
  };

  return (
    <AppShell>
      <div className="page">
        <Link to="/help" className="text-btn page__back"><Icon name="back" size={14} /> Help & support</Link>
        {q.isPending ? <Skeleton height={260} radius={20} /> : q.isError || !r ? (
          <div className="dash__error" role="alert"><h2>Couldn’t open this request</h2><p className="muted">{apiMessage(q.error)}</p>
            <Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : (
          <>
            <div className="page__head">
              <h1>{r.subject}</h1>
              <p className="small muted"><span className="mono">{r.reference}</span> · {r.categoryLabel} · <span className={`tag tag--${r.isOpen ? 'info' : 'muted'}`}>{r.statusLabel}</span></p>
            </div>
            <ol className="thread" aria-label="Conversation">
              {r.messages?.map((m) => (
                <li key={m.id} className={`thread__msg thread__msg--${m.from}`}>
                  <span className="small muted">{m.from === 'you' ? 'Your business' : 'Click. Partner support'} · {requestDate(m.at)}</span>
                  <p>{m.body}</p>
                </li>
              ))}
            </ol>
            {r.status !== 'closed' ? (
              <form className="mod" onSubmit={send}>
                <TextArea label="Reply" rows={3} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} />
                {reply.isError && <p className="field__error" role="alert">{apiMessage(reply.error)}</p>}
                <div className="form-actions">
                  <Button variant="ghost" onClick={() => setConfirmClose(true)}>Close request</Button>
                  <Button type="submit" loading={reply.isPending} disabled={body.trim().length < 2}><Icon name="send" size={16} /> Send</Button>
                </div>
              </form>
            ) : <p className="small muted">This request is closed. Open a new one from Help & support if you still need help.</p>}
          </>
        )}
      </div>
      <ConfirmDialog open={confirmClose} title="Close this request?" message="Close it if your problem is solved. You can open a new request at any time."
        confirmLabel="Close request" pending={close.isPending} error={close.isError ? apiMessage(close.error) : null}
        onConfirm={() => close.mutate(id, { onSuccess: () => { setConfirmClose(false); void q.refetch(); } })} onClose={() => setConfirmClose(false)} />
    </AppShell>
  );
}
