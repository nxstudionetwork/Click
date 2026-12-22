import { useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { HotelRate, HotelRooms, HotelRoomType } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useHotelMutation, useHotelRooms } from '../../features/hotel/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

type Form = Record<string, string | boolean>;

function Field({ f, k, label, set, errors, type = 'text', inputMode }: { f: Form; k: string; label: string; set: (p: Form) => void;
  errors: Record<string, string>; type?: string; inputMode?: 'numeric' | 'decimal' }) {
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      <input className="field__input" type={type} inputMode={inputMode} value={String(f[k] ?? '')} onChange={(e) => set({ [k]: e.target.value })} />
      {errors[k] && <span className="field__error">{errors[k]}</span>}
    </label>
  );
}

function RoomForm({ data, room, onDone }: { data: HotelRooms; room?: HotelRoomType; onDone: () => void }) {
  const toast = useToast();
  const save = useHotelMutation((body: Form) => (room ? api.hotel.updateRoom(room.id, body) : api.hotel.createRoom(body)));
  const [f, setF] = useState<Form>(room ? { name: room.name, roomClass: room.roomClass, beds: room.beds, maxAdults: String(room.maxAdults),
    maxChildren: String(room.maxChildren), maxOccupancy: String(room.maxOccupancy), totalUnits: String(room.totalUnits), sizeSqm: String(room.sizeSqm ?? ''),
    view: room.view, description: room.description } : { roomClass: data.choices.roomClass[0]?.value ?? '', maxAdults: '2', maxChildren: '1', maxOccupancy: '3', totalUnits: '1' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (p: Form) => setF((x) => ({ ...x, ...p }));
  return (
    <form className="mod editor" noValidate onSubmit={(e) => {
      e.preventDefault(); setErrors({});
      save.mutate(f, { onSuccess: () => { toast(room ? 'Room type saved' : 'Room type added'); onDone(); },
        onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
    }}>
      <h2 className="mod__title">{room ? `Edit ${room.name}` : 'New room type'}</h2>
      <div className="editor__grid">
        <Field f={f} k="name" label="Name, e.g. Deluxe King" set={set} errors={errors} />
        <label className="field"><span className="field__label">Category</span>
          <select className="field__input" value={String(f.roomClass)} onChange={(e) => set({ roomClass: e.target.value })}>
            {data.choices.roomClass.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select></label>
        <Field f={f} k="beds" label="Beds, e.g. 1 King bed" set={set} errors={errors} />
        <Field f={f} k="totalUnits" label="Rooms of this type for sale" set={set} errors={errors} inputMode="numeric" />
        <Field f={f} k="maxAdults" label="Max adults" set={set} errors={errors} inputMode="numeric" />
        <Field f={f} k="maxChildren" label="Max children" set={set} errors={errors} inputMode="numeric" />
        <Field f={f} k="maxOccupancy" label="Max guests in total" set={set} errors={errors} inputMode="numeric" />
        <Field f={f} k="sizeSqm" label="Size (m², optional)" set={set} errors={errors} inputMode="numeric" />
        <Field f={f} k="view" label="View (optional)" set={set} errors={errors} />
      </div>
      <Field f={f} k="description" label="Short description (optional)" set={set} errors={errors} />
      <div className="dialog__actions">
        <button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
        <Button type="submit" loading={save.isPending}>{room ? 'Save' : 'Add room type'}</Button>
      </div>
    </form>
  );
}

function RateForm({ data, roomId, rate, onDone }: { data: HotelRooms; roomId: string; rate?: HotelRate; onDone: () => void }) {
  const toast = useToast();
  const save = useHotelMutation((body: Form) => (rate ? api.hotel.updateRate(rate.id, body) : api.hotel.createRate(roomId, body)));
  const [f, setF] = useState<Form>(rate ? { name: rate.name, mealPlan: rate.mealPlan, payment: rate.payment, price: rate.price, weekendPrice: rate.weekendPrice ?? '',
    extraAdultPrice: rate.extraAdultPrice, refundable: rate.refundable, freeCancelDays: String(rate.freeCancelDays ?? ''), cancelFeePercent: String(rate.cancelFeePercent),
    minNights: String(rate.minNights) } : { mealPlan: data.choices.mealPlan[0]?.value ?? 'room_only', payment: 'pay_now', refundable: true, freeCancelDays: '2', cancelFeePercent: '100', minNights: '1' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (p: Form) => setF((x) => ({ ...x, ...p }));
  return (
    <form className="editor rate-form" noValidate onSubmit={(e) => {
      e.preventDefault(); setErrors({});
      save.mutate(f, { onSuccess: () => { toast(rate ? 'Rate saved' : 'Rate added'); onDone(); },
        onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
    }}>
      <div className="editor__grid">
        <Field f={f} k="name" label="Rate name, e.g. Flexible, room only" set={set} errors={errors} />
        <label className="field"><span className="field__label">Meals</span>
          <select className="field__input" value={String(f.mealPlan)} onChange={(e) => set({ mealPlan: e.target.value })}>
            {data.choices.mealPlan.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</select></label>
        <Field f={f} k="price" label="Weekday price per night (₹)" set={set} errors={errors} inputMode="decimal" />
        <Field f={f} k="weekendPrice" label="Fri & Sat price (₹, optional)" set={set} errors={errors} inputMode="decimal" />
        <label className="field"><span className="field__label">Guests pay</span>
          <select className="field__input" value={String(f.payment)} onChange={(e) => set({ payment: e.target.value })}>
            {data.choices.payment.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</select></label>
        <Field f={f} k="minNights" label="Minimum nights" set={set} errors={errors} inputMode="numeric" />
      </div>
      <label className="check"><input type="checkbox" checked={!!f.refundable} onChange={(e) => set({ refundable: e.target.checked })} /> Refundable</label>
      {f.refundable && (
        <div className="editor__grid">
          <Field f={f} k="freeCancelDays" label="Free cancellation until (days before check-in)" set={set} errors={errors} inputMode="numeric" />
          <Field f={f} k="cancelFeePercent" label="Fee after that (% of total)" set={set} errors={errors} inputMode="numeric" />
        </div>
      )}
      <p className="small muted">Changes apply to new bookings. Existing bookings keep the price and policy they were booked with.</p>
      <div className="dialog__actions">
        <button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
        <Button type="submit" size="sm" loading={save.isPending}>{rate ? 'Save rate' : 'Add rate'}</Button>
      </div>
    </form>
  );
}

function RoomCard({ data, room }: { data: HotelRooms; room: HotelRoomType }) {
  const [editing, setEditing] = useState(false);
  const [rateForm, setRateForm] = useState<HotelRate | 'new' | null>(null);
  const toggle = useHotelMutation((r: HotelRate) => api.hotel.updateRate(r.id, { isActive: !r.isActive }));
  const toast = useToast();
  if (editing) return <RoomForm data={data} room={room} onDone={() => setEditing(false)} />;
  return (
    <section className="mod">
      <div className="spread">
        <div>
          <h2 className="mod__title"><Icon name="hotel" size={18} />{room.name}</h2>
          <p className="small muted">{room.roomClassLabel} · {room.beds} · up to {room.maxOccupancy} guests{room.sizeSqm ? ` · ${room.sizeSqm} m²` : ''}{room.view ? ` · ${room.view}` : ''}</p>
          <p className="small">{room.totalUnits} rooms for sale · {room.roomsListed} room numbers set up{room.isActive ? '' : ' · Hidden'}</p>
        </div>
        <Button size="sm" variant="outline" onClick={() => setEditing(true)}><Icon name="edit" size={14} /> Edit</Button>
      </div>
      <ul className="mlist">
        {room.rates.map((r) => (
          <li key={r.id} className={`mitem ${r.isActive ? '' : 'mitem--off'}`}>
            {rateForm !== null && rateForm !== 'new' && rateForm.id === r.id ? <RateForm data={data} roomId={room.id} rate={r} onDone={() => setRateForm(null)} /> : (
              <>
                <div className="mitem__main"><div className="mitem__text">
                  <p className="mitem__name">{r.name} <span className="small muted">{r.mealPlanLabel}</span></p>
                  <p className="small muted">{formatMoney(r.price)}{r.weekendPrice ? ` · Fri–Sat ${formatMoney(r.weekendPrice)}` : ''} · {r.paymentLabel} · {r.policy}{r.minNights > 1 ? ` · min ${r.minNights} nights` : ''}</p>
                </div></div>
                <div className="mitem__actions">
                  <label className="switch"><input type="checkbox" role="switch" aria-label={`${r.name} bookable`} checked={r.isActive}
                    onChange={() => toggle.mutate(r, { onError: (e) => toast(apiMessage(e), 'error') })} /><span className="switch__track" aria-hidden="true" />
                    <span className="switch__text small">{r.isActive ? 'Bookable' : 'Off'}</span></label>
                  <button type="button" className="icon-btn icon-btn--sm" aria-label={`Edit ${r.name}`} onClick={() => setRateForm(r)}><Icon name="edit" size={14} /></button>
                </div>
              </>
            )}
          </li>
        ))}
      </ul>
      {rateForm === 'new' ? <RateForm data={data} roomId={room.id} onDone={() => setRateForm(null)} />
        : <button type="button" className="btn btn--ghost btn--sm mcat__add" onClick={() => setRateForm('new')}><Icon name="plus" size={14} /> Add a rate</button>}
    </section>
  );
}

/** Room types (what guests book) and their rate plans (price, meals, payment, cancellation). */
export function RoomsPage() {
  const q = useHotelRooms();
  const [adding, setAdding] = useState(false);
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread">
          <div><h1>Rooms & rates</h1><p className="muted small">What guests can book on Click, at which price and with which cancellation policy.</p></div>
          {!adding && q.data && <Button size="sm" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> Room type</Button>}
        </div>
        {q.isPending ? <Skeleton height={200} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : (
          <>
            <p className="small muted">Check-in {q.data.property.checkInTime} · Check-out {q.data.property.checkOutTime}{q.data.property.isListed ? '' : ' · Not listed yet: Click lists you after verification'}</p>
            {adding && <RoomForm data={q.data} onDone={() => setAdding(false)} />}
            {q.data.roomTypes.length === 0 ? <Empty icon="hotel" title="No room types yet." message="Add your first room type and a rate so guests can book." />
              : q.data.roomTypes.map((r) => <RoomCard key={r.id} data={q.data} room={r} />)}
          </>
        )}
      </div>
    </AppShell>
  );
}
