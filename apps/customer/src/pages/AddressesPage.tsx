import { tr } from '../i18n';
import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../auth/AuthProvider';
import { Button, ErrorState, Skeleton, useToast } from '../components/ui';
import { AddressForm } from '../features/addresses/AddressForm';
import { addressesKey, useAddresses } from '../features/addresses/useAddresses';
import { api } from '../lib/api';
import { addressLabel } from '../location/addressLabel';

export function AddressesPage() {
  const { user } = useAuth();
  const addresses = useAddresses();
  const qc = useQueryClient();
  const toast = useToast();
  // /account/addresses?new=1 (from the location selector) opens the form straight away.
  const [adding, setAdding] = useState(() => new URLSearchParams(window.location.search).get('new') === '1');
  const onError = (e: unknown) => toast(e instanceof Error ? e.message : tr('s.p_something_went_wrong'), 'error');
  const invalidate = () => qc.invalidateQueries({ queryKey: addressesKey });
  const remove = useMutation({ mutationFn: api.customer.addresses.remove, onSuccess: invalidate, onError });
  const makeDefault = useMutation({ mutationFn: (id: string) => api.customer.addresses.update(id, { isDefault: true }), onSuccess: invalidate, onError });

  return (
    <div className="stack">
      <h1>{tr('s.addresses')}</h1>

      <section className="card card--pad stack">
        <div className="spread"><h3>{tr('s.saved_addresses')}</h3>{!adding && <Button variant="ghost" size="sm" onClick={() => setAdding(true)}>+ Add</Button>}</div>
        {adding && <AddressForm defaultName={user?.fullName} onSaved={() => setAdding(false)} onCancel={() => setAdding(false)} />}
        {addresses.isError ? <ErrorState error={addresses.error} onRetry={() => addresses.refetch()} />
          : addresses.isPending ? <Skeleton height={64} />
          : addresses.data.length === 0 && !adding ? <p className="muted small">{tr('s.no_saved_addresses_yet')}</p>
          : addresses.data.map((a) => (
            <div key={a.id} className="spread" style={{ borderTop: '1px solid var(--c-line)', paddingTop: 12 }}>
              <div>
                <strong style={{ textTransform: 'capitalize' }}>{addressLabel(a.label)}</strong> {a.isDefault && <span className="badge badge--accent">{tr('s.default')}</span>}
                <div className="small">{a.recipientName} · {a.phone}</div>
                <div className="muted small">{[a.line1, a.line2, a.landmark, a.city, a.postalCode].filter(Boolean).join(', ')}</div>
              </div>
              <div className="row">
                {!a.isDefault && <Button variant="ghost" size="sm" onClick={() => makeDefault.mutate(a.id)}>{tr('s.make_default')}</Button>}
                <Button variant="ghost" size="sm" onClick={() => window.confirm(tr('s.p_delete_this_address')) && remove.mutate(a.id)}>{tr('s.delete')}</Button>
              </div>
            </div>
          ))}
      </section>
    </div>
  );
}
