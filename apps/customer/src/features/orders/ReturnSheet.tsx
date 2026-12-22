import { tr } from '../../i18n';
import { useEffect, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ApiError, type OrderDetail, type ReturnKind, type ReturnReason } from '@click/api';
import { Button, Icon, Sheet, TextArea, useToast } from '../../components/ui';
import { api } from '../../lib/api';

const REASONS: { id: ReturnReason; label: string }[] = [
  { id: 'damaged', get label() { return tr('s.k_arrived_damaged'); } }, { id: 'wrong_item', get label() { return tr('s.k_wrong_item'); } }, { id: 'not_as_described', get label() { return tr('s.k_not_as_described'); } },
  { id: 'size_fit', get label() { return tr('s.k_size_or_fit_issue'); } }, { id: 'defective', get label() { return tr('s.k_doesn_t_work'); } }, { id: 'changed_mind', get label() { return tr('s.k_no_longer_needed'); } },
];

/** Request a return or replacement for a delivered Shopping item. The seller/Click. reviews it; nothing is refunded automatically. */
export function ReturnSheet({ order, itemId, onClose, onDone }: { order: OrderDetail; itemId: string | null; onClose: () => void; onDone: (o: OrderDetail) => void }) {
  const item = order.items.find((i) => i.id === itemId);
  const [kind, setKind] = useState<ReturnKind>('return');
  const [reason, setReason] = useState<ReturnReason | null>(null);
  const [qty, setQty] = useState(1);
  const [details, setDetails] = useState('');
  const toast = useToast();
  useEffect(() => { if (item) { setKind(item.replacementOnly ? 'replacement' : 'return'); setReason(null); setQty(1); setDetails(''); } }, [item]);
  const send = useMutation({
    mutationFn: () => api.customer.orders.requestReturn(order.id, item!.id, { kind, reason: reason!, details, quantity: qty }),
    onSuccess: (o) => { onDone(o); toast(tr('s.p_request_sent_well_update_you')); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_send_the_request'), 'error'),
  });
  return (
    <Sheet open={!!item} onClose={onClose} label={tr('s.return_or_replace')}>
      {item && (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); if (reason) send.mutate(); }}>
          <div className="spread"><h2>{tr('s.return_or_replace')}</h2><button type="button" className="icon-btn" aria-label={tr('common.close')} onClick={onClose}><Icon name="close" /></button></div>
          <p className="small">{item.productName}{item.optionsSummary ? ` · ${item.optionsSummary}` : ''}</p>
          <div className="chips" role="radiogroup" aria-label={tr('s.what_would_you_like')}>
            {!item.replacementOnly && <button type="button" role="radio" aria-checked={kind === 'return'} className="chip" aria-pressed={kind === 'return'} onClick={() => setKind('return')}>{tr('s.return_for_refund')}</button>}
            <button type="button" role="radio" aria-checked={kind === 'replacement'} className="chip" aria-pressed={kind === 'replacement'} onClick={() => setKind('replacement')}>{tr('s.replacement')}</button>
          </div>
          {item.replacementOnly && <p className="small muted">{tr('s.this_item_can_be_replaced_not_refund')}</p>}
          <fieldset className="stack" style={{ gap: 6, border: 0, padding: 0 }}>
            <legend className="small" style={{ fontWeight: 600, marginBottom: 6 }}>{tr('s.reason')}</legend>
            {REASONS.map((r) => (
              <label key={r.id} className="option"><input type="radio" name="reason" checked={reason === r.id} onChange={() => setReason(r.id)} /><span>{r.label}</span></label>
            ))}
          </fieldset>
          {item.quantity > 1 && (
            <label className="small">{tr('s.how_many')} <select className="shop-select" value={qty} onChange={(e) => setQty(Number(e.target.value))}>
              {Array.from({ length: item.quantity }, (_, i) => <option key={i + 1} value={i + 1}>{i + 1}</option>)}</select></label>
          )}
          <TextArea label={tr('s.details_optional')} maxLength={500} value={details} onChange={(e) => setDetails(e.target.value)} />
          <p className="small muted">{kind === 'return' ? tr('s.p_once_approved_the_amount_you_paid') : tr('s.p_once_approved_the_seller_sends_a')}</p>
          <Button type="submit" block disabled={!reason} loading={send.isPending}>{tr('s.send_request')}</Button>
        </form>
      )}
    </Sheet>
  );
}
