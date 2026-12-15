import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@click/api';
import { Button, TextField, useToast } from '@click/ui';
import { buddyOs } from '../lib/api';
import { Card, Empty, LoadingRows, PageHeader, QueryError, Status, Tabs } from '../components/ui';

type Lesson = {
  id: string; phrase: string; meaning: string; topic: string; misses: number; noResults: number; teachers: number;
  status: 'candidate' | 'approved' | 'rejected'; statusLabel: string; reviewedBy: string; lastSeenAt: string | null;
  surface: 'customer' | 'partner'; autoApproved: boolean; applied: number; failed: number; rephrased: number;
};
type Learning = {
  days: number; canManage: boolean;
  feedback: {
    up: number; down: number; helpfulPct: number | null;
    byReason: { reason: string; label: string; n: number }[];
    byTopic: { topic: string; up: number; down: number }[];
    recentNegative: { at: string; reason: string; note: string; topic: string; reply: string }[];
  };
  outcomes: { replies: number; answered: number; notUnderstood: number; noResult: number; understoodPct: number | null };
  review: Lesson[]; missed: Lesson[]; wanted: Lesson[]; approved: Lesson[]; retired: Lesson[];
  learning: { autoApproved: number; approved: number; retired: number; autoThreshold: number };
  partner: { answers: number; notUnderstood: number; understoodPct: number | null; up: number; down: number; helpfulPct: number | null };
};
type Tab = 'review' | 'missed' | 'wanted' | 'feedback' | 'approved' | 'retired';
const TABS: Tab[] = ['review', 'missed', 'wanted', 'feedback', 'approved', 'retired'];

/**
 * How Buddy is doing, and what it is learning from customers. A phrasing that customers taught Buddy (they rephrased
 * after it missed) helps only those customers until someone here approves it — then Buddy reads it that way for
 * everyone. Customers are never identified on this page.
 */
export function BuddyLearningPage() {
  const [days, setDays] = useState('30');
  const [params, setParams] = useSearchParams();  // alerts and Buddy answers link straight to a tab (?tab=missed)
  const asked = params.get('tab') as Tab | null;
  const tab: Tab = asked && TABS.includes(asked) ? asked : 'review';
  const setTab = (t: Tab) => setParams((p) => { p.set('tab', t); return p; }, { replace: true });
  const q = useQuery({ queryKey: ['os', 'buddy', 'learning', days], queryFn: () => buddyOs.get<Learning>('learning', { days }) });
  const d = q.data;
  return (
    <>
      <PageHeader title="Buddy feedback & learning"
        description="How well Buddy understands customers, what they rate, what they ask for that Click doesn’t have, and the phrasings Buddy learned. Approve a phrasing to teach it to every customer." />
      <Tabs value={days} onChange={setDays} items={[{ value: '7', label: '7 days' }, { value: '30', label: '30 days' }, { value: '90', label: '90 days' }]} />
      {q.isPending ? <Card><LoadingRows /></Card> : q.error ? <Card><QueryError error={q.error} onRetry={() => void q.refetch()} /></Card> : d && (
        <div className="stack stack--lg">
          <Card flush>
            <div className="metrics">
              <Metric label="Buddy replies" value={d.outcomes.replies} />
              <Metric label="Understood" value={d.outcomes.understoodPct === null ? '—' : `${d.outcomes.understoodPct}%`} alert={(d.outcomes.understoodPct ?? 100) < 80} />
              <Metric label="Rated helpful" value={d.feedback.helpfulPct === null ? '—' : `${d.feedback.helpfulPct}%`} sub={`${d.feedback.up} 👍 · ${d.feedback.down} 👎`} />
              <Metric label="Nothing on Click" value={d.outcomes.noResult} sub="understood, no results" />
              <Metric label="Learned phrasings" value={d.learning.approved} sub={`${d.learning.autoApproved} learned on its own`} />
              <Metric label="Waiting for review" value={d.review.length} alert={d.review.length > 0} />
            </div>
          </Card>
          {d.partner.answers > 0 && (
            <Card flush title="Partner app Buddy">
              <div className="metrics">
                <Metric label="Answers to partners" value={d.partner.answers} />
                <Metric label="Understood" value={d.partner.understoodPct === null ? '—' : `${d.partner.understoodPct}%`} alert={(d.partner.understoodPct ?? 100) < 80} />
                <Metric label="Rated helpful" value={d.partner.helpfulPct === null ? '—' : `${d.partner.helpfulPct}%`} sub={`${d.partner.up} 👍 · ${d.partner.down} 👎`} />
              </div>
            </Card>
          )}
          <Tabs value={tab} onChange={setTab} items={[
            { value: 'review', label: 'Learned phrasings', count: d.review.length }, { value: 'missed', label: 'Not understood', count: d.missed.length },
            { value: 'wanted', label: 'Asked for, not on Click', count: d.wanted.length }, { value: 'feedback', label: 'Feedback', count: d.feedback.down },
            { value: 'approved', label: 'In use', count: d.approved.length }, { value: 'retired', label: 'Retired by Buddy', count: d.learning.retired }]} />
          <p className="muted small">Buddy learns a phrasing on its own once {d.learning.autoThreshold} different customers teach it the same meaning, and
            retires any learned phrasing that keeps reading people wrong. You can reverse either here.</p>
          {tab === 'review' && <ReviewList items={d.review} canManage={d.canManage} />}
          {tab === 'missed' && (
            <Card flush title="What customers said that Buddy didn’t understand">
              {d.missed.length === 0 ? <Empty title="Nothing missed" message="Buddy understood every message in this period." /> :
                <LessonTable rows={d.missed} cols={['phrase', 'misses', 'lastSeen']} canManage={d.canManage} />}
            </Card>
          )}
          {tab === 'wanted' && (
            <Card flush title="Understood, but Click had nothing for it">
              {d.wanted.length === 0 ? <Empty title="No gaps found" message="Every search in this period found something on Click." /> :
                <LessonTable rows={d.wanted} cols={['phrase', 'noResults', 'lastSeen']} />}
            </Card>
          )}
          {tab === 'feedback' && <FeedbackView f={d.feedback} />}
          {tab === 'approved' && (
            <Card flush title="Approved for every customer">
              {d.approved.length === 0 ? <Empty title="None yet" /> : <LessonTable rows={d.approved} cols={['phrase', 'meaning', 'track', 'reviewedBy']} canManage={d.canManage} />}
            </Card>
          )}
          {tab === 'retired' && (
            <Card flush title="Stopped by Buddy because they kept reading people wrong">
              {d.retired.length === 0 ? <Empty title="Nothing retired" message="Every learned phrasing is working." /> :
                <LessonTable rows={d.retired} cols={['phrase', 'meaning', 'track', 'reviewedBy']} canManage={d.canManage} />}
            </Card>
          )}
        </div>
      )}
    </>
  );
}

