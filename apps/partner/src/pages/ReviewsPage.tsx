import { useState } from 'react';
import { Button, Icon, Skeleton } from '@click/ui';
import { AppShell } from '../components/AppShell';
import { useReviews } from '../features/account/queries';
import { Empty } from '../features/home/sections';
import { apiMessage } from '../lib/format';

const RANGES = [{ v: 0, label: 'All time' }, { v: 7, label: '7 days' }, { v: 30, label: '30 days' }, { v: 90, label: '3 months' }, { v: 365, label: '12 months' }];
const date = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

function Stars({ n }: { n: number }) {
  return <span className="stars" role="img" aria-label={`${n} out of 5`}>{'★'.repeat(n)}<span aria-hidden="true" className="stars__off">{'★'.repeat(5 - n)}</span></span>;
}

/** Every customer rating of this business, from every Click service it sells. Read-only: Click moderates reviews. */
export function ReviewsPage() {
  const [days, setDays] = useState(0);
  const [stars, setStars] = useState(0);
  const [withComment, setWithComment] = useState(false);
  const [page, setPage] = useState(1);
  const q = useReviews({ days: days || undefined, stars: stars || undefined, withComment, page });
  const d = q.data;
  const max = Math.max(1, ...(d?.distribution ?? []).map((x) => x.count));
  const reset = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };

  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head">
          <h1>Reviews</h1>
          <p className="muted small">Ratings from customers who completed an order, booking or job with you. Reviews can’t be edited or removed by partners; report a problem to Click support.</p>
        </div>
        {q.isPending ? <Skeleton height={240} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert">
            <h2>Couldn’t load your reviews</h2><p className="muted">{apiMessage(q.error)}</p>
            <Button onClick={() => void q.refetch()}>Try again</Button>
          </div>
        ) : d && (d.count === 0 ? (
          <Empty icon="star" title="No reviews yet" message="Customers can rate you after their order, booking or job is complete. Their ratings appear here." />
        ) : (
          <>
            <section className="mod rev-sum" aria-label="Rating summary">
              <div>
                <p className="rev-sum__avg">{d.average}<span className="small muted"> / 5</span></p>
                <p className="small muted">{d.count} review{d.count === 1 ? '' : 's'}</p>
                {d.last30Days.count > 0 && <p className="small">Last 30 days: <strong>{d.last30Days.average}</strong> from {d.last30Days.count}</p>}
              </div>
              <ul className="rev-bars">
                {d.distribution.map((x) => (
                  <li key={x.stars}><span className="small">{x.stars}★</span><span className="occ"><span style={{ width: `${(x.count * 100) / max}%` }} /></span><span className="small muted">{x.count}</span></li>
                ))}
              </ul>
            </section>

            <section className="mod" aria-labelledby="trend-h">
              <h2 id="trend-h" className="mod__title"><Icon name="chart" size={18} />Rating by month</h2>
              <ul className="bars">
                {d.trend.map((t) => (
                  <li key={t.month} className="bars__row">
                    <span className="bars__day">{t.month}</span>
                    <span className="bars__track"><span className="bars__fill" style={{ width: t.average ? `${(Number(t.average) * 100) / 5}%` : 0 }} /></span>
                    <span className="bars__value">{t.average ? `${t.average} · ${t.count}` : <span className="muted">No reviews</span>}</span>
                  </li>
                ))}
              </ul>
              {d.bySource.length > 1 && (
                <p className="small muted">{d.bySource.map((s) => `${s.source}: ${s.average} (${s.count})`).join(' · ')}</p>
              )}
            </section>

            <section className="mod" aria-labelledby="list-h">
              <h2 id="list-h" className="mod__title"><Icon name="star" size={18} />{d.matching} review{d.matching === 1 ? '' : 's'}</h2>
              <div className="filters">
                <label className="field field--inline"><span className="field__label">Period</span>
                  <select className="field__input" value={days} onChange={(e) => reset(setDays)(Number(e.target.value))}>
                    {RANGES.map((r) => <option key={r.v} value={r.v}>{r.label}</option>)}
                  </select>
                </label>
                <label className="field field--inline"><span className="field__label">Rating</span>
                  <select className="field__input" value={stars} onChange={(e) => reset(setStars)(Number(e.target.value))}>
                    <option value={0}>All ratings</option>
                    {[5, 4, 3, 2, 1].map((s) => <option key={s} value={s}>{s} star{s === 1 ? '' : 's'}</option>)}
                  </select>
                </label>
                <label className="check"><input type="checkbox" checked={withComment} onChange={(e) => reset(setWithComment)(e.target.checked)} /> With comments only</label>
              </div>
              {d.reviews.length === 0 ? (
                <Empty icon="search" title="No reviews match" message="Try a longer period or another rating." />
              ) : d.reviews.map((r) => (
                <article key={r.id} className="quote">
                  <p><Stars n={r.rating} /> <span className="small muted">{r.name} · {r.about} · {date(r.at)}</span></p>
                  {r.comment ? <p>{r.comment}</p> : <p className="small muted">No comment.</p>}
                </article>
              ))}
              {(page > 1 || d.hasMore) && (
                <div className="form-actions">
                  <Button variant="outline" size="sm" disabled={page === 1 || q.isFetching} onClick={() => setPage((p) => p - 1)}>Newer</Button>
                  <Button variant="outline" size="sm" disabled={!d.hasMore || q.isFetching} onClick={() => setPage((p) => p + 1)}>Older</Button>
                </div>
              )}
            </section>
          </>
        ))}
      </div>
    </AppShell>
  );
}
