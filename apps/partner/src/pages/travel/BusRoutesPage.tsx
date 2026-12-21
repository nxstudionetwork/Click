import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { BusFareClass, BusService, BusServiceEdit, BusServices } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { api } from '../../lib/api';
import { apiMessage } from '../../lib/format';

/**
 * Bus operators (owner only): their routes as customers see them, which days each runs, whether it's on sale, how far
 * ahead it can be booked, and the fare for each seat class. Tickets already sold keep their price. A day with booked
 * passengers can't be removed until that run is cancelled (which refunds them), so the server refuses with a reason.
 */
const KEY = ['partner', 'bus', 'services'];
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function useUpdate() {
  const qc = useQueryClient();
  const toast = useToast();
  const patch = (s: BusService) => {
    qc.setQueryData<BusServices>(KEY, (d) => (d ? { ...d, services: d.services.map((x) => (x.id === s.id ? s : x)) } : d));
    void qc.invalidateQueries({ queryKey: ['partner', 'home'] });
  };
  const service = useMutation({
    mutationFn: ({ id, body }: { id: string; body: BusServiceEdit }) => api.bus.updateService(id, body),
    onSuccess: (s) => { patch(s); toast('Saved'); },
    onError: (e) => toast(apiMessage(e), 'error'),
  });
  const fare = useMutation({
    mutationFn: ({ id, code, baseFare }: { id: string; code: string; baseFare: string }) => api.bus.setFare(id, code, baseFare),
    onSuccess: (s) => { patch(s); toast('Fare saved. New bookings use it.'); },
    onError: (e) => toast(apiMessage(e), 'error'),
  });
  return { service, fare };
}

function FareRow({ service, fc }: { service: BusService; fc: BusFareClass }) {
  const { fare } = useUpdate();
  const [v, setV] = useState(fc.baseFare);
  const n = Number(v);
  const valid = v !== '' && Number.isFinite(n) && n >= 50 && n <= 20000;
  const changed = valid && n.toFixed(2) !== fc.baseFare;
  return (
    <form className="qline" onSubmit={(e) => { e.preventDefault(); if (changed) fare.mutate({ id: service.id, code: fc.code, baseFare: n.toFixed(2) }); }}>
      <div><p className="mitem__name">{fc.name}</p><p className="small muted">{fc.capacity} seats · {fc.taxPercent}% tax added</p></div>
      <label className="field field--inline"><span className="field__label">Base fare (₹)</span>
        <input className="field__input" inputMode="decimal" value={v} aria-invalid={!valid} onChange={(e) => setV(e.target.value.replace(/[^\d.]/g, ''))} /></label>
      <Button size="sm" type="submit" disabled={!changed || fare.isPending}>{fare.isPending ? 'Saving…' : 'Save fare'}</Button>
    </form>
  );
}

function ServiceCard({ s }: { s: BusService }) {
  const { service } = useUpdate();
  const [days, setDays] = useState<number[]>(s.runningDays);
  const [window_, setWindow] = useState(String(s.bookingWindowDays));
  const daysChanged = days.slice().sort().join() !== s.runningDays.slice().sort().join();
  const w = Number(window_);
  const windowOk = Number.isInteger(w) && w >= 1 && w <= 120;
  return (
    <section className="mod" aria-labelledby={`bus-${s.id}`}>
      <div className="spread">
        <div>
          <h2 id={`bus-${s.id}`} className="mod__title">{s.route}</h2>
          <p className="small muted">{s.number}{s.name ? ` · ${s.name}` : ''} · {s.departs ?? '—'} → {s.arrives ?? '—'}{s.busType ? ` · ${s.busType}` : ''}{s.ac ? ' · AC' : ''}</p>
        </div>
        <label className="switch"><input type="checkbox" role="switch" aria-label={`Sell tickets for ${s.route}`} checked={s.isActive}
          disabled={service.isPending}
          onChange={(e) => { if (e.target.checked || window.confirm('Stop selling new tickets on this route? Passengers already booked keep their seats.')) service.mutate({ id: s.id, body: { isActive: e.target.checked } }); }} />
          <span className="switch__track" aria-hidden="true" /><span className="small">{s.isActive ? 'On sale' : 'Paused'}</span></label>
      </div>
      {!s.isActive && <div className="notice notice--warning"><Icon name="alert" size={18} /><span>Not on sale. Customers can’t book new seats on this route.</span></div>}
      {s.upcomingBookings > 0 && <p className="small">{s.upcomingBookings} passenger booking{s.upcomingBookings === 1 ? '' : 's'} on upcoming runs.</p>}

      <h3 className="small">Runs on</h3>
      <div className="chips" role="group" aria-label="Running days">{DAYS.map((d, i) => {
        const on = days.includes(i);
        return <button key={d} type="button" className={`chip ${on ? 'is-active' : ''}`} aria-pressed={on}
          onClick={() => setDays((x) => (on ? x.filter((y) => y !== i) : [...x, i]))}>{d}</button>;
      })}</div>
      <div className="spread">
        <label className="field field--inline"><span className="field__label">Bookable up to (days ahead)</span>
          <input className="field__input" inputMode="numeric" value={window_} aria-invalid={!windowOk} onChange={(e) => setWindow(e.target.value.replace(/\D/g, ''))} /></label>
        <Button size="sm" disabled={(!daysChanged && w === s.bookingWindowDays) || !days.length || !windowOk || service.isPending}
          onClick={() => service.mutate({ id: s.id, body: { ...(daysChanged ? { runningDays: days.slice().sort() } : {}), bookingWindowDays: w } },
            { onError: () => setDays(s.runningDays) })}>
          {service.isPending ? 'Saving…' : 'Save timetable'}</Button>
      </div>
      {!days.length && <p className="small" role="alert">Pick at least one day, or switch the route off instead.</p>}

      <h3 className="small">Fares</h3>
      <div className="qlines">{s.classes.map((fc) => <FareRow key={fc.code} service={s} fc={fc} />)}</div>

      <details>
        <summary className="small">Stops ({s.stops.length})</summary>
        <ol className="small muted">{s.stops.map((x) => (
          <li key={x.seq}>{x.place} · {x.arrive ?? x.depart ?? ''}{x.boarding ? ' · pick-up' : ''}{x.dropping ? ' · drop' : ''}</li>))}</ol>
      </details>
    </section>
  );
}

export function BusRoutesPage() {
  const q = useQuery({ queryKey: KEY, queryFn: () => api.bus.services(), retry: false });
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Routes and fares</h1>
          <p className="muted small">{q.data ? `${q.data.operator}. ${q.data.note}` : 'Your routes, running days and seat fares.'}</p></div>
        {q.isPending ? <Skeleton height={260} radius={20} /> : q.isError ? (
          <Empty icon="bus" title="Routes aren’t connected yet." message={apiMessage(q.error)} />
        ) : q.data.services.length === 0 ? (
          <Empty icon="bus" title="No routes yet." message="Click adds a route after verifying its permit. Contact Click support to add one." />
        ) : (
          <>
            <div className="notice notice--info"><Icon name="shield" size={18} />
              <span>To add a new route or change stops, contact Click support with the route permit. Fares and days you can change here.</span></div>
            {q.data.services.map((s) => <ServiceCard key={s.id} s={s} />)}
          </>
        )}
      </div>
    </AppShell>
  );
}