function Metric({ label, value, sub, alert }: { label: string; value: string | number; sub?: string; alert?: boolean }) {
  return (
    <div className={`metric${alert ? ' metric--alert' : ''}`}>
      <div className="metric__label">{label}</div>
      <div className="metric__value">{value}</div>
      {sub && <div className="metric__delta">{sub}</div>}
    </div>
  );
}

function useDecide() {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: ({ id, decision, meaning }: { id: string; decision: 'approve' | 'reject'; meaning?: string }) =>
      buddyOs.post<Lesson>(`lessons/${id}`, { decision, ...(meaning ? { meaning } : {}) }),
    onSuccess: (l) => { toast(l.status === 'approved' ? 'Approved — Buddy now reads it this way for everyone' : 'Rejected'); void qc.invalidateQueries({ queryKey: ['os', 'buddy'] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : 'Couldn’t save that. Try again.'),
  });
}

function ReviewList({ items, canManage }: { items: Lesson[]; canManage: boolean }) {
  if (items.length === 0) {
    return <Card><Empty title="Nothing to review" message="When customers rephrase something Buddy missed, the pair appears here." /></Card>;
  }
  return <div className="stack">{items.map((l) => <ReviewItem key={l.id} l={l} canManage={canManage} />)}</div>;
}

function ReviewItem({ l, canManage }: { l: Lesson; canManage: boolean }) {
  const [meaning, setMeaning] = useState(l.meaning);
  const decide = useDecide();
  return (
    <Card title={<h2>“{l.phrase}”</h2>} actions={<Status value="pending" label={l.surface === 'partner'
      ? `Partner app · rephrased ${l.rephrased} time${l.rephrased === 1 ? '' : 's'}`
      : `${l.teachers} customer${l.teachers === 1 ? '' : 's'} taught this`} />}>
      <p className="muted small">Customers who said this then said what’s below, and Buddy understood. {l.misses > 0 && `Buddy missed it ${l.misses} time${l.misses === 1 ? '' : 's'}.`}
        {' '}Check it means the same thing — it changes how Buddy reads this phrase for everyone.</p>
      {canManage ? (
        <div className="stack">
          <TextField label="Buddy should read it as" value={meaning} maxLength={200} onChange={(e) => setMeaning(e.target.value)} />
          <div className="row row--wrap">
            <Button loading={decide.isPending} disabled={!meaning.trim()} onClick={() => decide.mutate({ id: l.id, decision: 'approve', meaning: meaning.trim() })}>Approve for everyone</Button>
            <Button variant="outline" disabled={decide.isPending} onClick={() => decide.mutate({ id: l.id, decision: 'reject' })}>Reject</Button>
          </div>
        </div>
      ) : <p>Buddy reads it as: <strong>{l.meaning}</strong></p>}
    </Card>
  );
}

