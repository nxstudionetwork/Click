import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import type { StoreType } from '@click/api';
import { EmptyState, ErrorState, Skeleton } from '../components/ui';
import { OrderCard } from '../features/orders/OrderCard';
import { api } from '../lib/api';
import { useT } from '../i18n';
import type { Key } from '../i18n/en';

/** Order categories map to commerce verticals; Rides/Deliveries/Bookings join as those domains launch. */
const TABS: { id: '' | StoreType; label: Key }[] = [
  { id: '', label: 'orders.all' },
  { id: 'restaurant', label: 'cart.svc.restaurant' },
  { id: 'grocery', label: 'cart.svc.grocery' },
  { id: 'retail', label: 'cart.svc.retail' },
];

export function OrdersPage() {
  const [params, setParams] = useSearchParams();
  const t = useT();
  const type = (TABS.find((tab) => tab.id === params.get('type'))?.id ?? '') as '' | StoreType;
  const page = Math.max(1, Number(params.get('page')) || 1);
  const orders = useQuery({
    queryKey: ['customer', 'orders', 'list', type, page],
    queryFn: () => api.customer.orders.list({ type: type || undefined, page }),
  });

  return (
    <div className="stack">
      <h1>{t('orders.title')}</h1>
      <div className="tabs" role="tablist" aria-label={t('orders.type')}>
        {TABS.map((tab) => (
          <button key={tab.id || 'all'} role="tab" aria-selected={type === tab.id} onClick={() => setParams(tab.id ? { type: tab.id } : {}, { replace: true })}>{t(tab.label)}</button>
        ))}
      </div>
      {orders.isError ? (
        <ErrorState error={orders.error} onRetry={() => orders.refetch()} />
      ) : orders.isPending ? (
        Array.from({ length: 3 }, (_, i) => <Skeleton key={i} height={100} radius={16} />)
      ) : orders.data.results.length === 0 ? (
        <EmptyState icon="receipt" title={type ? t('orders.noneCat') : t('orders.none')} message={t('orders.noneHint')} action={<Link to="/explore" className="btn btn--primary">{t('orders.explore')}</Link>} />
      ) : (
        <>
          <div className="card">
            {orders.data.results.map((o, idx) => (
              <div key={o.id} style={idx ? { borderTop: '1px solid var(--c-line)' } : undefined}><OrderCard order={o} /></div>
            ))}
          </div>
          {(page > 1 || orders.data.hasNext) && (
            <div className="spread">
              <button className="btn btn--outline btn--sm" disabled={page <= 1} onClick={() => setParams({ ...(type && { type }), page: String(page - 1) })}>{t('orders.prev')}</button>
              <span className="small muted">{t('orders.page', { n: page })}</span>
              <button className="btn btn--outline btn--sm" disabled={!orders.data.hasNext} onClick={() => setParams({ ...(type && { type }), page: String(page + 1) })}>{t('orders.next')}</button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
