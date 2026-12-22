import { tr } from '../i18n';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type SavedTraveller, type TravelPreferences } from '@click/api';
import { Button, EmptyState, Icon, Skeleton, useToast } from '../components/ui';
import { useThemeOverride } from '../components/layout/AppShell';
import { fmtDate, modeOf, searchQs } from '../features/travel/parts';
import { api } from '../lib/api';
import { formatMoney } from '../lib/format';

const BERTH = [['', 'No preference'], ['LB', 'Lower'], ['MB', 'Middle'], ['UB', 'Upper'], ['SL', 'Side lower'], ['SU', 'Side upper']];
const blank = { name: '', age: 30, gender: 'female' as SavedTraveller['gender'], berthPreference: '' };

/** Saved travellers (name, age, gender, berth preference only), travel preferences used as search defaults, saved
 *  routes and fare alerts. All stored on the customer's Click. account. */
export function TravelMePage() {
  useThemeOverride('travel');
  const qc = useQueryClient();
  const toast = useToast();
  const tq = useQuery({ queryKey: ['travel', 'travellers'], queryFn: () => api.travel.travellers() });
  const pq = useQuery({ queryKey: ['travel', 'prefs'], queryFn: () => api.travel.preferences() });
  const aq = useQuery({ queryKey: ['travel', 'alerts'], queryFn: () => api.travel.alerts() });
  const rq = useQuery({ queryKey: ['travel', 'routes'], queryFn: () => api.travel.routes() });
  const [form, setForm] = useState<typeof blank & { id?: string }>(blank);
  const [err, setErr] = useState('');
  const fail = (e: unknown) => toast(e instanceof ApiError ? e.message : tr('s.p_couldnt_save'), 'error');
  const saveT = useMutation({
    mutationFn: () => (form.id ? api.travel.updateTraveller(form.id, form) : api.travel.addTraveller(form)),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['travel', 'travellers'] }); setForm(blank); toast(tr('s.p_traveller_saved')); }, onError: fail,
  });
  const delT = useMutation({ mutationFn: (id: string) => api.travel.removeTraveller(id), onSuccess: () => qc.invalidateQueries({ queryKey: ['travel', 'travellers'] }), onError: fail });
  const savePrefs = useMutation({ mutationFn: (p: Partial<TravelPreferences>) => api.travel.savePreferences(p), onSuccess: (p) => { qc.setQueryData(['travel', 'prefs'], p); toast(tr('s.p_preferences_saved')); }, onError: fail });
  const delA = useMutation({ mutationFn: (id: string) => api.travel.removeAlert(id), onSuccess: () => qc.invalidateQueries({ queryKey: ['travel', 'alerts'] }), onError: fail });
  const delR = useMutation({ mutationFn: (id: string) => api.customer.wishlist.remove(id), onSuccess: () => qc.invalidateQueries({ queryKey: ['travel'] }), onError: fail });
  const p = pq.data;
  const toggleBus = (v: string) => p && savePrefs.mutate({ busTypes: p.busTypes.includes(v) ? p.busTypes.filter((x) => x !== v) : [...p.busTypes, v] });

  return (
    <div className="tv-page" data-theme="travel">
      <Link to="/travel" className="tv-backlink"><Icon name="back" size={18} /> {tr('s.travel')}</Link>
      <h1 className="tv-title">{tr('s.my_travel')}</h1>

      <section className="tv-sec" aria-labelledby="tv-trav">
        <h2 className="tv-h2" id="tv-trav">{tr('s.saved_travellers')}</h2>
        <p className="small tv-muted">{tr('s.only_what_bookings_need_no_id_number')}</p>
        {!tq.data ? <Skeleton height={60} /> : tq.data.results.length === 0 ? <p className="tv-muted small">{tr('s.no_saved_travellers_yet')}</p> : (
          <ul className="tv-mylist">{tq.data.results.map((t) => (
            <li key={t.id} className="tv-myrow"><Icon name="user" size={18} /><span><strong>{t.name}</strong><span className="small tv-muted">{t.age} · {t.gender}{t.berthPreference ? ` · prefers ${BERTH.find(([v]) => v === t.berthPreference)?.[1]}` : ''}</span></span>
              <span className="tv-myrow__end"><button type="button" className="tv-link small" onClick={() => setForm({ ...t })}>{tr('common.edit')}</button>
                <button type="button" className="tv-link small" onClick={() => delT.mutate(t.id)}>{tr('s.remove')}</button></span></li>
          ))}</ul>
        )}
        <form className="tv-form tv-form--inline" onSubmit={(e) => { e.preventDefault(); if (!/^[A-Za-z][A-Za-z .'-]{1,79}$/.test(form.name.trim())) return setErr(tr('s.p_enter_a_name_letters_only')); setErr(''); saveT.mutate(); }}>
          <h3 className="tv-h3">{form.id ? tr('s.p_edit_traveller') : tr('s.p_add_passenger')}</h3>
          <label className="tv-field"><span className="tv-field__label">{tr('s.name')}</span><input className="tv-field__input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <div className="tv-row3">
            <label className="tv-field"><span className="tv-field__label">{tr('s.age')}</span><input className="tv-field__input" inputMode="numeric" value={form.age || ''} onChange={(e) => setForm({ ...form, age: Number(e.target.value.replace(/\D/g, '')) || 0 })} /></label>
            <label className="tv-field"><span className="tv-field__label">{tr('s.gender')}</span><select className="tv-field__input" value={form.gender} onChange={(e) => setForm({ ...form, gender: e.target.value as SavedTraveller['gender'] })}><option value="female">{tr('s.female')}</option><option value="male">{tr('s.male')}</option><option value="other">{tr('s.other')}</option></select></label>
            <label className="tv-field"><span className="tv-field__label">{tr('s.berth')}</span><select className="tv-field__input" value={form.berthPreference} onChange={(e) => setForm({ ...form, berthPreference: e.target.value })}>{BERTH.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          </div>
          {err && <p className="tv-error small">{err}</p>}
          <div className="tv-row2"><Button type="submit" loading={saveT.isPending}>{form.id ? tr('s.p_save_changes') : tr('s.p_add_passenger')}</Button>{form.id && <Button variant="secondary" onClick={() => setForm(blank)}>{tr('common.cancel')}</Button>}</div>
        </form>
      </section>

      <section className="tv-sec" aria-labelledby="tv-prefs">
        <h2 className="tv-h2" id="tv-prefs">{tr('s.travel_preferences')}</h2>
        <p className="small tv-muted">{tr('s.used_to_pre_select_filters_they_neve')}</p>
        {!p ? <Skeleton height={120} /> : (
          <div className="tv-prefs">
            <fieldset className="tv-fgroup"><legend>{tr('s.bus')}</legend>{[['sleeper', tr('s.p_sleeper')], ['seater', tr('s.p_seater')], ['ac', 'AC']].map(([v, l]) => (
              <label key={v} className="tv-check"><input type="checkbox" checked={p.busTypes.includes(v!)} onChange={() => toggleBus(v!)} /> {l}</label>))}
              <label className="tv-mini"><span className="small">{tr('s.preferred_departure')}</span><select value={p.busDeparture} onChange={(e) => savePrefs.mutate({ busDeparture: e.target.value })}>
                {[['', tr('s.p_any_time')], ['morning', tr('s.p_morning')], ['afternoon', tr('s.p_afternoon')], ['evening', tr('s.p_evening')], ['night', tr('s.p_night')]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label></fieldset>
            <fieldset className="tv-fgroup"><legend>{tr('s.train')}</legend>
              <label className="tv-mini"><span className="small">{tr('s.class')}</span><select value={p.trainClass} onChange={(e) => savePrefs.mutate({ trainClass: e.target.value })}>
                {[['', tr('s.any')], ['SL', tr('s.p_sleeper')], ['3A', tr('s.p_ac_3_tier')], ['2A', tr('s.p_ac_2_tier')], ['1A', tr('s.p_first_ac')], ['CC', tr('s.p_chair_car')], ['EC', tr('s.p_executive')]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
              <label className="tv-mini"><span className="small">{tr('s.berth')}</span><select value={p.berth} onChange={(e) => savePrefs.mutate({ berth: e.target.value })}>{BERTH.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label></fieldset>
            <fieldset className="tv-fgroup"><legend>{tr('s.flight')}</legend>
              <label className="tv-mini"><span className="small">{tr('s.cabin')}</span><select value={p.flightCabin} onChange={(e) => savePrefs.mutate({ flightCabin: e.target.value })}>
                {[['', tr('s.any')], ['economy', tr('s.p_economy')], ['premium_economy', tr('s.p_premium_economy')], ['business', tr('s.p_business')]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
              <label className="tv-check"><input type="checkbox" checked={p.nonstop} onChange={(e) => savePrefs.mutate({ nonstop: e.target.checked })} /> {tr('s.prefer_non_stop')}</label>
              {p.airlineOptions.map((a) => <label key={a.id} className="tv-check"><input type="checkbox" checked={p.airlines.includes(a.id)}
                onChange={() => savePrefs.mutate({ airlines: p.airlines.includes(a.id) ? p.airlines.filter((x) => x !== a.id) : [...p.airlines, a.id] })} /> {a.name}</label>)}</fieldset>
          </div>
        )}
      </section>

      <section className="tv-sec" aria-labelledby="tv-alerts">
        <h2 className="tv-h2" id="tv-alerts">{tr('s.fare_alerts')}</h2>
        <p className="small tv-muted">{tr('s.we_re_check_the_lowest_fare_with_the')}</p>
        {!aq.data ? <Skeleton height={60} /> : aq.data.results.length === 0 ? <EmptyState icon="bell" title={tr('s.no_fare_alerts')} message={tr('s.open_a_search_and_tap_fare_alert')} /> : (
          <ul className="tv-mylist">{aq.data.results.map((a) => (
            <li key={a.id} className="tv-myrow"><Icon name={modeOf(a.mode).icon} size={18} />
              <Link to={`/travel/search?${searchQs({ mode: a.mode, origin: a.origin.slug, destination: a.destination.slug, date: a.date, adults: 1, children: 0, infants: 0 })}`}>
                <strong>{a.origin.name} → {a.destination.name}</strong><span className="small tv-muted">{fmtDate(a.date)} · {a.isActive ? (a.lastFare ? `lowest ${formatMoney(a.lastFare)}` : 'no fares yet') : 'date passed'}</span></Link>
              <span className="tv-myrow__end"><button type="button" className="tv-link small" onClick={() => delA.mutate(a.id)}>{tr('s.stop')}</button></span></li>
          ))}</ul>
        )}
      </section>

      <section className="tv-sec" aria-labelledby="tv-routes">
        <h2 className="tv-h2" id="tv-routes">{tr('s.my_routes')}</h2>
        {!rq.data ? <Skeleton height={40} /> : rq.data.results.length === 0 ? <p className="small tv-muted">{tr('s.save_a_route_from_its_results_page')}</p> : (
          <div className="tv-chips">{rq.data.results.map((r) => (
            <span key={r.favoriteId} className="tv-chip"><Link to={`/travel?to=${r.destination.slug}`}>{r.origin.name} → {r.destination.name}</Link>
              <button type="button" aria-label={`Remove ${r.origin.name} to ${r.destination.name}`} onClick={() => delR.mutate(r.favoriteId)}><Icon name="close" size={12} /></button></span>
          ))}</div>
        )}
      </section>
    </div>
  );
}
