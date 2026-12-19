import { useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { EventsPackage, EventsPackageInput, EventsProfile, EventsProfileEdit } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { api } from '../../lib/api';
import { apiMessage } from '../../lib/format';

/**
 * Click. Events partner tools (planners, decorators, photographers, entertainers, makeup artists, caterers, event staff
 * and venues): what customers see and book — profile & services, packages & prices, available dates, portfolio.
 * Quote requests and bookings themselves are worked from Requests (/work).
 */
const KEY = ['partner', 'events', 'profile'];
const useProfile = () => useQuery({ queryKey: KEY, queryFn: () => api.events.profile() });

function useSave<T>(fn: (v: T) => Promise<unknown>, ok: string) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: (d) => { if (d && typeof d === 'object' && 'options' in d) qc.setQueryData(KEY, d); else void qc.invalidateQueries({ queryKey: KEY }); toast(ok); },
    onError: (e) => toast(apiMessage(e), 'error'),
  });
}

function Shell({ title, sub, children }: { title: string; sub: string; children: (p: EventsProfile) => React.ReactNode }) {
  const q = useProfile();
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>{title}</h1><p className="muted small">{sub}</p></div>
        {q.isPending ? <Skeleton height={260} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : (
          <>
            {!q.data.listed && (
              <div className="notice notice--info"><Icon name="shield" size={18} />
                <span>Your Events profile isn’t visible to customers yet. Add your services and at least one package — Click reviews it and lists you.</span></div>
            )}
            {children(q.data)}
          </>
        )}
      </div>
    </AppShell>
  );
}

// --- Packages ----------------------------------------------------------------------------------------------------

const blank = (): EventsPackageInput => ({ name: '', description: '', includes: [], basis: 'fixed', price: '', minGuests: 1, maxGuests: 100, durationHours: '4', terms: '', services: [] });