const COLS = {
  phrase: { label: 'Said', cell: (l: Lesson) => <>“{l.phrase}”{l.surface === 'partner' && <> <Status value="info" label="Partner app" /></>}</> },
  track: { label: 'Track record', cell: (l: Lesson) => (l.applied ? `${l.applied - l.failed} of ${l.applied} right` : 'Not used yet') },
  meaning: { label: 'Read as', cell: (l: Lesson) => l.meaning || '—' },
  misses: { label: 'Missed', cell: (l: Lesson) => l.misses, num: true },
  noResults: { label: 'Times asked', cell: (l: Lesson) => l.noResults, num: true },
  reviewedBy: { label: 'Decided by', cell: (l: Lesson) => (l.autoApproved ? <><Status value="success" label="Learned by Buddy" /> {l.reviewedBy}</> : l.reviewedBy || '—') },
  lastSeen: { label: 'Last seen', cell: (l: Lesson) => (l.lastSeenAt ? new Date(l.lastSeenAt).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : '—') },
} as const;

function LessonTable({ rows, cols, canManage }: { rows: Lesson[]; cols: (keyof typeof COLS)[]; canManage?: boolean }) {
  const decide = useDecide();
  const [editing, setEditing] = useState<string | null>(null);
  const [meaning, setMeaning] = useState('');
  return (
    <div className="table-wrap">
      <table className="table">
        <thead><tr>{cols.map((c) => <th key={c} className={'num' in COLS[c] ? 'num' : ''}>{COLS[c].label}</th>)}{canManage && <th />}</tr></thead>
        <tbody>{rows.map((l) => (
          <tr key={l.id}>
            {cols.map((c) => <td key={c} className={'num' in COLS[c] ? 'num' : ''}>{COLS[c].cell(l)}</td>)}
            {canManage && (
              <td>
                {l.status === 'rejected' ? (
                  <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate({ id: l.id, decision: 'approve' })}>Bring back</Button>
                ) : l.status === 'approved' ? (
                  <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate({ id: l.id, decision: 'reject' })}>Withdraw</Button>
                ) : editing === l.id ? (
                  <div className="row row--wrap">
                    <TextField label="Means" value={meaning} maxLength={200} onChange={(e) => setMeaning(e.target.value)} />
                    <Button size="sm" disabled={!meaning.trim()} loading={decide.isPending}
                      onClick={() => decide.mutate({ id: l.id, decision: 'approve', meaning: meaning.trim() }, { onSuccess: () => setEditing(null) })}>Teach Buddy</Button>
                  </div>
                ) : <Button size="sm" variant="outline" onClick={() => { setEditing(l.id); setMeaning(''); }}>Teach Buddy</Button>}
              </td>
            )}
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function FeedbackView({ f }: { f: Learning['feedback'] }) {
  return (
    <div className="grid grid--2">
      <Card title="Why replies were rated 👎">
        {f.byReason.length === 0 ? <Empty title="No negative feedback" /> : (
          <ul className="stack">{f.byReason.map((r) => <li key={r.reason} className="row" style={{ justifyContent: 'space-between' }}><span>{r.label}</span><strong>{r.n}</strong></li>)}</ul>
        )}
      </Card>
      <Card title="By topic">
        {f.byTopic.length === 0 ? <Empty title="No ratings yet" /> : (
          <ul className="stack">{f.byTopic.map((r) => <li key={r.topic} className="row" style={{ justifyContent: 'space-between' }}><span>{r.topic}</span><span>{r.up} 👍 · {r.down} 👎</span></li>)}</ul>
        )}
      </Card>
      <Card title="Latest 👎 (customers not identified)">
        {f.recentNegative.length === 0 ? <Empty title="Nothing here" /> : (
          <ul className="stack">{f.recentNegative.map((n, i) => (
            <li key={i}>
              <div className="small muted">{new Date(n.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })} · {n.reason || 'No reason'}{n.topic && ` · ${n.topic}`}</div>
              <div>Buddy said: “{n.reply}”</div>
              {n.note && <div className="small">Customer note: {n.note}</div>}
            </li>
          ))}</ul>
        )}
      </Card>
    </div>
  );
}
