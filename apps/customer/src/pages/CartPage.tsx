import { useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { CartPrescription } from './PharmaPage';
import type { Cart, CartGroup, StoreType } from '@click/api';
import { Button, EmptyState, ErrorState, Icon, QuantityStepper, Skeleton, SmartImage, useToast } from '../components/ui';
import { FreeDeliveryBar } from '../features/cart/DeliveryExtras';
import { Totals } from '../features/cart/Totals';
import { CART_SERVICES, CartTabs } from '../features/cart/CartTabs';
import { cartKey, useCart, useCartActions } from '../features/cart/useCart';
import { formatMoney } from '../lib/format';

/**
 * The one Click. cart. Food and groceries come from a single store; Shopping carts can hold several sellers, each
 * shown as its own parcel (delivery fee, free-delivery threshold) and placed as its own order at checkout.
 */
export function CartPage() {
  const cart = useCart();
  const { update, remove, clear } = useCartActions();
  const toast = useToast();
  const onError = (e: unknown) => toast(e instanceof Error ? e.message : 'Could not update cart.', 'error');
  const [picked, setPicked] = useState<StoreType | null>(null);

  if (cart.isError) return <ErrorState error={cart.error} onRetry={() => cart.refetch()} />;
  if (cart.isPending) return <div className="stack"><Skeleton height={28} width="30%" /><Skeleton height={180} /></div>;

  const c = cart.data;
  // Grocery baskets have their own page (per-store delivery, substitutions, price checks).
  if (c.mode === 'basket' && c.items.length > 0 && !picked) return <Navigate to="/groceries/basket" replace />;
  const current: StoreType | null = c.items.length === 0 ? null : (c.store?.storeType ?? c.groups[0]?.store.storeType ?? null);
  const active: StoreType = picked ?? current ?? 'restaurant';
  const tabs = <CartTabs active={active} current={current} count={c.itemCount} onPick={setPicked} />;
  if (active !== current) {
    const svc = CART_SERVICES.find((x) => x.type === active)!;
    const other = current ? CART_SERVICES.find((x) => x.type === current) : null;
    return (
      <div className="stack">
        <h1>Your cart</h1>
        {tabs}
        <EmptyState icon={svc.icon} title={`Your ${svc.label} cart is empty`}
          message={other ? `You have ${c.itemCount} item${c.itemCount === 1 ? '' : 's'} in your ${other.label} cart. Click. keeps one cart at a time: check it out or clear it to start a ${svc.label} order.` : `Add something from ${svc.label} and it appears here.`}
          action={<div className="row" style={{ flexWrap: 'wrap', justifyContent: 'center' }}>
            {other && <button type="button" className="btn btn--outline" onClick={() => setPicked(current)}>View {other.label} cart</button>}
            <Link to={svc.browse} className="btn btn--primary">{svc.cta}</Link></div>} />
      </div>
    );
  }
  const marketplace = c.mode === 'marketplace';
  const currency = c.groups[0]?.store.currency ?? 'INR';
  const repriced = c.items.filter((i) => i.priceChange);
  const rxBlocked = !!c.prescription?.required && !c.prescription.attached;
  const blocked = c.groups.some((g) => g.belowMinimum || !g.store.isOpen) || c.items.some((i) => !i.isAvailable) || repriced.length > 0 || rxBlocked;
  const busy = update.isPending || remove.isPending;

  return (
    <div className="checkout" data-theme={CART_SERVICES.find((x) => x.type === current)?.theme ?? (marketplace ? 'shopping' : undefined)}>
      <div className="stack">
        <div className="spread"><h1>Your cart</h1>{marketplace && c.groups.length > 1 && <span className="small muted">{c.groups.length} sellers · {c.groups.length} deliveries</span>}</div>
        {tabs}
        {c.prescription && c.store && <CartPrescription required={c.prescription.required} attached={c.prescription.attached} available={c.prescription.available} pharmacyId={c.store.id} />}
        {c.groups.map((g) => (
          <GroupCard key={g.store.id} cart={c} g={g} marketplace={marketplace} busy={busy}
            onQty={(id, n) => (n <= 0 ? remove.mutate(id, { onError }) : update.mutate({ id, quantity: n }, { onError }))} />
        ))}
        <Button variant="ghost" size="sm" onClick={() => clear.mutate(undefined, { onError })} loading={clear.isPending} style={{ alignSelf: 'flex-start' }}>Clear cart</Button>
      </div>
      <aside className="checkout__aside card card--pad stack">
        <h3>Bill details</h3>
        <Totals totals={c.totals} currency={currency} offerTitle={c.offer?.title} />
        {c.items.some((i) => !i.isAvailable) && <p className="badge badge--warning" style={{ whiteSpace: 'normal' }}>Remove or save for later the items that are currently unavailable to continue.</p>}
        {repriced.length > 0 && <p className="badge badge--warning" style={{ whiteSpace: 'normal' }}>Some prices changed since you added them. Review and accept the new prices to continue.</p>}
        <Link to="/checkout" className={`btn btn--primary btn--block ${blocked ? 'disabled' : ''}`} aria-disabled={blocked}
          onClick={(e) => blocked && e.preventDefault()} style={blocked ? { opacity: 0.55, cursor: 'not-allowed' } : undefined}>
          Proceed to checkout
        </Link>
        {marketplace && <Link to="/shopping" className="btn btn--ghost btn--block">Continue shopping</Link>}
      </aside>
    </div>
  );
}

function GroupCard({ cart, g, marketplace, busy, onQty }: { cart: Cart; g: CartGroup; marketplace: boolean; busy: boolean; onQty: (id: string, n: number) => void }) {
  const items = cart.items.filter((i) => g.itemIds.includes(i.id));
  const s = g.store;
  return (
    <section className="card card--pad seller-group" aria-label={`From ${s.name}`}>
      <div className="seller-group__head">
        <Link to={marketplace ? `/shopping/search?seller=${s.slug}` : `/stores/${s.slug}`} className="row">
          {!marketplace && <SmartImage src={s.imageUrl} alt={s.name} className="thumb" />}
          <span><span className="small muted">{marketplace ? 'Sold by ' : ''}</span><strong>{s.name}</strong>
            {s.isVerified && marketplace && <span className="verified" style={{ marginLeft: 6 }}><Icon name="shield" size={12} /> Verified</span>}</span>
        </Link>
        {marketplace && <span className="small">{Number(g.deliveryFee) ? `Delivery ${formatMoney(g.deliveryFee, s.currency)}` : 'Free delivery'}</span>}
      </div>
      {marketplace && <FreeDeliveryBar subtotal={g.subtotal} remaining={g.freeDeliveryRemaining} currency={s.currency} store={s.name}
        unlocked={!g.freeDeliveryRemaining && s.freeDeliveryAbove != null && Number(g.deliveryFee) === 0} />}
      {items.map((i) => (
        <div key={i.id} className="line">
          <div>
            <Link to={`/products/${i.product.id}`}>{i.product.name}</Link>
            {i.variant && <div className="muted small">{i.variant.label}</div>}
            {i.options.length > 0 && <div className="muted small">{i.options.map((o) => o.name).join(' · ')}</div>}
            {i.note && <div className="muted small">“{i.note}”</div>}
            {!i.isAvailable && <span className="badge badge--warning">Currently unavailable</span>}
            {i.requiresPrescription && <span className="ph-rx">Rx · Prescription required</span>}
            {i.priceChange && <PriceNotice id={i.id} change={i.priceChange} currency={s.currency} />}
            <LineActions id={i.id} productId={i.product.id} name={i.product.name} unavailable={!i.isAvailable} />
          </div>
          <QuantityStepper value={i.quantity} busy={busy} label={i.product.name} onChange={(n) => onQty(i.id, n)} />
          <strong style={{ minWidth: 72, textAlign: 'right' }}>{formatMoney(i.lineTotal, s.currency)}</strong>
        </div>
      ))}
      {g.belowMinimum && <p className="badge badge--warning">Add {formatMoney(Number(s.minOrderAmount) - Number(g.subtotal), s.currency)} more to reach {s.name}’s minimum order</p>}
      {!s.isOpen && <p className="badge badge--danger">{s.name} isn’t taking orders right now</p>}
    </section>
  );
}

/** "Price updated": old and new price; the customer accepts the new one before checkout (stored on the server). */
function PriceNotice({ id, change, currency }: { id: string; change: { from: string; to: string }; currency: string }) {
  const qc = useQueryClient();
  const ack = useMutation({ mutationFn: () => api.customer.cart.updateItem(id, { acknowledgePrice: true }), onSuccess: (c) => qc.setQueryData(cartKey, c) });
  const up = Number(change.to) > Number(change.from);
  return (
    <div className="cart-note" role="status">
      <span><strong>Price updated</strong> <s className="muted">{formatMoney(change.from, currency)}</s> → <strong className={up ? 'cart-note--up' : 'cart-note--down'}>{formatMoney(change.to, currency)}</strong></span>
      <Button size="sm" variant="secondary" loading={ack.isPending} onClick={() => ack.mutate()}>OK</Button>
    </div>
  );
}

/** Save for later (moves the item to your Wishlist) and Find similar (Global Search). */
function LineActions({ id, productId, name, unavailable }: { id: string; productId: string; name: string; unavailable: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: async () => { await api.customer.wishlist.add({ productId }); return api.customer.cart.removeItem(id); },
    onSuccess: (c) => { qc.setQueryData(cartKey, c); qc.invalidateQueries({ queryKey: ['customer', 'wishlist'] }); toast('Saved for later in your Wishlist'); },
    onError: (e) => toast(e instanceof Error ? e.message : 'Couldn’t save it.', 'error'),
  });
  return (
    <div className="cart-actions small">
      <button type="button" className="link-btn" disabled={save.isPending} onClick={() => save.mutate()}>Save for later</button>
      {unavailable && <Link to={`/search?q=${encodeURIComponent(name)}`} className="link-btn">Find similar</Link>}
    </div>
  );
}
