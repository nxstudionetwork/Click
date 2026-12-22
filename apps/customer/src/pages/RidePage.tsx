import { tr } from '../i18n';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type RidePlace, type RideQuoteOption } from '@click/api';
import { formatIndianMobile, INDIA, nationalDigits } from '@click/phone-auth';
import { useAuth } from '../auth/AuthProvider';
import { useThemeOverride } from '../components/layout/AppShell';
import { Button, Icon, type IconName } from '../components/ui';
import { useAddresses } from '../features/addresses/useAddresses';
import { LocationPicker } from '../features/ride/LocationPicker';
import { RideMap } from '../features/ride/RideMap';
import { useWallet, walletKey } from '../features/wallet/useWallet';
import { useOnlineMethods } from '../features/payments/OnlinePay';
import { api } from '../lib/api';
import { formatMoney } from '../lib/format';
import { useDeliveryLocation } from '../location/LocationProvider';

const MAX_STOPS = 2;
type Target = 'pickup' | 'drop' | number;
const RIDE_ICON: Record<string, IconName> = { bike: 'bike', auto: 'auto', car: 'car' };

/** Click. Ride: map-first booking console (location → route → options → confirm). Matching and status live on /rides/:id. */
export function RidePage() {
  useThemeOverride('ride');
  const { status } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const { selected, point } = useDeliveryLocation();
  const addresses = useAddresses(status === 'authenticated');
  const wallet = useWallet();

  const [pickup, setPickup] = useState<RidePlace | null>(null);
  const [drop, setDrop] = useState<RidePlace | null>(null);
  const [stops, setStops] = useState<RidePlace[]>([]);
  const [picker, setPicker] = useState<Target | null>(null);
  const [mapPick, setMapPick] = useState<{ target: Target; point: { lat: number; lng: number } | null } | null>(null);
  const [rideType, setRideType] = useState<string | null>(null);
  const [payment, setPayment] = useState<'cash' | 'wallet' | 'online'>('cash');
  const online = useOnlineMethods();
  const [offerId, setOfferId] = useState<string | null>(null);
  const [schedule, setSchedule] = useState<string | null>(null);
  const [passenger, setPassenger] = useState<{ name: string; phone: string } | null>(null);
  const idempotencyKey = useRef(crypto.randomUUID());

  // Pickup starts at the active app location (chosen on Home) when it has coordinates; it can be changed here.
  useEffect(() => {
    if (!pickup && selected && point) setPickup({ label: selected.label[0]!.toUpperCase() + selected.label.slice(1), address: [selected.line1, selected.line2, selected.city].filter(Boolean).join(', '), lat: point.lat, lng: point.lng });
  }, [selected, point]); // eslint-disable-line react-hooks/exhaustive-deps

  // "Ride again" (from a completed ride) and Buddy hand-offs pre-fill, but never book on their own.
  const again = params.get('again');
  const againRide = useQuery({ queryKey: ['customer', 'rides', again], queryFn: () => api.customer.rides.get(again!), enabled: !!again && status === 'authenticated' });
  useEffect(() => {
    if (!againRide.data) return;
    setPickup(againRide.data.pickup); setDrop(againRide.data.drop); setStops(againRide.data.stops); setRideType(againRide.data.rideType.code);
    setParams({}, { replace: true });
  }, [againRide.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const toQuery = params.get('to');
  useEffect(() => { if (toQuery && status === 'authenticated') setPicker('drop'); }, [toQuery, status]);

  // Only stops with a chosen place count (a stop being added has no place yet).
  const validStops = useMemo(() => stops.filter((s) => s.label), [stops]);
  const trip = useMemo(() => (pickup && drop ? { pickup, drop, stops: validStops, offerId } : null), [pickup, drop, validStops, offerId]);
  const quote = useQuery({ queryKey: ['rides', 'quote', trip], queryFn: () => api.customer.rides.quote(trip!), enabled: !!trip && status === 'authenticated', staleTime: 60_000 });
  const options = quote.data?.options ?? [];
  const chosen: RideQuoteOption | undefined = options.find((o) => o.rideType.code === rideType && o.available) ?? options.find((o) => o.available);
  useEffect(() => { if (chosen && chosen.rideType.code !== rideType) setRideType(chosen.rideType.code); }, [chosen, rideType]);
  const offers = (quote.data?.offers ?? []).filter((o) => !chosen || o.rideTypes.length === 0 || o.rideTypes.includes(chosen.rideType.code));

  const book = useMutation({
    mutationFn: () => api.customer.rides.request({
      pickup: pickup!, drop: drop!, stops: validStops, rideType: chosen!.rideType.code, paymentMethod: payment, offerId,
      idempotencyKey: idempotencyKey.current, scheduledFor: schedule ? new Date(schedule).toISOString() : null,
      passengerName: passenger?.name.trim() ?? '', passengerPhone: passenger ? `+91${passenger.phone}` : '',
    }),
    onSuccess: (ride) => { qc.invalidateQueries({ queryKey: walletKey }); qc.invalidateQueries({ queryKey: ['customer', 'rides'] }); navigate(`/rides/${ride.id}`); },
    onError: (e) => { if (e instanceof ApiError && e.status !== 0) idempotencyKey.current = crypto.randomUUID(); },
  });
  const err = book.error instanceof ApiError ? book.error : book.error ? new Error(tr('s.p_couldnt_book_check_your_connection_and')) : null;

  // The spot under the centre pin, resolved to a readable address (no raw coordinates shown to customers).
  const pinned = mapPick?.point ?? null;
  const pinAddress = useQuery({
    queryKey: ['geo', 'reverse', pinned && pinned.lat.toFixed(5), pinned && pinned.lng.toFixed(5)],
    queryFn: () => api.money.geo.reverse(pinned!), enabled: !!pinned, staleTime: 10 * 60_000, placeholderData: (prev) => prev,
  });
  const pinPlace = (): RidePlace | null => pinned && {
    label: pinAddress.data?.place?.label ?? tr('s.p_pinned_spot'), address: pinAddress.data?.place?.address ?? tr('s.p_exact_spot_chosen_on_the_map'), ...pinned,
  };

  const setTarget = (t: Target, p: RidePlace) => {
    if (t === 'pickup') setPickup(p); else if (t === 'drop') setDrop(p); else setStops((s) => s.map((x, i) => (i === t ? p : x)));
    setPicker(null); setMapPick(null); book.reset();
  };
  const quick = (label: string) => (addresses.data ?? []).find((a) => a.label === label && a.latitude && a.longitude);
  const home = quick('home'), work = quick('work');
  const toPlace = (a: NonNullable<typeof home>): RidePlace => ({ label: a.label[0]!.toUpperCase() + a.label.slice(1), address: [a.line1, a.line2, a.city].filter(Boolean).join(', '), lat: Number(a.latitude), lng: Number(a.longitude) });
  const walletShort = payment === 'wallet' && chosen && wallet.data && Number(wallet.data.balance) < Number(chosen.fare.total);

  if (status === 'anonymous') {
    return (
      <div className="ride">
        <RideIntro />
        <div className="ride-signin"><Icon name="ride" size={28} /><p>{tr('s.sign_in_to_book_a_ride_with_click')}</p><Link to="/login?next=/rides" className="btn btn--primary">{tr('common.signIn')}</Link></div>
      </div>
    );
  }

  return (
    <div className="ride">
      <RideIntro />
      <div className="ride__grid">
        <div className="ride__map-wrap">
          <RideMap pickup={mapPick ? null : pickup} drop={mapPick ? null : drop} stops={mapPick ? [] : validStops} center={point} className="ride__map"
            route={mapPick ? null : quote.data?.route} onPick={mapPick ? (p) => setMapPick((m) => (m ? { ...m, point: p } : m)) : undefined} />
          {mapPick ? (
            <div className="ride__pickbar" role="status">
              <span className="ride__pickbar-text">
                <small>Move the map to place the pin at the {mapPick.target === 'pickup' ? 'pickup' : mapPick.target === 'drop' ? 'drop' : 'stop'}</small>
                <strong>{!pinned ? tr('s.p_finding_the_spot') : pinAddress.isFetching && !pinAddress.data ? tr('s.p_getting_the_address') : pinPlace()?.label}</strong>
                {pinned && pinAddress.data?.place?.address && <span>{pinAddress.data.place.address}</span>}
              </span>
              <div className="row">
                <button className="btn btn--ghost btn--sm" onClick={() => setMapPick(null)}>{tr('common.cancel')}</button>
                <button className="btn btn--primary btn--sm" disabled={!pinned} onClick={() => { const pl = pinPlace(); if (pl && mapPick) setTarget(mapPick.target, pl); }}>{tr('common.confirm')}</button>
              </div>
            </div>
          ) : quote.data && (
            <span className="ride__estimate">
              <Icon name={quote.data.estimateBasis === 'road' ? 'route' : 'pin'} size={13} />
              {quote.data.distanceKm} km {quote.data.estimateBasis === 'road' ? 'by road' : '· estimated, no road route'}
            </span>
          )}
        </div>

        <div className="ride__console">
          <section className="route-box" aria-label={tr('s.your_trip')}>
            <h2>{tr('s.where_are_you_going')}</h2>
            <RouteRow kind="pickup" title={tr('s.pick_up')} place={pickup} placeholder={tr('s.choose_pickup_location')} onClick={() => setPicker('pickup')} />
            {stops.map((s, i) => (
              <RouteRow key={i} kind="stop" index={i + 1} title={`Stop ${i + 1}`} place={s} placeholder={tr('s.choose_stop')} onClick={() => setPicker(i)}
                onRemove={() => setStops((x) => x.filter((_, j) => j !== i))} />
            ))}
            <RouteRow kind="drop" title={tr('s.drop')} place={drop} placeholder={tr('s.enter_destination')} onClick={() => setPicker('drop')} />
            {pickup && drop && (
              <button type="button" className="route-box__swap" aria-label={tr('s.swap_pickup_and_drop')} title={tr('s.swap_pickup_and_drop')}
                onClick={() => { setPickup(drop); setDrop(pickup); setStops((s) => [...s].reverse()); book.reset(); }}>
                <Icon name="swap" size={18} />
              </button>
            )}
            {stops.length < MAX_STOPS && drop && (
              <button type="button" className="route-box__add" onClick={() => { setStops((s) => [...s, { label: '', address: '', lat: 0, lng: 0 }]); setPicker(stops.length); }}>
                <Icon name="plus" size={16} /> {tr('s.add_stop')}
              </button>
            )}
          </section>

          <div className="ride-quick" role="group" aria-label={tr('explore.quick')}>
            {home && <button className="ride-chip" onClick={() => setDrop(toPlace(home))}><Icon name="home" size={16} />{tr('nav.home')}</button>}
            {work && <button className="ride-chip" onClick={() => setDrop(toPlace(work))}><Icon name="briefcase" size={16} />{tr('s.work')}</button>}

            <button className={`ride-chip ${schedule !== null ? 'is-on' : ''}`} aria-pressed={schedule !== null} onClick={() => setSchedule((s) => (s === null ? defaultSchedule() : null))}><Icon name="clock" size={16} />{tr('s.schedule')}</button>
            <button className={`ride-chip ${passenger ? 'is-on' : ''}`} aria-pressed={!!passenger} onClick={() => setPassenger((p) => (p ? null : { name: '', phone: '' }))}><Icon name="user" size={16} />{tr('s.for_someone')}</button>
          </div>

          {schedule !== null && (
            <label className="ride-field">
              <span>{tr('s.pickup_time')}</span>
              <input type="datetime-local" value={schedule} min={toLocalInput(new Date(Date.now() + 30 * 60_000))} max={toLocalInput(new Date(Date.now() + 7 * 86_400_000))} onChange={(e) => setSchedule(e.target.value)} />
              <small>{tr('s.between_30_minutes_and_7_days_from_n')}</small>
            </label>
          )}
          {passenger && (
            <div className="ride-field ride-field--pair">
              <span>{tr('s.passenger')}</span>
              <input placeholder={tr('s.name')} value={passenger.name} onChange={(e) => setPassenger({ ...passenger, name: e.target.value })} maxLength={120} aria-label={tr('s.passenger_name')} />
              <div className="ride-field__phone"><span>+91</span><input placeholder={INDIA.example} type="tel" inputMode="numeric" value={formatIndianMobile(passenger.phone)}
                onChange={(e) => setPassenger({ ...passenger, phone: nationalDigits(e.target.value) })} maxLength={11} aria-label={tr('s.passenger_mobile_number')} /></div>
              {passenger.phone.length === 10 && !INDIA.pattern.test(passenger.phone) && <small className="ride-field__err">{tr('s.indian_mobile_numbers_start_with_6_7')}</small>}
              <small>{tr('s.we_ll_text_the_driver_details_and_li')}</small>
            </div>
          )}

          {!trip ? (
            <p className="ride-hint"><Icon name="pin" size={16} /> {tr('s.choose_a_pickup_and_a_drop_to_see_ri')}</p>
          ) : quote.isPending ? (
            <div className="ride-options" aria-busy="true">{Array.from({ length: 3 }, (_, i) => <span key={i} className="skeleton ride-option ride-option--skel" />)}</div>
          ) : quote.isError ? (
            <div className="hstate" role="alert">
              <span className="hstate__icon hstate__icon--error"><Icon name="alert" size={18} /></span>
              <div><strong>{quote.error instanceof ApiError && quote.error.status === 400 ? quote.error.message : tr('s.p_we_couldnt_get_fares_right_now')}</strong><span>{tr('s.change_a_location_or_try_again')}</span></div>
              <button className="btn btn--outline btn--sm" onClick={() => quote.refetch()}>{tr('s.retry')}</button>
            </div>
          ) : (
            <>
              <section aria-labelledby="ride-opts-h" className="ride-section">
                <h3 id="ride-opts-h">{tr('s.choose_a_ride')}</h3>
                {options.every((o) => !o.available) && <p className="loc-warn" role="status">{tr('s.no_rides_available_right_now_try_ano')}</p>}
                <div className="ride-options" role="radiogroup" aria-label={tr('s.ride_options')}>
                  {options.map((o) => (
                    <button key={o.rideType.code} type="button" role="radio" aria-checked={chosen?.rideType.code === o.rideType.code} disabled={!o.available}
                      className={`ride-option ${chosen?.rideType.code === o.rideType.code ? 'is-on' : ''}`} onClick={() => setRideType(o.rideType.code)}>
                      <span className="ride-option__icon"><Icon name={RIDE_ICON[o.rideType.icon] ?? 'car'} size={24} /></span>
                      <span className="ride-option__name">{o.rideType.name}<small><Icon name="user" size={11} />{o.rideType.seats}</small></span>
                      <span className="ride-option__eta">{o.available ? `${o.pickupEtaMinutes} min away` : tr('s.p_no_drivers_nearby')}</span>
                      <span className="ride-option__fare">
                        {Number(o.fare.discount) > 0 && <s>{formatMoney(o.fare.subtotal, 'INR')}</s>}
                        {formatMoney(o.fare.total, 'INR')}
                      </span>
                      <span className="ride-option__desc">{o.rideType.description} · ~{o.durationMinutes} min trip</span>
                    </button>
                  ))}
                </div>
              </section>

              {chosen && (
                <section className="ride-section ride-details" aria-labelledby="ride-pay-h">
                  {offers.length > 0 && (
                    <div className="ride-offers">
                      {offers.map((o) => {
                        const on = offerId === o.id;
                        const problem = on ? chosen.offerProblem : null;
                        return (
                          <button key={o.id} type="button" className={`ride-offer ${on ? 'is-on' : ''}`} aria-pressed={on} onClick={() => setOfferId(on ? null : o.id)}>
                            <Icon name="tag" size={16} /><span><strong>{o.title}</strong><small>{problem ?? (on ? tr('s.p_applied_fare_updated') : o.description)}</small></span>
                            <span className="ride-offer__cta">{on ? tr('s.remove') : tr('s.apply')}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                  <h3 id="ride-pay-h">{tr('s.pay_with')}</h3>
                  <div className="ride-pay" role="radiogroup" aria-label={tr('s.payment_method')}>
                    <button type="button" role="radio" aria-checked={payment === 'cash'} className={`ride-pay__opt ${payment === 'cash' ? 'is-on' : ''}`} onClick={() => setPayment('cash')}>
                      <Icon name="wallet" size={18} /><span><strong>{tr('s.cash')}</strong><small>{tr('s.pay_the_driver_at_the_end')}</small></span>
                    </button>
                    <button type="button" role="radio" aria-checked={payment === 'wallet'} className={`ride-pay__opt ${payment === 'wallet' ? 'is-on' : ''}`} onClick={() => setPayment('wallet')}>
                      <Icon name="card" size={18} /><span><strong>{tr('pay.wallet')}</strong><small>{wallet.data ? `Balance ${formatMoney(wallet.data.balance, wallet.data.currency)}` : tr('s.p_charged_when_you_book_refunded_if')}</small></span>
                    </button>
                    {online?.available && (
                      <button type="button" role="radio" aria-checked={payment === 'online'} className={`ride-pay__opt ${payment === 'online' ? 'is-on' : ''}`} onClick={() => setPayment('online')}>
                        <Icon name="phone" size={18} /><span><strong>{tr('s.upi_or_card')}</strong><small>{tr('s.pay_in_the_app_when_the_ride_ends')}</small></span>
                      </button>
                    )}
                  </div>
                  {walletShort && <p className="loc-warn" role="status">Your wallet balance is lower than this fare. {wallet.data?.topUpAvailable ? tr('s.p_choose_cash_or_add_money_to') : tr('s.p_choose_cash_instead')}</p>}
                </section>
              )}
            </>
          )}

          {chosen && (
            <div className="ride-confirm">
              {err && (
                <p className="ride-confirm__err" role="alert">
                  {err.message}
                  {err instanceof ApiError && err.code === 'insufficient_wallet_balance' && <> <button className="btn btn--ghost btn--sm" onClick={() => { setPayment('cash'); book.reset(); }}>{tr('s.pay_with_cash')}</button></>}
                </p>
              )}
              <div className="ride-confirm__sum">
                <span>{chosen.rideType.name} · {payment === 'cash' ? tr('s.cash') : payment === 'wallet' ? tr('s.rail_wallet') : tr('s.p_upi_card_after_the_ride')}{schedule ? ` · ${new Date(schedule).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}` : ''}</span>
                <strong>{formatMoney(chosen.fare.total, 'INR')}</strong>
              </div>
              <Button block loading={book.isPending} disabled={!!walletShort || (passenger !== null && (!passenger.name.trim() || !INDIA.pattern.test(passenger.phone)))} onClick={() => book.mutate()}>
                {schedule ? tr('s.p_confirm_schedule') : tr('s.p_confirm_ride')}
              </Button>
              <small className="ride-confirm__note">{tr('s.upfront_fare_calculated_by_click_bef')}</small>
            </div>
          )}
        </div>
      </div>

      <LocationPicker
        open={picker !== null && !mapPick}
        title={picker === 'pickup' ? tr('s.choose_pickup_location') : picker === 'drop' ? tr('s.where_are_you_going') : tr('s.p_choose_a_stop')}
        allowCurrent={picker === 'pickup'}
        near={pickup ?? point}
        initialQuery={picker === 'drop' ? toQuery ?? '' : ''}
        onClose={() => { if (typeof picker === 'number' && !stops[picker]?.label) setStops((s) => s.filter((_, i) => i !== picker)); setPicker(null); }}
        onSelect={(p) => picker !== null && setTarget(picker, p)}
        onPickOnMap={() => { if (picker !== null) setMapPick({ target: picker, point: null }); setPicker(null); }}
      />
    </div>
  );
}

function RideIntro() {
  return (
    <header className="ride-intro">
      <h1>{tr('nav.ride')}</h1>
      <p>{tr('s.wherever_you_re_going_get_there_with')}</p>
    </header>
  );
}

function RouteRow({ kind, index, title, place, placeholder, onClick, onRemove }: {
  kind: 'pickup' | 'drop' | 'stop'; index?: number; title: string; place: RidePlace | null; placeholder: string; onClick: () => void; onRemove?: () => void;
}) {
  return (
    <div className={`route-row route-row--${kind}`}>
      <span className="route-row__marker" aria-hidden="true">{kind === 'stop' ? index : null}</span>
      <button type="button" className="route-row__btn" onClick={onClick} aria-label={`${title}: ${place?.label || placeholder}. Change`}>
        <span className="route-row__title">{title}</span>
        <span className={`route-row__value ${place?.label ? '' : 'is-empty'}`}>{place?.label || placeholder}</span>
        {place?.address && <span className="route-row__addr">{place.address}</span>}
      </button>
      {onRemove && <button type="button" className="icon-btn" aria-label={`Remove ${title}`} onClick={onRemove}><Icon name="close" size={16} /></button>}
    </div>
  );
}

const toLocalInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
const defaultSchedule = () => toLocalInput(new Date(Date.now() + 60 * 60_000));
