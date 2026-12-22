import { useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import { AppShell } from '../../components/AppShell';
import { useCalendar, useSetCalendar } from '../../features/hotel/queries';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const addDays = (s: string, n: number) => { const d = new Date(`${s}T00:00:00`); d.setDate(d.getDate() + n); return iso(d); };
const WD = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

/** Rooms × nights: free rooms, price and closures, with bulk changes. Customers book against exactly this. */
export function CalendarPage() {
  const [start, setStart] = useState(() => iso(new Date()));
  const [days, setDays] = useState(14);
  const cal = useCalendar(start, days);
  const save = useSetCalendar();
  const toast = useToast();
  const [f, setF] = useState({ roomId: '', start: '', end: '', units: '', price: '', mode: 'price' as 'price' | 'units' | 'close' | 'open', weekdays: [] as number[] });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const data = cal.data;

  const pick = (roomId: string, date: string) => setF((x) => ({ ...x, roomId, start: x.roomId === roomId && x.start && !x.end && date > x.start ? x.start : date,
    end: x.roomId === roomId && x.start && !x.end && date > x.start ? date : '' }));
  const inRange = (roomId: string, date: string) => f.roomId === roomId && f.start && date >= f.start && date <= (f.end || f.start);

  const submit = () => {
    setErrors({});
    const body = { roomId: f.roomId, start: f.start, end: f.end || f.start, weekdays: f.weekdays.length ? f.weekdays : undefined,
      ...(f.mode === 'price' ? { price: f.price || null } : f.mode === 'units' ? { units: f.units === '' ? null : Number(f.units) }
        : { closed: f.mode === 'close' }) };
    save.mutate(body, {
      onSuccess: () => { toast('Saved. Customers see it now.'); setF((x) => ({ ...x, start: '', end: '' })); },
      onError: (e) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); },
    });
  };
  const room = data?.rooms.find((r) => r.roomId === f.roomId);

  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head"><h1>Calendar & availability</h1>
          <p className="muted small">Tap a night, or two nights for a range, to change the price, rooms for sale or close it. Rooms already booked can’t be taken away.</p></div>
        <div className="spread">
          <div className="work__actions">
            <button type="button" className="icon-btn icon-btn--sm" aria-label="Earlier" onClick={() => setStart((s) => addDays(s, -days))}><Icon name="back" size={16} /></button>
            <button type="button" className="btn btn--outline btn--sm" onClick={() => setStart(iso(new Date()))}>Today</button>
            <button type="button" className="icon-btn icon-btn--sm" aria-label="Later" onClick={() => setStart((s) => addDays(s, days))}><Icon name="right" size={16} /></button>
            <input type="date" className="field__input search-row__date" aria-label="Start date" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} />
          </div>
          <div className="seg">{[7, 14, 30].map((n) => <button key={n} type="button" className={`seg__btn ${days === n ? 'is-active' : ''}`} aria-pressed={days === n} onClick={() => setDays(n)}>{n} days</button>)}</div>
        </div>

        {cal.isPending ? <Skeleton height={260} radius={20} /> : cal.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(cal.error)}</p><Button onClick={() => void cal.refetch()}>Try again</Button></div>
        ) : data!.rooms.length === 0 ? <p className="muted">Add a room type in Rooms & rates first.</p> : (
          <div className="cal-wrap" role="region" aria-label="Availability calendar" tabIndex={0}>
            <table className="cal">
              <thead>
                <tr>
                  <th scope="col" className="cal__room">Room type</th>
                  {data!.rooms[0]!.nights.map((n) => {
                    const dt = new Date(`${n.date}T00:00:00`);
                    return <th key={n.date} scope="col" className={`${n.date === data!.today ? 'is-today' : ''} ${[5, 6].includes((dt.getDay() + 6) % 7) ? 'is-weekend' : ''}`}>
                      <span>{WD[(dt.getDay() + 6) % 7]}</span><strong>{dt.getDate()}</strong></th>;
                  })}
                </tr>
                <tr className="cal__occ">
                  <th scope="row">Occupancy</th>
                  {data!.occupancy.map((o) => <td key={o.date}>{o.percent === null ? '—' : `${o.percent}%`}</td>)}
                </tr>
              </thead>
              <tbody>
                {data!.rooms.map((r) => (
                  <tr key={r.roomId}>
                    <th scope="row" className="cal__room">{r.name}<span className="small muted">{r.totalUnits} rooms</span></th>
                    {r.nights.map((n) => (
                      <td key={n.date}>
                        <button type="button" className={`cal__cell ${n.closed ? 'is-closed' : n.free === 0 ? 'is-full' : ''} ${inRange(r.roomId, n.date) ? 'is-picked' : ''}`}
                          disabled={n.date < data!.today}
                          aria-label={`${r.name}, ${n.date}: ${n.closed ? 'closed' : `${n.free} of ${n.units} free`}${n.price ? `, ${formatMoney(n.price)}` : ''}`}
                          onClick={() => pick(r.roomId, n.date)}>
                          <strong>{n.closed ? 'Closed' : `${n.free}/${n.units}`}</strong>
                          <span className={n.overridden ? 'cal__price is-set' : 'cal__price'}>{n.price ? formatMoney(n.price) : '—'}</span>
                        </button>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {f.roomId && f.start && (
          <section className="mod editor" aria-label="Change selected nights">
            <h2 className="mod__title"><Icon name="edit" size={18} />{room?.name}: {f.start}{f.end ? ` to ${f.end}` : ''}</h2>
            <div className="seg seg--wrap" role="group" aria-label="What to change">
              {([['price', 'Set price'], ['units', 'Rooms for sale'], ['close', 'Close nights'], ['open', 'Open nights']] as const).map(([k, l]) => (
                <button key={k} type="button" className={`seg__btn ${f.mode === k ? 'is-active' : ''}`} aria-pressed={f.mode === k} onClick={() => setF((x) => ({ ...x, mode: k }))}>{l}</button>
              ))}
            </div>
            <div className="editor__grid">
              <label className="field"><span className="field__label">From</span>
                <input className="field__input" type="date" min={data?.today} value={f.start} onChange={(e) => setF((x) => ({ ...x, start: e.target.value }))} /></label>
              <label className="field"><span className="field__label">To</span>
                <input className="field__input" type="date" min={f.start} value={f.end || f.start} onChange={(e) => setF((x) => ({ ...x, end: e.target.value }))} />
                {errors.end && <span className="field__error">{errors.end}</span>}</label>
              {f.mode === 'price' && (
                <label className="field"><span className="field__label">Nightly price (₹), empty = standard rate</span>
                  <input className="field__input" inputMode="decimal" value={f.price} onChange={(e) => setF((x) => ({ ...x, price: e.target.value }))} />
                  {errors.price && <span className="field__error">{errors.price}</span>}</label>
              )}
              {f.mode === 'units' && (
                <label className="field"><span className="field__label">Rooms for sale, empty = all {room?.totalUnits}</span>
                  <input className="field__input" inputMode="numeric" value={f.units} onChange={(e) => setF((x) => ({ ...x, units: e.target.value }))} />
                  {errors.units && <span className="field__error">{errors.units}</span>}</label>
              )}
            </div>
            <fieldset className="field"><legend className="field__label">Only on (optional)</legend>
              <div className="seg seg--wrap">{WD.map((w, i) => (
                <button key={w} type="button" className={`seg__btn ${f.weekdays.includes(i) ? 'is-active' : ''}`} aria-pressed={f.weekdays.includes(i)}
                  onClick={() => setF((x) => ({ ...x, weekdays: x.weekdays.includes(i) ? x.weekdays.filter((y) => y !== i) : [...x.weekdays, i] }))}>{w}</button>
              ))}</div></fieldset>
            <p className="small muted">{f.mode === 'close' ? 'Closing stops new bookings; guests already booked keep their rooms.' : 'Bookings already made keep the price they were booked at.'}</p>
            <div className="dialog__actions">
              <button type="button" className="btn btn--ghost" onClick={() => setF((x) => ({ ...x, start: '', end: '' }))}>Cancel</button>
              <Button loading={save.isPending} onClick={submit}>Save</Button>
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}
