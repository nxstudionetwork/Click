import { tr } from '../i18n';
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { EmptyState, ErrorState, Icon, Skeleton, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { WishlistButton } from '../features/wishlist/WishlistButton';
import { Badges, BasketBar, ProductCard, Rail, Section, StatusPill } from '../features/groceries/parts';
import { useGroceryAt } from '../features/groceries/useGroceries';
import { api } from '../lib/api';
import { formatMoney } from '../lib/format';

/** One vendor's store: its own catalogue, prices, stock, offers, hours and delivery options. */
export function GroceryStorePage() {
  useThemeOverride('grocery');
  const { slug = '' } = useParams();
  const { at, key } = useGroceryAt();
  const { status } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const store = useQuery({ queryKey: ['groceries', 'store', slug, key, status], queryFn: () => api.groceries.store(slug, at) });
  const [cat, setCat] = useState<string>('');
  const [q, setQ] = useState('');
  const [debounced, setDebounced] = useState('');
  const [sort, setSort] = useState('popular');
  useEffect(() => { const t = setTimeout(() => setDebounced(q.trim()), 250); return () => clearTimeout(t); }, [q]);
  const products = useQuery({
    queryKey: ['groceries', 'store-products', slug, cat, debounced, sort, key],
    queryFn: () => api.groceries.storeProducts(slug, { category: cat || undefined, q: debounced || undefined, sort }, at),
    placeholderData: keepPreviousData,
  });
  const notify = useMutation({
    mutationFn: () => api.groceries.alert({ storeId: store.data!.id }),
    onSuccess: () => { toast(tr('s.c_notify_reopen')); qc.invalidateQueries({ queryKey: ['groceries', 'store', slug] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.c_reminder_fail'), 'error'),
  });

  if (store.isError) {
    return store.error instanceof ApiError && store.error.status === 404
      ? <EmptyState icon="store" title={tr('s.store_not_found')} message={tr('s.it_may_have_moved_or_is_no_longer_on')} action={<Link className="btn btn--outline" to="/groceries">{tr('s.browse_groceries')}</Link>} />
      : <ErrorState error={store.error} onRetry={() => store.refetch()} />;
  }
  if (store.isPending) return <div className="gr-page" data-theme="grocery"><Skeleton height={220} radius={24} /><Skeleton height={60} /><Skeleton height={300} /></div>;
  const s = store.data;
  const unavailable = s.status.state === 'unavailable';

  return (
    <div className="gr-page" data-theme="grocery">
      <Link to="/groceries" className="gr-back"><Icon name="back" size={18} /> {tr('cart.svc.grocery')}</Link>
      <section className="gr-storehero">
        {s.coverUrl && <img className="gr-storehero__cover" src={s.coverUrl} alt="" />}
        <div className="gr-storehero__body">
          <div className="spread" style={{ alignItems: 'flex-start' }}>
            <div className="gr-storehero__id">
              <span className="gr-store__mark gr-store__mark--lg" aria-hidden="true">{s.name.slice(0, 1)}</span>
              <div>
                <h1>{s.name}</h1>
                <p className="small muted">{s.categories.map((c) => c.name).slice(0, 4).join(' · ')}</p>
              </div>
            </div>
            <WishlistButton target={{ storeId: s.id }} name={s.name} />
          </div>
          <Badges badges={s.badges} />
          <div className="gr-storehero__facts">
            <StatusPill status={s.status} />
            {s.rating ? <span><Icon name="star" size={14} /> {s.rating.average} ({tr('s.c_ratings', { n: s.rating.count })})</span> : <span className="muted">{tr('s.no_ratings_yet')}</span>}
            {s.etaLabel && <span><Icon name="clock" size={14} /> {s.etaLabel}</span>}
            {s.distanceKm != null && <span><Icon name="pin" size={14} /> {s.distanceKm.toFixed(1)} km</span>}
            {s.minOrder && <span>{tr('s.c_min_order', { amount: formatMoney(s.minOrder, s.currency) })}</span>}
            {s.freeDeliveryAbove && <span>{tr('s.c_free_over', { amount: formatMoney(s.freeDeliveryAbove, s.currency) })}</span>}
          </div>
          {!s.deliverable && s.reason && <p className="small gr-note">{s.reason}</p>}
          {unavailable && (
            <div className="gr-callout" role="status">
              <span>{tr('s.this_store_is_currently_unavailable')}</span>
              <div className="row">
                {status === 'authenticated' && (s.alertSet ? <span className="small muted">{tr('s.we_ll_notify_you')}</span> : <button type="button" className="btn btn--sm btn--primary" onClick={() => notify.mutate()} disabled={notify.isPending}>{tr('s.notify_me')}</button>)}
                <Link to="/groceries" className="btn btn--sm btn--outline">{tr('s.view_other_stores')}</Link>
              </div>
            </div>
          )}
          {s.status.state === 'closed' && <p className="small gr-note">{tr('s.c_closed_schedule', { detail: s.status.detail })}</p>}
        </div>
      </section>

      <div className="gr-modes" aria-label={tr('s.delivery_options')}>
        {s.deliveryOptions.map((o) => (
          <div key={o.mode} className={`gr-mode${o.available ? '' : ' gr-mode--off'}`}>
            <strong>{o.label}</strong>
            <span className="small">{o.available ? `${o.summary}${o.fee ? ` · ${Number(o.fee) ? formatMoney(o.fee) : 'free'}` : ''}` : o.reason}</span>
          </div>
        ))}
      </div>

      {s.offers.length > 0 && (
        <div className="gr-offers">
          {s.offers.map((o) => <div key={o.id} className="gr-offer"><Icon name="tag" size={18} /><span><strong>{o.title}</strong><span className="small muted">{o.description}</span></span></div>)}
        </div>
      )}

      <div className="gr-search__field gr-search__field--store" role="search">
        <Icon name="search" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr('s.c_search_name', { name: s.name })} aria-label={tr('s.c_search_in', { name: s.name })} />
      </div>

      <div className="gr-catbar">
        <button type="button" className="chip" aria-pressed={!cat} onClick={() => setCat('')}>{tr('s.c_all_n', { n: s.productCount })}</button>
        {s.categories.map((c) => <button key={c.slug} type="button" className="chip" aria-pressed={cat === c.slug} onClick={() => setCat(cat === c.slug ? '' : c.slug)}>{c.name} ({c.count})</button>)}
        <label className="gr-select">
          <span className="sr-only">{tr('s.sort')}</span>
          <select value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="popular">{tr('hp.popular')}</option><option value="price_low">{tr('s.price_low_to_high')}</option><option value="price_high">{tr('s.price_high_to_low')}</option><option value="new">{tr('s.new')}</option>
          </select>
        </label>
      </div>

      {!cat && !debounced && s.popular.length > 0 && (
        <Section title={tr('s.popular_here')} subtitle={tr('s.most_ordered_from_this_store')}><Rail items={s.popular} showStore={false} /></Section>
      )}

      {products.isError ? <ErrorState error={products.error} onRetry={() => products.refetch()} /> : !products.data ? (
        <div className="gr-grid">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} height={250} radius={18} />)}</div>
      ) : products.data.results.length === 0 ? (
        <EmptyState icon="grocery" title={debounced ? tr('s.c_no_matching') : tr('s.c_nothing_yet')} message={debounced ? tr('s.c_try_another') : tr('s.c_no_cat_products')} />
      ) : (
        <Section title={cat ? s.categories.find((c) => c.slug === cat)?.name ?? tr('s.c_products') : tr('s.c_all_products')} subtitle={tr('s.c_n_products_from', { n: products.data.count, name: s.name })}>
          <div className="gr-grid">{products.data.results.map((l) => <ProductCard key={l.id} l={l} showStore={false} />)}</div>
        </Section>
      )}

      <section className="gr-about card card--pad">
        <h2 className="gr-h3">{tr('s.c_about', { name: s.name })}</h2>
        {s.about && <p className="small">{s.about}</p>}
        <p className="small muted"><Icon name="pin" size={14} /> {s.address}{' · '}{s.verified ? tr('s.c_verified') : tr('s.c_verification_pending')}</p>
        {s.hours.length > 0 && (
          <div className="gr-hours">
            {s.hours.map((h, i) => <span key={i} className="small"><strong>{h.day}</strong> {h.opens} – {h.closes}</span>)}
          </div>
        )}
        {s.freshnessNote && <p className="small">{s.freshnessNote}</p>}
        {s.policies && <p className="small muted">{s.policies}</p>}
        {s.reviews.length > 0 && (
          <div className="stack" style={{ gap: 6 }}>
            <h3 className="gr-h3">{tr('s.what_customers_say')}</h3>
            {s.reviews.map((r, i) => <p key={i} className="small"><Icon name="star" size={12} /> {r.rating} · “{r.comment}” — {r.author}</p>)}
          </div>
        )}
        <Link to="/help" className="small">{tr('s.help_with_an_order_from_this_store')}</Link>
      </section>
      <BasketBar />
    </div>
  );
}