function PackageForm({ initial, profile, onDone }: { initial: EventsPackageInput & { id?: string }; profile: EventsProfile; onDone: () => void }) {
  const [v, setV] = useState(initial);
  const [includes, setIncludes] = useState((initial.includes ?? []).join('\n'));
  const save = useSave((b: EventsPackageInput) => (initial.id ? api.events.updatePackage(initial.id, b) : api.events.addPackage(b)), initial.id ? 'Package saved' : 'Package added');
  const set = <K extends keyof EventsPackageInput>(k: K, x: EventsPackageInput[K]) => setV((o) => ({ ...o, [k]: x }));
  const mine = profile.options.services.filter((s) => profile.selectedServices.includes(s.slug));
  return (
    <form className="mod editor" onSubmit={(e) => {
      e.preventDefault();
      save.mutate({ ...v, includes: includes.split('\n').map((x) => x.trim()).filter(Boolean) }, { onSuccess: onDone });
    }}>
      <h2 className="mod__title"><Icon name="tag" size={18} />{initial.id ? 'Edit package' : 'New package'}</h2>
      <label className="field"><span className="field__label">Package name</span>
        <input className="field__input" required maxLength={100} value={v.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. Birthday décor — Classic" /></label>
      <label className="field"><span className="field__label">Short description</span>
        <input className="field__input" maxLength={300} value={v.description} onChange={(e) => set('description', e.target.value)} /></label>
      <div className="form-row">
        <label className="field"><span className="field__label">Price (₹)</span>
          <input className="field__input" required inputMode="decimal" value={v.price} onChange={(e) => set('price', e.target.value.replace(/[^\d.]/g, ''))} /></label>
        <label className="field"><span className="field__label">Priced</span>
          <select className="field__input" value={v.basis} onChange={(e) => set('basis', e.target.value as 'fixed' | 'per_guest')}>
            <option value="fixed">For the whole event</option><option value="per_guest">Per guest</option></select></label>
      </div>
      <div className="form-row">
        <label className="field"><span className="field__label">Min guests</span>
          <input className="field__input" type="number" min={1} value={v.minGuests} onChange={(e) => set('minGuests', Number(e.target.value))} /></label>
        <label className="field"><span className="field__label">Max guests</span>
          <input className="field__input" type="number" min={1} required value={v.maxGuests} onChange={(e) => set('maxGuests', Number(e.target.value))} /></label>
        <label className="field"><span className="field__label">Hours</span>
          <input className="field__input" inputMode="decimal" required value={v.durationHours} onChange={(e) => set('durationHours', e.target.value.replace(/[^\d.]/g, ''))} /></label>
      </div>
      <label className="field"><span className="field__label">What’s included (one per line)</span>
        <textarea className="field__input" rows={4} value={includes} onChange={(e) => setIncludes(e.target.value)} placeholder={'Balloon arch\nBackdrop with name\nSetup and removal'} /></label>
      {mine.length > 0 && (
        <fieldset className="field"><legend className="field__label">Services in this package</legend>
          <div className="chips">{mine.map((s) => {
            const on = (v.services ?? []).includes(s.slug);
            return <button key={s.slug} type="button" className={`chip ${on ? 'is-active' : ''}`} aria-pressed={on}
              onClick={() => set('services', on ? (v.services ?? []).filter((x) => x !== s.slug) : [...(v.services ?? []), s.slug])}>{s.name}</button>;
          })}</div></fieldset>
      )}
      <label className="field"><span className="field__label">Terms (optional)</span>
        <textarea className="field__input" rows={2} maxLength={3000} value={v.terms} onChange={(e) => set('terms', e.target.value)} /></label>
      <div className="dialog__actions">
        <Button type="button" variant="ghost" size="sm" onClick={onDone}>Cancel</Button>
        <Button type="submit" size="sm" loading={save.isPending}>{initial.id ? 'Save package' : 'Add package'}</Button>
      </div>
    </form>
  );
}

const toInput = (p: EventsPackage): EventsPackageInput & { id: string } => ({
  id: p.id, name: p.name, description: p.description, includes: p.includes, basis: p.basis, price: p.price, minGuests: p.minGuests,
  maxGuests: p.maxGuests, durationHours: String(p.durationHours), terms: p.terms, services: p.services.map((s) => s.slug),
});

export function EventsPackagesPage() {
  const [editing, setEditing] = useState<(EventsPackageInput & { id?: string }) | null>(null);
  const toggle = useSave(({ id, on }: { id: string; on: boolean }) => api.events.updatePackage(id, { isActive: on }), 'Saved');
  const remove = useSave((id: string) => api.events.removePackage(id), 'Removed');
  return (
    <Shell title="Packages & prices" sub="What customers can book you for. Prices change on Click as soon as you save.">
      {(p) => (
        <>
          {editing ? <PackageForm initial={editing} profile={p} onDone={() => setEditing(null)} /> : (
            <div className="work__actions"><Button size="sm" onClick={() => setEditing(blank())}><Icon name="plus" size={16} /> Add package</Button></div>
          )}
          {p.packages.length === 0 ? <Empty icon="tag" title="No packages yet." message="Customers book packages. Add your first one with what’s included and a price." /> : (
            <ul className="mlist">{p.packages.map((x) => (
              <li key={x.id} className="mitem">
                <div className="mitem__main"><div className="mitem__text">
                  <p className="mitem__name">{x.name} {!x.isActive && <span className="tag">Off</span>}</p>
                  <p className="small muted">{x.priceLabel} · {x.minGuests}–{x.maxGuests} guests · {x.durationHours} h{x.includes.length ? ` · ${x.includes.slice(0, 3).join(', ')}` : ''}</p>
                </div></div>
                <div className="work__actions">
                  <label className="switch"><input type="checkbox" role="switch" aria-label={`Offer ${x.name}`} checked={x.isActive} onChange={(e) => toggle.mutate({ id: x.id, on: e.target.checked })} />
                    <span className="switch__track" aria-hidden="true" /></label>
                  <Button size="sm" variant="ghost" onClick={() => setEditing(toInput(x))}>Edit</Button>
                  <Button size="sm" variant="ghost" onClick={() => { if (window.confirm(`Remove “${x.name}”? A package with bookings is switched off instead.`)) remove.mutate(x.id); }}>Remove</Button>
                </div>
              </li>))}</ul>
          )}
        </>
      )}
    </Shell>
  );
}

// --- Profile & services ------------------------------------------------------------------------------------------

function ProfileForm({ p }: { p: EventsProfile }) {
  const [v, setV] = useState<EventsProfileEdit>({
    tagline: p.tagline, about: p.about, experienceYears: p.experienceYears, teamSize: p.teamSize, serviceRadiusKm: p.serviceRadiusKm,
    maxEventsPerDay: p.maxEventsPerDay, minNoticeDays: p.minNoticeDays, minGuests: p.minGuests, maxGuests: p.maxGuests,
    freeCancellationDays: p.freeCancellationDays, lateCancellationFeePercent: p.lateCancellationFeePercent,
    services: p.selectedServices, eventTypes: p.selectedEventTypes, languages: p.languages,
  });
  const save = useSave((b: EventsProfileEdit) => api.events.saveProfile(b), 'Profile saved');
  const upload = useSave(({ kind, file }: { kind: 'logo' | 'cover'; file: File }) => api.events.uploadImage(kind, file), 'Photo updated');
  const set = <K extends keyof EventsProfileEdit>(k: K, x: EventsProfileEdit[K]) => setV((o) => ({ ...o, [k]: x }));
  const num = (x: string) => (x === '' ? null : Number(x));
  const groups = useMemo(() => {
    const g = new Map<string, typeof p.options.services>();
    p.options.services.forEach((s) => g.set(s.group || 'Services', [...(g.get(s.group || 'Services') ?? []), s]));
    return [...g.entries()];
  }, [p.options.services]);
  const toggle = (k: 'services' | 'eventTypes', slug: string) => set(k, (v[k] ?? []).includes(slug) ? (v[k] ?? []).filter((x) => x !== slug) : [...(v[k] ?? []), slug]);
  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(v); }}>
      <section className="mod editor">
        <h2 className="mod__title"><Icon name="store" size={18} />About you</h2>
        <label className="field"><span className="field__label">Tagline</span>
          <input className="field__input" maxLength={140} value={v.tagline ?? ''} onChange={(e) => set('tagline', e.target.value)} placeholder="e.g. Elegant décor for every celebration" /></label>
        <label className="field"><span className="field__label">About</span>
          <textarea className="field__input" rows={4} maxLength={3000} value={v.about ?? ''} onChange={(e) => set('about', e.target.value)} /></label>
        <div className="form-row">
          <label className="field"><span className="field__label">Years of experience</span>
            <input className="field__input" type="number" min={0} max={80} value={v.experienceYears ?? ''} onChange={(e) => set('experienceYears', num(e.target.value))} /></label>
          <label className="field"><span className="field__label">Team size</span>
            <input className="field__input" type="number" min={1} value={v.teamSize ?? ''} onChange={(e) => set('teamSize', num(e.target.value))} /></label>
        </div>
        <div className="work__actions">
          {(['logo', 'cover'] as const).map((k) => (
            <label key={k} className="btn btn--outline btn--sm"><Icon name="camera" size={16} /> {k === 'logo' ? 'Change logo' : 'Change cover photo'}
              <input type="file" accept="image/jpeg,image/png,image/webp" className="visually-hidden"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate({ kind: k, file: f }); e.target.value = ''; }} /></label>
          ))}
        </div>
      </section>
      <section className="mod editor">
        <h2 className="mod__title"><Icon name="sparkle" size={18} />Services you offer</h2>
        {groups.map(([g, list]) => (
          <fieldset key={g} className="field"><legend className="field__label">{g.charAt(0).toUpperCase() + g.slice(1)}</legend>
            <div className="chips">{list.map((s) => {
              const on = (v.services ?? []).includes(s.slug);
              return <button key={s.slug} type="button" className={`chip ${on ? 'is-active' : ''}`} aria-pressed={on} onClick={() => toggle('services', s.slug)}>{s.name}</button>;
            })}</div></fieldset>
        ))}
        <fieldset className="field"><legend className="field__label">Occasions</legend>
          <div className="chips">{p.options.eventTypes.map((t) => {
            const on = (v.eventTypes ?? []).includes(t.slug);
            return <button key={t.slug} type="button" className={`chip ${on ? 'is-active' : ''}`} aria-pressed={on} onClick={() => toggle('eventTypes', t.slug)}>{t.name}</button>;
          })}</div></fieldset>
      </section>
      <section className="mod editor">
        <h2 className="mod__title"><Icon name="clock" size={18} />Bookings & cancellations</h2>
        <div className="form-row">
          <label className="field"><span className="field__label">Travel up to (km)</span>
            <input className="field__input" type="number" min={1} max={500} value={v.serviceRadiusKm ?? ''} onChange={(e) => set('serviceRadiusKm', Number(e.target.value))} /></label>
          <label className="field"><span className="field__label">Events per day</span>
            <input className="field__input" type="number" min={1} max={50} value={v.maxEventsPerDay ?? ''} onChange={(e) => set('maxEventsPerDay', Number(e.target.value))} /></label>
          <label className="field"><span className="field__label">Notice needed (days)</span>
            <input className="field__input" type="number" min={0} max={365} value={v.minNoticeDays ?? ''} onChange={(e) => set('minNoticeDays', Number(e.target.value))} /></label>
        </div>
        <div className="form-row">
          <label className="field"><span className="field__label">Min guests</span>
            <input className="field__input" type="number" min={1} value={v.minGuests ?? ''} onChange={(e) => set('minGuests', num(e.target.value))} /></label>
          <label className="field"><span className="field__label">Max guests</span>
            <input className="field__input" type="number" min={1} value={v.maxGuests ?? ''} onChange={(e) => set('maxGuests', num(e.target.value))} /></label>
        </div>
        <div className="form-row">
          <label className="field"><span className="field__label">Free cancellation until (days before)</span>
            <input className="field__input" type="number" min={0} max={365} value={v.freeCancellationDays ?? ''} onChange={(e) => set('freeCancellationDays', Number(e.target.value))} /></label>
          <label className="field"><span className="field__label">Late cancellation fee (%)</span>
            <input className="field__input" type="number" min={0} max={100} value={v.lateCancellationFeePercent ?? ''} onChange={(e) => set('lateCancellationFeePercent', Number(e.target.value))} /></label>
        </div>
      </section>
      <div className="dialog__actions"><Button type="submit" loading={save.isPending}>Save profile</Button></div>
    </form>
  );
}

