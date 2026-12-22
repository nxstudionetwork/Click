import { tr } from '../i18n';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type SavedRecipient } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { Button, EmptyState, ErrorState, Icon, Sheet, Skeleton, useConfirm, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { MissionCard } from '../features/parcels/MissionCard';
import { Panel, ParcelRow, RouteGlyph, RouteLine, StatusChip, vehicleIcon, when } from '../features/parcels/parts';
import { PHONE, useParcelDraft } from '../features/parcels/useParcelDraft';
import { api } from '../lib/api';
import { LocationNote } from '../location/LocationNote';
import { useDeliveryLocation } from '../location/LocationProvider';
import { addressLabel } from '../location/addressLabel';

const recipientsKey = ['customer', 'parcels', 'recipients'] as const;

/**
 * Click. Parcel: a logistics command centre. Hero with the route idea, the Plan-a-delivery mission card (send,
 * receive, store pickup → route → package → service & vehicle → backend estimate → review & pay), then the
 * dashboard: active parcel, quick actions, tracking lookup, recent parcels, saved recipients and places, the delivery
 * services actually configured, and help for frequent senders.
 */
export function ParcelPage() {
  useThemeOverride('parcel');
  const { status } = useAuth();
  const authed = status === 'authenticated';
  const navigate = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const { point, addresses } = useDeliveryLocation();
  const d = useParcelDraft();
  const mission = useRef<HTMLDivElement>(null);
  const [trackRef, setTrackRef] = useState('');
  const [editing, setEditing] = useState<SavedRecipient | null>(null);

  const options = useQuery({ queryKey: ['parcels', 'options', point], queryFn: () => api.parcels.options(point), staleTime: 5 * 60_000 });
  const active = useQuery({ queryKey: ['customer', 'parcels', 'active'], queryFn: () => api.parcels.list('active'), enabled: authed, refetchInterval: 60_000 });
  const past = useQuery({ queryKey: ['customer', 'parcels', 'past'], queryFn: () => api.parcels.list('past'), enabled: authed });
  const recipients = useQuery({ queryKey: recipientsKey, queryFn: () => api.parcels.recipients.list(), enabled: authed });

  const goMission = () => mission.current?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });

  // Deep links: ?mode=receive, ?recipient=<id> (from Buddy), ?repeat=<parcel id>.
  useEffect(() => {
    const mode = params.get('mode');
    if (mode === 'send' || mode === 'receive' || mode === 'store_pickup') d.setMode(mode);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const rid = params.get('recipient');
    const r = rid && recipients.data?.find((x) => x.id === rid);
    if (r) { d.applyRecipient(r); params.delete('recipient'); setParams(params, { replace: true }); goMission(); }
  }, [recipients.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const startRepeat = (id: string) => api.parcels.repeat(id)
    .then((draft) => { d.loadDraft(draft); toast(tr('s.p_loaded_your_previous_parcel_check_the')); goMission(); })
    .catch(() => toast(tr('s.p_couldnt_load_that_parcel'), 'error'));
  useEffect(() => {
    const id = params.get('repeat');
    if (!id || !authed) return;
    void startRepeat(id);
    params.delete('repeat'); setParams(params, { replace: true });
  }, [authed]); // eslint-disable-line react-hooks/exhaustive-deps

  const track = useMutation({
    mutationFn: () => api.parcels.track(trackRef),
    onSuccess: (r) => navigate(`/parcels/${r.id}`),
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_look_that_up'), 'error'),
  });
  const removeRecipient = useMutation({
    mutationFn: api.parcels.recipients.remove,
    onSuccess: () => qc.invalidateQueries({ queryKey: recipientsKey }),
  });
  const saveRecipient = useMutation({
    mutationFn: (r: SavedRecipient) => api.parcels.recipients.update(r.id, { name: r.name, phone: r.phone, altPhone: r.altPhone, label: r.label, instructions: r.instructions }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: recipientsKey }); setEditing(null); toast(tr('s.p_recipient_saved')); },
    onError: (e) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_save'), 'error'),
  });

  const now = active.data?.results[0];
  const lastDone = past.data?.results.find((p) => p.status === 'delivered');
  const cov = options.data?.coverage;
  const quick = [
    { get label() { return tr('s.send'); }, icon: 'send' as const, run: () => { d.setMode('send'); goMission(); } },
    { get label() { return tr('s.k_receive'); }, icon: 'download' as const, run: () => { d.setMode('receive'); goMission(); } },
    { get label() { return tr('s.k_store_pickup'); }, icon: 'store' as const, run: () => { d.setMode('store_pickup'); goMission(); } },
    { get label() { return tr('s.schedule'); }, icon: 'clock' as const, run: () => { d.setService('scheduled'); goMission(); } },
    { get label() { return tr('s.track'); }, icon: 'locate' as const, run: () => document.getElementById('pc-track-input')?.focus() },
    { get label() { return tr('s.repeat'); }, icon: 'history' as const, run: () => (lastDone ? void startRepeat(lastDone.id) : toast(tr('s.p_your_delivered_parcels_will_appear_here'))) },
  ];

  return (
    <div className="pc-page" data-theme="parcel">
      <header className="pc-hero">
        <div className="pc-hero__text">
          <span className="pc-kicker">Click. Parcel</span>
          <h1>{tr('s.parcel')}<span>.</span></h1>
          <p>{tr('s.send_it_track_it_delivered')}</p>
          <div className="pc-hero__cta">
            <Button onClick={() => { d.setMode('send'); goMission(); }}>{tr('s.send_a_parcel')}</Button>
            {now && <Link to={`/parcels/${now.id}`} className="btn btn--outline">Track {now.number}</Link>}
          </div>
        </div>
        <div className="pc-hero__route">
          <RouteGlyph />
          <div className="pc-hero__labels"><span>{tr('s.pickup')}</span><span>{tr('s.transit')}</span><span>{tr('s.drop')}</span></div>
          <p className="small muted">PIN-verified pickup and delivery · status from your partner’s confirmed steps</p>
        </div>
      </header>

      <div className="pc-where">
        <LocationNote verb={tr('s.loc_note_yours')} />
        {cov?.checked && !cov.available && <p className="pc-note pc-note--warn" role="status"><Icon name="alert" size={14} /> {tr('s.click_parcel_doesn_t_deliver_around')}</p>}
        {cov?.checked && cov.available && <p className="pc-note"><Icon name="check" size={14} /> Click. Parcel operates in {cov.area}.</p>}
        {authed && !point && addresses.length > 0 && <p className="pc-note"><Icon name="pin" size={14} /> {tr('s.your_selected_address_has_no_map_pin_2fff')}</p>}
      </div>

      {now && (
        <Link to={`/parcels/${now.id}`} className="pc-active" aria-label={`Active parcel ${now.number}: ${now.statusLabel}`}>
          <div className="pc-active__top"><span className="pc-kicker">Active parcel · {now.number}</span><StatusChip status={now.status} label={now.statusLabel} /></div>
          <RouteLine from={now.pickup.label} to={now.drop.label} />
          <div className="pc-active__foot small">
            <span><Icon name={vehicleIcon(now.vehicle.code)} size={14} /> {now.service.name} · {now.vehicle.name}</span>
            {now.deliverBy && <span>By {when(now.deliverBy)} (estimated)</span>}
            <span className="pc-active__go">{tr('s.track')} <Icon name="right" size={14} /></span>
          </div>
        </Link>
      )}

      <div ref={mission} className="pc-mission-wrap">
        {options.isError ? <ErrorState error={options.error} onRetry={() => options.refetch()} /> : options.isPending ? <Skeleton height={420} radius={24} /> : (
          <MissionCard d={d} options={options.data} recipients={recipients.data ?? []} />
        )}
      </div>

      <nav className="pc-quick" aria-label={tr('explore.quick')}>
        {quick.map((a) => <button key={a.label} type="button" className="pc-quick__btn" onClick={a.run}><span><Icon name={a.icon} size={20} /></span>{a.label}</button>)}
      </nav>

      <div className="pc-grid">
        <Panel title={tr('s.track_a_parcel')} kicker="Tracking" id="pc-track">
          <form className="pc-trackform" onSubmit={(e) => { e.preventDefault(); if (trackRef.trim()) track.mutate(); }}>
            <label className="sr-only" htmlFor="pc-track-input">{tr('s.parcel_id')}</label>
            <input id="pc-track-input" value={trackRef} onChange={(e) => setTrackRef(e.target.value.toUpperCase())} placeholder="PCL-XXXXXXXX" maxLength={16} autoCapitalize="characters" />
            <Button type="submit" size="sm" loading={track.isPending} disabled={!authed || !trackRef.trim()}>{tr('s.track')}</Button>
          </form>
          <p className="small muted">{authed ? tr('s.p_parcels_in_your_account_someone_shared') : tr('s.p_sign_in_to_track_your_parcels')}</p>
        </Panel>

        <Panel title={tr('s.recent_parcels')} kicker="History" id="pc-recent" aside={past.data?.results.length ? <Link to="/parcels/history" className="pc-more">{tr('notif.all')}</Link> : undefined}>
          {!authed ? <p className="small muted">{tr('s.sign_in_to_see_your_parcels')}</p> : past.isPending ? <Skeleton height={120} /> : past.isError ? <ErrorState error={past.error} onRetry={() => past.refetch()} />
            : past.data.results.length === 0 ? <p className="small muted">{tr('s.no_recent_deliveries')}</p> : (
              <div className="pc-rows">
                {past.data.results.slice(0, 4).map((p) => (
                  <ParcelRow key={p.id} p={p} actions={<>
                    <Link to={`/parcels/${p.id}`} className="btn btn--ghost btn--sm">{tr('s.view')}</Link>
                    <button type="button" className="btn btn--outline btn--sm" onClick={() => void startRepeat(p.id)}>{tr('s.repeat')}</button>
                  </>} />
                ))}
              </div>
            )}
        </Panel>

        <Panel title={tr('s.saved_recipients')} kicker="People" id="pc-recips">
          {!authed ? <p className="small muted">{tr('s.sign_in_to_use_saved_recipients')}</p> : recipients.isPending ? <Skeleton height={80} />
            : (recipients.data ?? []).length === 0 ? <p className="small muted">No saved recipients. Tick “Save this recipient” when you book.</p> : (
              <ul className="pc-people">
                {recipients.data!.map((r) => (
                  <li key={r.id}>
                    <span className="pc-people__av" aria-hidden="true">{r.name.slice(0, 1)}</span>
                    <span className="pc-people__txt"><strong>{r.label || r.name}</strong><span className="small muted">{r.name} · ••••• {r.phone.replace(/\D/g, '').slice(-4)}</span></span>
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => { d.setMode('send'); d.applyRecipient(r); goMission(); }}>{tr('s.use')}</button>
                    <button type="button" className="icon-btn" aria-label={`Edit ${r.name}`} onClick={() => setEditing(r)}><Icon name="edit" size={16} /></button>
                    <button type="button" className="icon-btn" aria-label={`Remove ${r.name}`}
                      onClick={async () => { if (await confirm({ title: `Remove ${r.name}?`, confirmLabel: tr('s.remove'), danger: true })) removeRecipient.mutate(r.id); }}><Icon name="close" size={16} /></button>
                  </li>
                ))}
              </ul>
            )}
        </Panel>

        <Panel title={tr('s.saved_places')} kicker="Addresses" id="pc-places" aside={<Link to="/account/addresses" className="pc-more">{tr('s.manage')}</Link>}>
          {!authed ? <p className="small muted">{tr('s.sign_in_to_use_your_saved_addresses')}</p> : addresses.length === 0 ? <p className="small muted">{tr('s.no_saved_addresses_yet')}</p> : (
            <ul className="pc-places">
              {addresses.map((a) => {
                const spot = a.latitude && a.longitude ? { label: a.label.charAt(0).toUpperCase() + a.label.slice(1), address: [a.line1, a.line2, a.city].filter(Boolean).join(', '), lat: Number(a.latitude), lng: Number(a.longitude) } : null;
                return (
                  <li key={a.id}>
                    <Icon name={a.label === 'work' ? 'briefcase' : a.label === 'home' ? 'home' : 'pin'} size={16} />
                    <span className="pc-people__txt"><strong style={{ textTransform: 'capitalize' }}>{addressLabel(a.label)}</strong><span className="small muted">{a.line2 || a.city}</span></span>
                    {spot ? <>
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => { d.setPickup(spot); goMission(); }}>{tr('s.pickup')}</button>
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => { d.setDrop(spot); goMission(); }}>{tr('s.drop')}</button>
                    </> : <span className="small muted">{tr('s.no_map_pin')}</span>}
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>

      {options.data && options.data.services.length > 0 && (
        <Panel title={tr('s.delivery_options')} kicker="Services" id="pc-svcs">
          <div className="pc-svcgrid">
            {options.data.services.map((s) => (
              <div key={s.code} className={`pc-svccard pc-svc--${s.code}`}>
                <strong>{s.name}</strong><span className="small">{s.description}</span>
                <span className="small muted">{s.hours} · up to {s.maxDistanceKm} km{s.allowStops ? ` · up to ${s.maxStops} stops` : ''}</span>
              </div>
            ))}
            {options.data.vehicles.some((v) => Number(v.capacity.maxKg) >= 100) && (
              <div className="pc-svccard pc-svc--large"><strong>{tr('s.large_goods')}</strong>
                <span className="small">{options.data.vehicles.filter((v) => Number(v.capacity.maxKg) >= 100).map((v) => `${v.name} up to ${v.capacity.maxKg} kg`).join(' · ')}</span></div>
            )}
          </div>
        </Panel>
      )}

      <Panel title={tr('s.sending_often')} kicker="Frequent senders" id="pc-often">
        <div className="pc-often">
          <button type="button" className="pc-oftencard" onClick={() => (lastDone ? void startRepeat(lastDone.id) : toast(tr('s.p_repeat_appears_after_your_first_delivered')))}>
            <Icon name="history" size={20} /><strong>{tr('s.repeat_a_delivery')}</strong><span className="small muted">{tr('s.same_route_and_package_re_quoted')}</span></button>
          <button type="button" className="pc-oftencard" onClick={() => { d.setMode('send'); goMission(); }}>
            <Icon name="parcel" size={20} /><strong>{tr('s.multiple_drops')}</strong><span className="small muted">{tr('s.add_up_to_3_stops_on_one_trip_where')}</span></button>
          <Link to="/help/new?category=delivery&subject=Business%20%2F%20bulk%20parcel%20deliveries" className="pc-oftencard">
            <Icon name="briefcase" size={20} /><strong>{tr('s.business_amp_bulk')}</strong><span className="small muted">{tr('s.business_accounts_aren_t_available_y')}</span></Link>
        </div>
      </Panel>

      <Panel title={tr('s.need_help_with_a_parcel')} kicker="Support" id="pc-help">
        <p className="small muted">{tr('s.open_the_parcel_and_choose_get_help')}</p>
        <Link to="/help" className="btn btn--outline btn--sm">{tr('s.help_amp_support')}</Link>
      </Panel>

      <Sheet open={!!editing} onClose={() => setEditing(null)} label={tr('s.edit_recipient')}>
        {editing && (
          <form className="pc-review" onSubmit={(e) => { e.preventDefault(); if (PHONE.test(editing.phone.trim())) saveRecipient.mutate(editing); }}>
            <h2>{tr('s.edit_recipient')}</h2>
            {(['label', 'name', 'phone', 'altPhone', 'instructions'] as const).map((k) => (
              <label key={k} className="pc-field pc-field--wide"><span>{{ get label() { return tr('s.k_place_name'); }, get name() { return tr('s.name'); }, phone: tr('s.p_phone'), altPhone: tr('s.p_alternate_phone'), instructions: tr('s.p_instructions') }[k]}</span>
                <input value={editing[k] ?? ''} onChange={(e) => setEditing({ ...editing, [k]: e.target.value })} aria-invalid={k === 'phone' && !PHONE.test(editing.phone.trim())} /></label>
            ))}
            <Button type="submit" block loading={saveRecipient.isPending}>{tr('common.save')}</Button>
          </form>
        )}
      </Sheet>
      {!authed && status !== 'loading' && <EmptyState icon="parcel" title={tr('s.sign_in_to_book')} message={tr('s.you_can_plan_a_delivery_and_see_esti')} action={<Link to="/login?next=/parcels" className="btn btn--primary">{tr('common.signIn')}</Link>} />}
    </div>
  );
}
