import { tr } from '../i18n';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import { ApiError } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { Button, EmptyState, Icon, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { api } from '../lib/api';
import { useDeliveryLocation } from '../location/LocationProvider';

/** "Can't find your service?" — the request is stored for Click's team to review; nothing is promised or auto-booked. */
export function ServiceRequestPage() {
  useThemeOverride('services');
  const [sp] = useSearchParams();
  const { status } = useAuth();
  const toast = useToast();
  const { addresses, selected } = useDeliveryLocation();
  const [text, setText] = useState(sp.get('text') ?? '');
  const [addressId, setAddressId] = useState<string>(selected?.id ?? '');
  const [time, setTime] = useState('');
  const [touched, setTouched] = useState(false);
  useEffect(() => { if (!touched && !addressId && selected) setAddressId(selected.id); }, [selected, addressId, touched]);
  const m = useMutation({
    mutationFn: () => api.services.need({ text: text.trim(), addressId: addressId || null, preferredTime: time.trim() }),
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_send'), 'error'),
  });

  if (m.isSuccess) {
    return (
      <div className="sv-page" data-theme="services">
        <EmptyState icon="check" title={tr('s.request_received')} message={tr('s.click_s_team_reviews_every_request_w')}
          action={<Link to="/services" className="btn btn--primary">{tr('s.back_to_services')}</Link>} />
      </div>
    );
  }
  return (
    <div className="sv-page" data-theme="services">
      <Link to="/services" className="sv-back"><Icon name="back" size={18} /> {tr('s.services')}</Link>
      <h1 className="sv-title">{tr('s.tell_click_what_you_need')}</h1>
      <p className="sv-muted">{tr('s.can_t_find_your_service_describe_it')}</p>
      {status !== 'authenticated' ? <p><Link to="/login">{tr('common.signIn')}</Link> to send a request.</p> : (
        <form className="sv-form" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
          <label className="sv-field">{tr('s.what_do_you_need')}
            <textarea className="sv-textarea" rows={4} minLength={5} maxLength={600} required value={text} onChange={(e) => setText(e.target.value)}
              placeholder="e.g. Someone to fix a sliding wardrobe door and oil the hinges." />
          </label>
          <label className="sv-field">{tr('s.address')}
            <select value={addressId} onChange={(e) => { setTouched(true); setAddressId(e.target.value); }}>
              <option value="">{tr('s.no_address')}</option>
              {addresses.map((a) => <option key={a.id} value={a.id}>{a.label} · {a.line1}</option>)}
            </select>
          </label>
          <label className="sv-field">{tr('s.preferred_time_optional')}
            <input value={time} maxLength={120} onChange={(e) => setTime(e.target.value)} placeholder="e.g. Saturday morning" />
          </label>
          <Button type="submit" block loading={m.isPending} disabled={text.trim().length < 5}>{tr('s.send_request')}</Button>
        </form>
      )}
    </div>
  );
}
