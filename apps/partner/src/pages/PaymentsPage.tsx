import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { PayoutAccountInput } from '@click/api';
import { AppShell } from '../components/AppShell';
import { usePayments, useSubmitPayout } from '../features/account/queries';
import { apiMessage, fieldErrors } from '../lib/format';
import { formatMoney } from '../lib/money';
import { Inspection } from './ProfilePage';

const day = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

function PayoutForm({ onDone }: { onDone: () => void }) {
  const submit = useSubmitPayout();
  const toast = useToast();
  const [f, setF] = useState<PayoutAccountInput>({ method: 'bank', holderName: '', bankName: '', accountNumber: '', confirmAccountNumber: '', ifsc: '', upiId: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const set = (p: Partial<PayoutAccountInput>) => setF((x) => ({ ...x, ...p }));
  const input = (key: keyof PayoutAccountInput, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="field">
      <span className="field__label">{label}</span>
      <input className="field__input" value={(f[key] as string) ?? ''} onChange={(e) => set({ [key]: e.target.value })} {...props} />
      {errors[key] && <span className="field__error">{errors[key]}</span>}
    </label>
  );
  return (
    <form className="mod editor" noValidate onSubmit={(e) => {
      e.preventDefault();
      setErrors({}); setError(null);
      submit.mutate(f, {
        onSuccess: () => { toast('Sent to Click for verification'); onDone(); },
        onError: (err) => { setErrors(fieldErrors(err)); setError(apiMessage(err)); },
      });
    }}>
      <h2 className="mod__title">Payout account</h2>
      <div className="seg" role="group" aria-label="Payout method">
        {(['bank', 'upi'] as const).map((m) => (
          <button key={m} type="button" className={`seg__btn ${f.method === m ? 'is-active' : ''}`} aria-pressed={f.method === m} onClick={() => set({ method: m })}>
            {m === 'bank' ? 'Bank account' : 'UPI'}</button>
        ))}
      </div>
      {input('holderName', 'Account holder name', { autoComplete: 'name', maxLength: 120 })}
      {f.method === 'bank' ? (
        <div className="editor__grid">
          {input('bankName', 'Bank name', { maxLength: 120 })}
          {input('ifsc', 'IFSC', { maxLength: 11, style: { textTransform: 'uppercase' } })}
          {input('accountNumber', 'Account number', { inputMode: 'numeric', autoComplete: 'off', maxLength: 18 })}
          {input('confirmAccountNumber', 'Re-enter account number', { inputMode: 'numeric', autoComplete: 'off', maxLength: 18, onPaste: (e) => e.preventDefault() })}
        </div>
      ) : input('upiId', 'UPI ID', { placeholder: 'name@okbank', autoComplete: 'off', maxLength: 80 })}
      <p className="small muted">The name must match your verified business or ID. Click verifies the account (partner team, then finance) before paying into it. The number is stored encrypted and only shown masked.</p>
      {error && <p className="field__error" role="alert">{error}</p>}
      <div className="dialog__actions">
        <button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
        <Button type="submit" loading={submit.isPending}>Send for verification</Button>
      </div>
    </form>
  );
}

/** Where Click pays you, the commercial terms Click set for you, and your settlements. Nothing here is hard-coded. */
export function PaymentsPage() {
  const q = usePayments();
  const [adding, setAdding] = useState(false);
  const d = q.data;
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Payments & payouts</h1>
          <p className="muted small">Customers pay Click; Click keeps its commission and fees and pays the rest to you on your settlement schedule.</p></div>
        {q.isPending ? <Skeleton height={220} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : d && (
          <>
            {d.pending && <Inspection change={d.pending} kind="payout" />}
            {adding ? <PayoutForm onDone={() => setAdding(false)} /> : (
              <section className="mod">
                <h2 className="mod__title"><Icon name="card" size={18} />Payout account</h2>
                {d.payoutAccount ? (
                  <dl className="ledger">
                    <div><dt>{d.payoutAccount.methodLabel}</dt><dd>{d.payoutAccount.masked}</dd></div>
                    <div><dt>Account holder</dt><dd>{d.payoutAccount.holderName}</dd></div>
                    {d.payoutAccount.ifsc && <div><dt>IFSC</dt><dd className="mono">{d.payoutAccount.ifsc}</dd></div>}
                    {d.payoutAccount.verifiedAt && <div><dt>Verified</dt><dd>{day(d.payoutAccount.verifiedAt)}</dd></div>}
                  </dl>
                ) : <p className="muted">No payout account yet. Add one so Click can pay your settlements.</p>}
                {!d.pending && <Button variant="outline" size="sm" onClick={() => setAdding(true)}>{d.payoutAccount ? 'Change payout account' : 'Add payout account'}</Button>}
              </section>
            )}

            <section className="mod">
              <h2 className="mod__title"><Icon name="receipt" size={18} />Your terms with Click</h2>
              {d.agreement ? (
                <dl className="ledger">
                  <div><dt>Commission</dt><dd>{Number(d.agreement.commissionPct)}% of each sale</dd></div>
                  {Number(d.agreement.platformFeePct) > 0 && <div><dt>Platform fee</dt><dd>{Number(d.agreement.platformFeePct)}%</dd></div>}
                  {Number(d.agreement.fixedFee) > 0 && <div><dt>Fixed fee</dt><dd>{formatMoney(d.agreement.fixedFee)} per order</dd></div>}
                  {Number(d.agreement.taxOnFeesPct) > 0 && <div><dt>GST on Click fees</dt><dd>{Number(d.agreement.taxOnFeesPct)}%</dd></div>}
                  <div><dt>Settlement</dt><dd>{d.agreement.settlementFrequency}, paid within {d.agreement.paymentTermsDays} days</dd></div>
                  <div><dt>Agreement</dt><dd>{d.agreement.ownAgreement ? 'Your own agreement' : 'Click standard terms'} · {d.agreement.model}</dd></div>
                </dl>
              ) : <p className="muted">Click hasn’t set your commercial terms yet. Nothing is deducted until it does.</p>}
            </section>

            <section className="mod">
              <h2 className="mod__title"><Icon name="wallet" size={18} />Settlements</h2>
              {d.settlements.length === 0 ? <p className="muted">No settlements yet. They appear here once Click runs your first settlement.</p> : (
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr><th>Period to</th><th>Batch</th><th className="num">Orders</th><th className="num">Sales</th><th className="num">Commission & fees</th>
                      <th className="num">Refunds & adj.</th><th className="num">You receive</th><th>Status</th></tr></thead>
                    <tbody>
                      {d.settlements.map((s) => (
                        <tr key={s.id}>
                          <td>{day(s.periodTo)}</td><td className="mono">{s.number}</td><td className="num">{s.transactions}</td><td className="num">{formatMoney(s.gross)}</td>
                          <td className="num">−{formatMoney(String(Number(s.commission) + Number(s.fees)))}</td>
                          <td className="num">{formatMoney(String(Number(s.adjustments) - Number(s.refunds)))}</td>
                          <td className="num"><strong>{formatMoney(s.netPayable)}</strong></td><td>{s.statusLabel}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <Link to="/wallet" className="small">See every transaction in your wallet →</Link>
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}
