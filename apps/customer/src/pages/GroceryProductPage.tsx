import { tr } from '../i18n';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { EmptyState, ErrorState, Icon, Skeleton, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { WishlistButton } from '../features/wishlist/WishlistButton';
import { AddControl, BasketBar, GroceryImage, Price, Rail, Section, StatusPill } from '../features/groceries/parts';
import { useGroceryAt } from '../features/groceries/useGroceries';
import { api } from '../lib/api';
import { formatMoney } from '../lib/format';

/** A store's listing: price/MRP, stock, freshness, details, the same pack at other nearby stores, and related items. */
export function GroceryProductPage() {
  useThemeOverride('grocery');
  const { id = '' } = useParams();
  const { at, key } = useGroceryAt();
  const { status } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['groceries', 'product', id, key, status], queryFn: () => api.groceries.product(id, at) });
  const notify = useMutation({
    mutationFn: () => api.groceries.alert({ productId: id }),
    onSuccess: () => { toast('We’ll notify you when it’s back in stock.'); qc.invalidateQueries({ queryKey: ['groceries', 'product', id] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : 'Couldn’t set the reminder.', 'error'),
  });

  if (q.isError) {
    return q.error instanceof ApiError && q.error.status === 404
      ? <EmptyState icon="grocery" title={tr('s.product_not_found')} message={tr('s.the_store_may_have_removed_it')} action={<Link to="/groceries" className="btn btn--outline">{tr('s.browse_groceries')}</Link>} />
      : <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  if (q.isPending) return <div className="gr-page" data-theme="grocery"><Skeleton height={320} radius={24} /><Skeleton height={120} /></div>;
  const p = q.data;
  const nutrition = Object.entries(p.nutrition ?? {});
  const others = p.compare.filter((c) => c.id !== p.id);

  return (
    <div className="gr-page" data-theme="grocery">
      <Link to={`/groceries/store/${p.store.slug}`} className="gr-back"><Icon name="back" size={18} /> {p.store.name}</Link>
      <article className="gr-pdp">
        <div className="gr-pdp__media"><GroceryImage l={p} large /></div>
        <div className="gr-pdp__info">
          <div className="spread" style={{ alignItems: 'flex-start' }}>
            <div>
              {p.brand && <span className="gr-card__brand">{p.brand}</span>}
              <h1>{p.name}</h1>
              <p className="muted">{p.size}{p.perUnit ? ` · ${p.perUnit}` : ''}</p>
            </div>
            <WishlistButton target={{ productId: p.id }} name={p.name} />
          </div>
          <Price l={p} />
          {p.dealEndsAt && <p className="small">Deal ends {new Date(p.dealEndsAt).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</p>}
          <div className="gr-pdp__tags">
            {p.freshToday && <span className="gr-badge gr-badge--fresh">{tr('s.received_today')}</span>}
            {!p.freshToday && p.receivedOn && <span className="gr-badge">Received {new Date(p.receivedOn).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>}
            {p.attributes.map((a) => <span key={a} className="gr-badge">{a}</span>)}
            {p.dietary === 'veg' && <span className="gr-badge">{tr('s.vegetarian')}</span>}
            {p.dietary === 'vegan' && <span className="gr-badge">{tr('s.vegan')}</span>}
            {p.stockLeft != null && <span className="gr-badge gr-badge--warn">Only {p.stockLeft} left</span>}
          </div>
          {p.pricingNote && <p className="small gr-note"><Icon name="alert" size={14} /> {p.pricingNote}</p>}
          <div className="gr-pdp__buy">
            {p.inStock ? <AddControl l={p} /> : (
              <div className="row">
                <span className="gr-oos">{tr('s.out_of_stock')}</span>
                {status === 'authenticated' && (p.alertSet ? <span className="small muted">{tr('s.we_ll_notify_you')}</span>
                  : <button type="button" className="btn btn--sm btn--primary" onClick={() => notify.mutate()} disabled={notify.isPending}>{tr('s.notify_me')}</button>)}
              </div>
            )}
          </div>
          <div className="gr-pdp__store">
            <Icon name="store" size={16} />
            <span>{tr('cart.soldBy')} <Link to={`/groceries/store/${p.store.slug}`}><strong>{p.store.name}</strong></Link></span>
            <StatusPill status={p.delivery.status} />
            {p.delivery.etaLabel && <span className="small muted">{p.delivery.etaLabel}</span>}
          </div>
          {!p.delivery.deliverable && p.delivery.reason && <p className="small gr-note">{p.delivery.reason}</p>}
          {!p.delivery.etaLabel && p.delivery.deliverable && <p className="small muted">{tr('s.estimated_delivery_shown_at_checkout')}</p>}
        </div>
      </article>

      {others.length > 0 && (
        <Section title={tr('s.compare_nearby')} subtitle={`The same ${p.brand ? `${p.brand} ` : ''}${p.name}, ${p.size}, at other stores near you.`}>
          <div className="gr-compare">
            {p.compare.map((c) => (
              <Link key={c.id} to={`/groceries/p/${c.id}`} className={`gr-compare__row${c.id === p.id ? ' is-current' : ''}`}>
                <strong>{c.store.name}</strong>
                <span className="small muted">{c.distanceKm != null ? `${c.distanceKm.toFixed(1)} km` : ''}{c.store.etaLabel ? ` · ${c.store.etaLabel}` : ''}</span>
                <span>{c.inStock ? formatMoney(c.price) : 'Out of stock'}</span>
              </Link>
            ))}
          </div>
        </Section>
      )}

      {(p.description || p.ingredients || nutrition.length > 0) && (
        <section className="card card--pad stack gr-details">
          <h2 className="gr-h3">{tr('s.product_details')}</h2>
          {p.description && <p className="small">{p.description}</p>}
          {p.ingredients && <p className="small"><strong>Ingredients:</strong> {p.ingredients}</p>}
          {nutrition.length > 0 && (
            <table className="gr-nutrition"><caption className="small muted">{tr('s.nutrition_per_100_g_ml')}</caption>
              <tbody>{nutrition.map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>)}</tbody></table>
          )}
          {p.imageCredit && p.imageSource && <p className="small muted">Photo: <a href={p.imageSource} target="_blank" rel="noreferrer">{p.imageCredit}</a> (illustrative of the product type)</p>}
        </section>
      )}

      {p.together.length > 0 && <Section title={tr('s.frequently_bought_together')} subtitle={tr('s.from_orders_placed_on_click')}><Rail items={p.together} /></Section>}
      {p.similar.length > 0 && <Section title={tr('s.similar_products')}><Rail items={p.similar} /></Section>}
      {p.reviews.length > 0 && (
        <Section title={tr('quick.reviews')}>
          <div className="stack">{p.reviews.map((r) => <p key={r.id} className="small"><Icon name="star" size={12} /> {r.rating} · {r.title || r.body} — {r.author}</p>)}</div>
        </Section>
      )}
      <BasketBar />
    </div>
  );
}
