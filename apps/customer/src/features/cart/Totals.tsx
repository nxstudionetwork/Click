import type { CartTotals } from '@click/api';
import { formatMoney } from '../../lib/format';
import { useT } from '../../i18n';

/** Bill breakdown. Every figure comes from the server; the client never computes prices. */
export function Totals({ totals, currency, offerTitle }: { totals: CartTotals; currency: string; offerTitle?: string }) {
  const t = useT();
  const discount = Number(totals.discount);
  return (
    <div className="totals">
      <div><span>{t('cart.itemTotal')}</span><span>{formatMoney(totals.subtotal, currency)}</span></div>
      <div><span>{t('cart.deliveryFee')}</span><span>{Number(totals.deliveryFee) ? formatMoney(totals.deliveryFee, currency) : t('common.free')}</span></div>
      <div><span>{t('cart.taxes')}</span><span>{formatMoney(totals.tax, currency)}</span></div>
      {discount > 0 && <div className="totals__saving"><span>{offerTitle ? t('cart.offer', { title: offerTitle }) : t('cart.discount')}</span><span>−{formatMoney(totals.discount, currency)}</span></div>}
      <div className="totals__grand"><span>{t('cart.toPay')}</span><span>{formatMoney(totals.total, currency)}</span></div>
    </div>
  );
}
