import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton } from '@click/ui';
import { AppShell } from '../components/AppShell';
import { useWallet } from '../features/account/queries';
import { apiMessage } from '../lib/format';
import { formatMoney } from '../lib/money';

const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

/** Money Click holds for you: sales paid through Click not settled yet, adjustments, and payouts. From Click Finance. */
export function WalletPage() {
  const [page, setPage] = useState(1);
  const q = useWallet(page);
  const d = q.data;
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Wallet</h1>
          <p className="muted small">What Click holds for you from payments customers made through Click, until your next settlement.</p></div>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d && (
          <>
            <dl className="money-hero">
              <div><dt>Balance (next settlement)</dt><dd>{formatMoney(d.balance)}</dd></div>
              <div><dt>Unsettled sales</dt><dd>{formatMoney(d.pendingSales)}</dd></div>
              <div><dt>Adjustments</dt><dd>{formatMoney(d.adjustments)}</dd></div>
              <div><dt>Paid to you so far</dt><dd>{formatMoney(d.paidTotal)}</dd></div>
            </dl>
            <section className="mod">
              <dl className="ledger">
                <div><dt>Settlement schedule</dt><dd>{d.settlementFrequency ?? 'Not set by Click yet'}</dd></div>
                <div><dt>Last payout</dt><dd>{d.lastPayout ? `${formatMoney(d.lastPayout.amount)} · ${when(d.lastPayout.at)}` : 'None yet'}</dd></div>
                <div><dt>Paid into</dt><dd>{d.payoutAccount ? d.payoutAccount.masked : <Link to="/payments">Add a payout account</Link>}</dd></div>
              </dl>
              <p className="small muted">Cash customers paid you directly isn’t in this wallet. Click’s commission on it is settled from your Click balance.</p>
            </section>
            <section className="mod">
              <h2 className="mod__title"><Icon name="history" size={18} />Transactions</h2>
              {d.transactions.length === 0 ? <p className="muted">No transactions yet. Payments customers make through Click appear here.</p> : (
                <ul className="txn">
                  {d.transactions.map((t) => (
                    <li key={t.id}>
                      <span><strong>{t.label}</strong><span className="small muted"> · {when(t.at)} · {t.status}</span>
                        {t.gross && <span className="small muted"><br />Paid {formatMoney(t.gross)} · Click fees {formatMoney(t.commission)}</span>}</span>
                      <span className={`txn__amt ${Number(t.amount) > 0 ? 'txn__amt--in' : ''}`}>{Number(t.amount) > 0 ? '+' : ''}{formatMoney(t.amount)}</span>
                    </li>
                  ))}
                </ul>
              )}
              {(page > 1 || d.hasMore) && (
                <div className="pager">
                  <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Newer</Button>
                  <span className="small muted">Page {page}</span>
                  <Button size="sm" variant="outline" disabled={!d.hasMore} onClick={() => setPage((p) => p + 1)}>Older</Button>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}