export function EventsProfilePage() {
  return <Shell title="Events profile" sub="How you appear to customers planning an event.">{(p) => <ProfileForm p={p} />}</Shell>;
}

// --- Available dates ---------------------------------------------------------------------------------------------

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

function Dates({ p }: { p: EventsProfile }) {
  const [blocked, setBlocked] = useState(() => new Set(p.blockedDates));
  const [offset, setOffset] = useState(0);
  const save = useSave((d: string[]) => api.events.saveDates(d), 'Dates saved');
  const today = iso(new Date());
  const first = new Date(new Date().getFullYear(), new Date().getMonth() + offset, 1);
  const days = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
  const lead = (first.getDay() + 6) % 7; // Monday first
  const cells = [...Array(lead).fill(null), ...Array.from({ length: days }, (_, i) => iso(new Date(first.getFullYear(), first.getMonth(), i + 1)))];
  const flip = (d: string) => setBlocked((s) => { const n = new Set(s); if (n.has(d)) n.delete(d); else n.add(d); return n; });
  return (
    <section className="mod editor">
      <div className="spread">
        <button type="button" className="icon-btn" aria-label="Previous month" disabled={offset === 0} onClick={() => setOffset(offset - 1)}><Icon name="back" size={18} /></button>
        <h2 className="mod__title">{first.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</h2>
        <button type="button" className="icon-btn" aria-label="Next month" disabled={offset >= 11} onClick={() => setOffset(offset + 1)}><Icon name="right" size={18} /></button>
      </div>
      <div className="evcal" role="grid" aria-label="Tap a date to mark it unavailable">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <span key={d} className="evcal__dow small muted">{d}</span>)}
        {cells.map((d, i) => d === null ? <span key={`x${i}`} /> : (
          <button key={d} type="button" className={`evcal__day ${blocked.has(d) ? 'is-blocked' : ''}`} disabled={d < today} aria-pressed={blocked.has(d)}
            aria-label={`${d}${blocked.has(d) ? ' unavailable' : ' available'}`} onClick={() => flip(d)}>{Number(d.slice(8))}</button>
        ))}
      </div>
      <p className="small muted">Crossed-out dates can’t be booked. Dates with a confirmed booking stay booked either way.</p>
      <div className="dialog__actions"><Button loading={save.isPending} onClick={() => save.mutate([...blocked].filter((d) => d >= today))}>Save dates</Button></div>
    </section>
  );
}

