import { tr } from '../../i18n';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ApiError, type Cart } from '@click/api';
import { Button, Icon, useToast } from '../../components/ui';
import { api } from '../../lib/api';
import { formatMoney } from '../../lib/format';
import { cartKey } from './useCart';

/** Offers for the cart's store. Applying is validated by the server; the bill updates from its response. */
export function OfferPicker({ cart }: { cart: Cart }) {
  const qc = useQueryClient();
  const toast = useToast();
  const currency = cart.groups[0]?.store.currency ?? cart.store?.currency ?? 'INR';
  const sellers = new Map(cart.groups.map((g) => [g.store.id, g.store.name]));
  const multi = cart.groups.length > 1;
  const onSuccess = (c: Cart) => qc.setQueryData(cartKey, c);
  const onError = (e: unknown) => toast(e instanceof ApiError ? e.message : tr('s.c_offer_fail'), 'error');
  const apply = useMutation({ mutationFn: api.customer.cart.applyOffer, onSuccess: (c) => { onSuccess(c); toast(tr('s.c_offer_applied')); }, onError });
  const remove = useMutation({ mutationFn: api.customer.cart.removeOffer, onSuccess, onError });
  const applied = cart.offer;

  if (!applied && cart.offers.length === 0) {
    return <p className="small muted">{multi || !cart.groups[0] ? tr('s.c_no_offers_sellers') : tr('s.c_no_offers_store', { store: cart.groups[0].store.name })}</p>;
  }
  return (
    <div className="offer-pick">
      {applied?.problem && (
        <p className="offer-pick__warn" role="alert"><Icon name="alert" size={16} />{tr('s.c_offer_no_longer', { title: applied.title, problem: applied.problem ?? '' })}</p>
      )}
      {cart.offers.map((o) => {
        const on = applied?.id === o.id && !applied.problem;
        return (
          <div key={o.id} className={`offer-pick__row ${on ? 'is-on' : ''} ${o.problem ? 'is-off' : ''}`}>
            <span className="offer-pick__icon"><Icon name="tag" size={18} /></span>
            <span className="offer-pick__text">
              <strong>{o.title}{multi && <span className="muted" style={{ fontWeight: 400 }}> · {sellers.get(o.storeId)}</span>}</strong>
              <span>{on ? tr('s.c_applied_save', { amount: formatMoney(cart.totals.discount, currency) }) : o.problem ?? (o.saving ? tr('s.c_save_on_order', { amount: formatMoney(o.saving, currency) }) : o.description)}</span>
            </span>
            {on ? (
              <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => remove.mutate()}>{tr('s.remove')}</Button>
            ) : (
              <Button size="sm" variant="secondary" disabled={!!o.problem} loading={apply.isPending && apply.variables === o.id} onClick={() => apply.mutate(o.id)}>{tr('s.apply')}</Button>
            )}
          </div>
        );
      })}
    </div>
  );
}
