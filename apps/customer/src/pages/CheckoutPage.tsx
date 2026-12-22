import { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type PaymentMethod } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { Button, EmptyState, ErrorState, Skeleton, TextArea } from '../components/ui';
import { DeliveryTips } from '../features/cart/DeliveryExtras';
import { useT, tr } from '../i18n';
import { AddressForm } from '../features/addresses/AddressForm';
import { useAddresses } from '../features/addresses/useAddresses';
import { OfferPicker } from '../features/cart/OfferPicker';
import { Totals } from '../features/cart/Totals';
import { cartKey, useCart } from '../features/cart/useCart';
import { deliveryWindow } from '../features/shop/time';
import { track } from '../lib/analytics';
import { api } from '../lib/api';
import { useDeliveryLocation } from '../location/LocationProvider';
import { OnlineMethodOptions } from '../features/payments/OnlinePay';
import { GiftCardOption } from './GiftCardsPage';
import { CheckoutRewards } from '../features/payments/CheckoutRewards';
import { WalletOption } from '../features/wallet/WalletOption';
import { walletKey } from '../features/wallet/useWallet';
import { formatMoney } from '../lib/format';
import { addressLabel } from '../location/addressLabel';

export function CheckoutPage() {
  const { user } = useAuth();
  useEffect(() => { track('checkout_started', { service: 'cart' }); }, []);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const cart = useCart();
  const addresses = useAddresses();
  const { selected: selectedLocation, select: selectLocation } = useDeliveryLocation();
  const [addressId, setAddressId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [payment, setPayment] = useState<PaymentMethod>('cash_on_delivery');
  const [giftCard, setGiftCard] = useState('');
  const [note, setNote] = useState('');
  // One key per checkout attempt: retries/double-clicks can never create two orders (or two checkouts).
  const idempotencyKey = useRef(crypto.randomUUID());
  const marketplace = cart.data?.mode === 'marketplace';
  // Per-seller delivery estimates for the chosen address (Shopping only; food uses the store's ETA).
  const estimates = useQuery({ queryKey: [...cartKey, 'estimates', addressId], queryFn: () => api.customer.cart.get(addressId),
    enabled: marketplace && !!addressId, staleTime: 30_000 });

  useEffect(() => {
    if (!addressId && addresses.data?.length) setAddressId((selectedLocation ?? addresses.data.find((a) => a.isDefault) ?? addresses.data[0]!).id);
  }, [addresses.data, addressId, selectedLocation]);

  const onError = (e: unknown) => {
    // Business-rule rejections (e.g. item sold out, deal ended) are final for this attempt; refresh the cart.
    if (e instanceof ApiError && e.status !== 0) {
      idempotencyKey.current = crypto.randomUUID();
      qc.invalidateQueries({ queryKey: cartKey });
    }
  };
  const done = () => {
    qc.invalidateQueries({ queryKey: cartKey });
    qc.invalidateQueries({ queryKey: ['customer', 'orders'] });
    qc.invalidateQueries({ queryKey: walletKey });
  };
  const t = useT();
  const place = useMutation({
    mutationFn: api.customer.orders.place,
    onSuccess: (order) => { done(); navigate(`/orders/${order.id}`, { replace: true, state: { justPlaced: true } }); },
    onError,
  });
  const checkout = useMutation({
    mutationFn: api.customer.orders.checkout,
    onSuccess: (r) => {
      done();
      if (r.checkout && r.orders.length > 1) navigate(`/checkout/done/${r.checkout.id}`, { replace: true });
      else navigate(`/orders/${r.orders[0]!.id}`, { replace: true, state: { justPlaced: true } });
    },
    onError,
  });
  const submitting = place.isPending || checkout.isPending;

  const c = cart.data;
  const codAvailable = !c || c.groups.every((g) => g.codAvailable);
  useEffect(() => { if (!codAvailable && payment === 'cash_on_delivery') setPayment('wallet'); }, [codAvailable, payment]);

  if (c?.mode === 'basket') return <Navigate to="/groceries/checkout" replace />;
  if (cart.isError) return <ErrorState error={cart.error} onRetry={() => cart.refetch()} />;
  if (cart.isPending || addresses.isPending) return <div className="stack"><Skeleton height={28} width="30%" /><Skeleton height={220} /></div>;
  if (!c || c.items.length === 0) {
    return <EmptyState icon="bag" title={t('checkout.nothing')} message={t('checkout.empty')} action={<Link to="/shopping" className="btn btn--primary">{t('cart.cta.retail')}</Link>} />;
  }
  const currency = c.groups[0]?.store.currency ?? 'INR';
  const list = addresses.data ?? [];
  const showForm = adding || list.length === 0;
  const open = c.groups.every((g) => g.store.isOpen);
  const belowMin = c.groups.filter((g) => g.belowMinimum);
  const rxMissing = !!c.prescription?.required && !c.prescription.attached;
  const canPlace = !!addressId && !showForm && open && c.items.every((i) => i.isAvailable && !i.priceChange) && belowMin.length === 0 && !rxMissing;
  const err = [place.error, checkout.error].find((e): e is ApiError => e instanceof ApiError) ?? null;
  const estimateFor = (storeId: string) => estimates.data?.groups.find((g) => g.store.id === storeId)?.deliveryEstimate ?? null;

  const submit = () => {
    if (!addressId) return;
    const input = { addressId, paymentMethod: payment, idempotencyKey: idempotencyKey.current, customerNote: note, ...(payment === 'gift_card' ? { giftCardId: giftCard } : {}) };
    if (marketplace) checkout.mutate(input); else place.mutate(input);
  };

  return (
    <div className="checkout" data-theme={marketplace ? 'shopping' : undefined}>
      <div className="stack">
        <h1>{t('checkout.title')}</h1>

        <section className="card card--pad stack" aria-labelledby="addr-h">
          <div className="spread">
            <h3 id="addr-h">{t('checkout.address')}</h3>
            {!showForm && <Button variant="ghost" size="sm" onClick={() => setAdding(true)}>{t('checkout.addNew')}</Button>}
          </div>
          {showForm ? (
            <AddressForm
              defaultName={user?.fullName}
              onSaved={(a) => { setAddressId(a.id); selectLocation(a.id); setAdding(false); }}
              onCancel={list.length ? () => setAdding(false) : undefined}
            />
          ) : (
            <div className="stack" style={{ gap: 'var(--s-2)' }} role="radiogroup" aria-label={tr('s.delivery_address')}>
              {list.map((a) => (
                <label key={a.id} className="option">
                  <input type="radio" name="address" checked={addressId === a.id} onChange={() => { setAddressId(a.id); selectLocation(a.id); }} />
                  <div>
                    <strong style={{ textTransform: 'capitalize' }}>{addressLabel(a.label)}</strong>
                    <div className="small">{a.recipientName} · {a.phone}</div>
                    <div className="muted small">{[a.line1, a.line2, a.landmark, a.city, a.postalCode].filter(Boolean).join(', ')}</div>
                  </div>
                </label>
              ))}
            </div>
          )}
        </section>

        <section className="card card--pad stack" aria-labelledby="review-h">
          <h3 id="review-h">{marketplace ? (c.groups.length > 1 ? t('checkout.reviewDeliveries', { n: c.groups.length }) : t('checkout.reviewDelivery')) : t('checkout.reviewOrder', { store: c.groups[0]?.store.name ?? '' })}</h3>
          {c.groups.map((g) => {
            const est = estimateFor(g.store.id);
            return (
              <div key={g.store.id} className="seller-group">
                {marketplace && (
                  <div className="seller-group__head">
                    <strong className="small">{t('checkout.from', { store: g.store.name })}</strong>
                    <span className="seller-group__est">
                      {t('checkout.standard', { fee: Number(g.deliveryFee) ? formatMoney(g.deliveryFee, currency) : t('common.free') })}
                      {est ? t('checkout.estimated', { window: deliveryWindow(est) }) : estimates.isFetching ? t('checkout.estimating') : ''}
                    </span>
                  </div>
                )}
                {c.items.filter((i) => g.itemIds.includes(i.id)).map((i) => (
                  <div key={i.id} className="spread small">
                    <span>{i.quantity} × {i.product.name}{(i.variant || i.options.length > 0) && <span className="muted"> ({i.variant?.label ?? i.options.map((o) => o.name).join(', ')})</span>}</span>
                    <span>{formatMoney(i.lineTotal, currency)}</span>
                  </div>
                ))}
              </div>
            );
          })}
          {marketplace && c.groups.length > 1 && <p className="small muted">{t('checkout.splitNote', { n: c.groups.length })}</p>}
          <Link to="/cart" className="small" style={{ color: 'var(--c-brand)', fontWeight: 600 }}>{t('checkout.editCart')}</Link>
          <DeliveryTips note={note} onChange={setNote} />
          <TextArea label={marketplace ? t('checkout.noteMarket') : t('checkout.noteFood')} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
        </section>

        <section className="card card--pad stack" aria-labelledby="offer-h">
          <h3 id="offer-h">{t('checkout.offers')}</h3>
          <OfferPicker cart={c} />
        </section>

        <CheckoutRewards subtotal={c.totals.subtotal} />

        <section className="card card--pad stack" aria-labelledby="pay-h">
          <h3 id="pay-h">{t('checkout.payment')}</h3>
          <label className="option" style={!codAvailable ? { opacity: 0.6, cursor: 'not-allowed' } : undefined}>
            <input type="radio" name="payment" disabled={!codAvailable} checked={payment === 'cash_on_delivery'} onChange={() => setPayment('cash_on_delivery')} />
            <div><strong>{t('checkout.cod')}</strong><div className="muted small">
              {codAvailable ? t('checkout.codHint') : t('checkout.codNo', { stores: c.groups.filter((g) => !g.codAvailable).map((g) => g.store.name).join(', ') })}
            </div></div>
          </label>
          <WalletOption total={c.totals.total} currency={currency} checked={payment === 'wallet'} onSelect={() => setPayment('wallet')} />
          <GiftCardOption service={marketplace ? 'shop' : c.groups[0]?.store.storeType === 'grocery' ? 'groceries' : 'food'} total={c.totals.total} value={{ method: payment, card: giftCard }} onSelect={(id) => { setPayment('gift_card'); setGiftCard(id); }} />
          <OnlineMethodOptions value={payment} onChange={(m) => setPayment(m as PaymentMethod)} />
        </section>
      </div>

      <aside className="checkout__aside card card--pad stack">
        <h3>{t('cart.bill')}</h3>
        <Totals totals={c.totals} currency={currency} offerTitle={c.offer?.title} />
        {err && (
          <div className="badge badge--danger" role="alert" style={{ whiteSpace: 'normal', padding: '8px 12px' }}>
            {err.message}
            {Array.isArray(err.details?.items) && ` (${(err.details.items as string[]).join(', ')})`}
          </div>
        )}
        <Button block loading={submitting} disabled={!canPlace || submitting} onClick={submit}>
          {marketplace && c.groups.length > 1 ? t('checkout.placeMany', { n: c.groups.length, total: formatMoney(c.totals.total, currency) }) : t('checkout.placeOne', { total: formatMoney(c.totals.total, currency) })}
        </Button>
        {!open && <p className="small muted">{t('checkout.closed')}</p>}
        {belowMin.map((g) => <p key={g.store.id} className="small muted">{t('checkout.belowMin', { amount: formatMoney(Number(g.store.minOrderAmount) - Number(g.subtotal), currency), store: g.store.name })}</p>)}
        {c.items.some((i) => i.priceChange) && <p className="small muted">{t('checkout.priceChanged')} <Link to="/cart">{t('checkout.reviewInCart')}</Link>.</p>}
        {rxMissing && <p className="small muted">{tr('s.prescription_medicines_need_a_verifi')} <Link to="/cart">{tr('s.attach_it_in_your_cart')}</Link>.</p>}
      </aside>
    </div>
  );
}