export function EventsDatesPage() {
  return <Shell title="Available dates" sub="Block the days you can’t take events (other bookings, holidays).">{(p) => <Dates p={p} />}</Shell>;
}

// --- Portfolio ---------------------------------------------------------------------------------------------------

export function EventsPortfolioPage() {
  const [caption, setCaption] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const add = useSave(({ file, c }: { file: File; c: string }) => api.events.addPhoto(file, c), 'Photo added');
  const remove = useSave((id: string) => api.events.removePhoto(id), 'Photo removed');
  return (
    <Shell title="Portfolio" sub="Photos of events you’ve done. Up to 60.">
      {(p) => (
        <>
          <section className="mod editor">
            <div className="search-row">
              <input className="field__input" placeholder="Caption, e.g. Sangeet stage, 300 guests" maxLength={160} value={caption} onChange={(e) => setCaption(e.target.value)} />
              <label className="btn btn--primary btn--sm"><Icon name="camera" size={16} /> {add.isPending ? 'Uploading…' : 'Add photo'}
                <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" className="visually-hidden" disabled={add.isPending}
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) add.mutate({ file: f, c: caption }, { onSuccess: () => setCaption('') }); if (fileRef.current) fileRef.current.value = ''; }} /></label>
            </div>
          </section>
          {p.portfolio.length === 0 ? <Empty icon="camera" title="No photos yet." message="Customers choose teams by their work. Add a few of your best events." /> : (
            <ul className="pf-grid">{p.portfolio.map((x) => (
              <li key={x.id} className="pf"><img src={x.thumb || x.src} alt={x.caption || 'Event photo'} loading="lazy" />
                <span className="small">{x.caption}</span>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => remove.mutate(x.id)}>Remove</button></li>))}</ul>
          )}
        </>
      )}
    </Shell>
  );
}
