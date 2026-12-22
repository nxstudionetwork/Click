import { tr } from '../i18n';
import { useEffect, useMemo, useState } from 'react';
import { Link, useParams, Navigate } from 'react-router-dom';
import type { Product } from '@click/api';
import { ApiError } from '@click/api';
import { EmptyState, ErrorState, Icon, Rating, Skeleton, SmartImage, useToast } from '../components/ui';
import { CartBar } from '../features/cart/CartBar';
import { useCart, useCartActions } from '../features/cart/useCart';
import { ProductRow } from '../features/menu/ProductRow';
import { ProductSheet } from '../features/menu/ProductSheet';
import { useAddToCart } from '../features/menu/useAddToCart';
import { useMenu, useStore } from '../features/stores/hooks';
import { ProductCard } from '../features/stores/ProductCard';
import { WishlistButton } from '../features/wishlist/WishlistButton';
import { serviceForStoreType } from '../config/services';
import { useThemeOverride } from '../components/layout/AppShell';
import { etaLabel, formatMoney, priceLevelLabel } from '../lib/format';
import { track } from '../lib/analytics';

export function StorePage() {
  const { slug = '' } = useParams();
  const store = useStore(slug);
  const storeType = store.data?.storeType;
  useEffect(() => { if (slug && storeType) track('store_viewed', { store_id: slug, service: storeType }); }, [slug, storeType]);
  useThemeOverride(store.data ? serviceForStoreType(store.data.storeType).theme : null);
  const menu = useMenu(slug);
  const { data: cart } = useCart();
  const { update, remove } = useCartActions();
  const { addToCart, isAdding } = useAddToCart();
  const toast = useToast();
  const [selected, setSelected] = useState<Product | null>(null);
  const [menuQuery, setMenuQuery] = useState('');
  const categories = useMemo(() => {
    const term = menuQuery.trim().toLowerCase();
    const all = menu.data?.categories ?? [];
    if (!term) return all;
    return all
      .map((c) => ({ ...c, products: c.products.filter((p) => `${p.name} ${p.brand} ${p.description}`.toLowerCase().includes(term)) }))
      .filter((c) => c.products.length > 0);
  }, [menu.data, menuQuery]);

  if (store.isError) {
    return store.error instanceof ApiError && store.error.status === 404 ? (
      <EmptyState icon="alert" title={tr('s.store_not_found')} message={tr('s.it_may_have_moved_or_is_no_longer_on')} action={<Link className="btn btn--outline" to="/food">{tr('s.browse_food')}</Link>} />
    ) : (
      <ErrorState error={store.error} onRetry={() => store.refetch()} />
    );
  }
  if (store.isPending) return <div className="stack"><Skeleton height={200} radius={22} /><Skeleton height={28} width="60%" /><Skeleton height={60} /></div>;

  const s = store.data;
  if (s.storeType === 'grocery') return <Navigate to={`/groceries/store/${s.slug}`} replace />;
  const service = serviceForStoreType(s.storeType);
  const isRestaurant = s.storeType === 'restaurant';
  // Customisable dishes can sit on several cart lines (one per choice combination); the row shows their total.
  const qtyFor = (productId: string) => {
    const lines = cart?.items.filter((i) => i.product.id === productId) ?? [];
    return lines.length ? { ...lines[0]!, quantity: lines.reduce((n, i) => n + i.quantity, 0) } : undefined;
  };
  const busy = isAdding || update.isPending || remove.isPending;

  const changeQty = (productId: string, next: number) => {
    const item = qtyFor(productId);
    if (!item) return;
    const onError = (e: unknown) => toast(e instanceof Error ? e.message : tr('s.c_could_not_update_cart'), 'error');
    if (next <= 0) remove.mutate(item.id, { onError });
    else update.mutate({ id: item.id, quantity: next }, { onError });
  };

  return (
    <>
      <Link to={service.path} className="btn btn--ghost btn--sm" style={{ marginBottom: 12, paddingLeft: 4 }}><Icon name="back" size={18} /> {service.name}</Link>
      <section className="store-hero">
        <SmartImage src={s.imageUrl} alt={s.name} className="store-hero__media" />
        <div className="stack" style={{ gap: 'var(--s-3)' }}>
          <div className="stack" style={{ gap: 4 }}>
            <div className="spread" style={{ alignItems: 'flex-start' }}><h1>{s.name}</h1><WishlistButton target={{ storeId: s.id }} name={s.name} /></div>
            <span className="muted">{s.categories.map((c) => c.name).join(' · ')} {s.locality && <span className="dot-sep">{s.locality}</span>}</span>
          </div>
          {!s.isOpen && <div className="badge badge--danger" style={{ alignSelf: 'flex-start', padding: '6px 12px' }}>{tr('s.closed_not_accepting_orders_right_no')}</div>}
          <div className="store-facts">
            <div><strong><Rating value={s.ratingAverage} /></strong><span>{tr('s.c_ratings', { n: s.ratingCount.toLocaleString('en-IN') })}</span></div>
            <div><strong>{etaLabel(s.deliveryTimeMin, s.deliveryTimeMax)}</strong><span>{tr('s.delivery')}</span></div>
            <div><strong>{priceLevelLabel(s.priceLevel)}</strong><span>{Number(s.minOrderAmount) ? tr('s.c_min_amount', { amount: formatMoney(s.minOrderAmount, s.currency) }) : tr('s.c_no_minimum')}</span></div>
          </div>
          {s.offers.length > 0 && (
            <div className="row" style={{ flexWrap: 'wrap' }}>
              {s.offers.map((o) => <span key={o.id} className="badge badge--brand"><Icon name="tag" size={14} />{o.title}</span>)}
            </div>
          )}
        </div>
      </section>

      {menu.isError ? (
        <ErrorState error={menu.error} onRetry={() => menu.refetch()} />
      ) : menu.isPending ? (
        <div className="stack" style={{ marginTop: 24 }}>{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} height={96} />)}</div>
      ) : menu.data.categories.length === 0 ? (
        <EmptyState title={isRestaurant ? tr('s.c_menu_soon') : tr('s.c_no_products')} message={tr('s.this_store_hasn_t_published_its_cata')} />
      ) : (
        <>
          <div className="search" role="search" style={{ marginTop: 'var(--s-5)' }}>
            <Icon name="search" />
            <input value={menuQuery} onChange={(e) => setMenuQuery(e.target.value)} placeholder={tr('s.c_search_in', { name: s.name })} aria-label={tr('s.c_search_in', { name: s.name })} />
          </div>
          <nav className="menu-nav chips" aria-label={tr('s.menu_sections')}>
            {categories.map((c) => (
              <a key={c.id} className="chip" href={`#menu-${c.id}`} style={{ display: 'inline-flex', alignItems: 'center' }}>{c.name}</a>
            ))}
          </nav>
          {categories.length === 0 && <EmptyState title={tr('s.no_matching_items')} message={tr('s.try_another_search_term')} />}
          {categories.map((c) => (
            <section key={c.id} id={`menu-${c.id}`} className="menu-section section" style={{ marginTop: 'var(--s-4)' }}>
              <h2>{c.name} <span className="muted small">({c.products.length})</span></h2>
              {!isRestaurant ? (
                <div className="product-grid">
                  {c.products.map((p) => (
                    <ProductCard
                      key={p.id}
                      product={p}
                      currency={s.currency}
                      quantity={qtyFor(p.id)?.quantity ?? 0}
                      canOrder={s.isOpen}
                      busy={busy}
                      onAdd={() => addToCart(p)}
                      onChangeQuantity={(n) => changeQty(p.id, n)}
                    />
                  ))}
                </div>
              ) : (
              <div className="product-list">
                {c.products.map((p) => (
                  <ProductRow
                    key={p.id}
                    product={p}
                    currency={s.currency}
                    quantity={qtyFor(p.id)?.quantity ?? 0}
                    canOrder={s.isOpen}
                    busy={busy}
                    onOpen={() => setSelected(p)}
                    onAdd={() => addToCart(p)}
                    onChangeQuantity={(n) => changeQty(p.id, n)}
                  />
                ))}
              </div>
              )}
            </section>
          ))}
        </>
      )}

      <ProductSheet
        product={selected}
        currency={s.currency}
        canOrder={s.isOpen}
        busy={isAdding}
        onClose={() => setSelected(null)}
        onAdd={async (p, qty, note, optionIds) => { if (await addToCart(p, qty, note, optionIds)) setSelected(null); }}
      />
      <CartBar storeId={s.id} />
    </>
  );
}
