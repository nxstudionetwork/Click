import { tr } from '../i18n';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, ErrorState, Icon, Skeleton, useConfirm, useToast } from '../components/ui';
import { MoneyHead, Pill, dateOf } from '../features/money/parts';
import { api } from '../lib/api';

const report = (category: string, related?: string, issue?: string) =>
  `/help/new?safety=1&category=${category}${related ? `&related=${related}` : ''}${issue ? `&issue=${encodeURIComponent(issue)}` : ''}`;

function Row({ to, icon, title, sub, tone }: { to: string; icon: Parameters<typeof Icon>[0]['name']; title: string; sub?: string; tone?: 'red' | 'amber' | 'cyan' }) {
  return (
    <Link to={to} className={`sf-row ${tone ? `sf-row--${tone}` : ''}`}>
      <span className="sf-row__icon"><Icon name={icon} size={18} /></span>
      <span className="sf-row__text"><strong>{title}</strong>{sub && <span className="small">{sub}</span>}</span>
      <Icon name="right" size={16} />
    </Link>
  );
}

/** Safety Center: actions that really work for what's happening now (an active ride, a parcel on the way, a professional
 *  coming), reports that become prioritised support requests, and account protection. No invented phone numbers. */
export function SafetyPage() {
  const q = useQuery({ queryKey: ['safety'], queryFn: api.money.safety.get });
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const signOut = useMutation({
    mutationFn: api.money.safety.signOutOthers,
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['safety'] }); toast(r.signedOut ? `Signed out of ${r.signedOut} other sign-in${r.signedOut > 1 ? 's' : ''}` : tr('s.p_no_other_signins')); },
  });
  if (q.isError) return <div className="mn-page sf-page"><MoneyHead title={tr('s.safety_center')} /><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  if (!q.data) return <div className="mn-page sf-page"><MoneyHead title={tr('s.safety_center')} /><Skeleton height={380} /></div>;
  const s = q.data;
  const a = s.active;
  return (
    <div className="mn-page sf-page">
      <MoneyHead title={tr('s.safety_center')} />
      <section className="sf-hero"><Icon name="shield" size={28} /><div><h2>{tr('s.your_safety_comes_first')}</h2><p>{tr('s.get_help_fast_report_a_problem_and_k')}</p></div></section>

      <section className="sf-sec sf-sec--emergency" aria-labelledby="sf-em">
        <h2 id="sf-em">{tr('s.emergency_help')}</h2>
        <a href={`tel:${s.emergencyNumber}`} className="sf-row sf-row--red"><span className="sf-row__icon"><Icon name="phone" size={18} /></span>
          <span className="sf-row__text"><strong>Call emergency services ({s.emergencyNumber})</strong><span className="small">{tr('s.police_ambulance_and_fire_all_over_i')}</span></span><Icon name="right" size={16} /></a>
        <Row to={report('other', undefined, 'Safety concern')} icon="alert" title={tr('s.report_an_urgent_safety_issue')} sub="Goes to Click. Support as an urgent case" tone="amber" />
        <Row to="/help/new?safety=1" icon="help" title={tr('help.contactTitle')} sub={`${s.support.email}${s.support.phone ? ` · ${s.support.phone}` : ''}`} tone="cyan" />
      </section>

      <section className="sf-sec" aria-labelledby="sf-ride">
        <h2 id="sf-ride">{tr('s.ride_safety')}</h2>
        {a.rides.map((r) => (
          <div key={r.id} className="sf-live"><Pill tone="pending">{r.status}</Pill><strong>{r.title}</strong>{r.driver && <span className="small">Driver: {r.driver}</span>}
            <div className="mn-row2"><Link to={r.link} className="btn btn--sm btn--primary">Open trip · share &amp; SOS</Link>
              <Link to={report('ride', `ride:${r.id}`, 'Safety concern')} className="btn btn--sm btn--outline">{tr('s.report')}</Link></div></div>
        ))}
        <Row to={report('ride', undefined, 'Unsafe driving')} icon="ride" title={tr('s.report_a_driver_or_unsafe_driving')} />
        <Row to={report('ride', undefined, 'Driver or vehicle didn’t match')} icon="car" title={tr('s.driver_or_vehicle_didn_t_match_the_a')} />
        <Row to={report('ride', undefined, 'Lost item')} icon="bag" title={tr('s.i_left_something_in_a_ride')} />
        <p className="small sf-tip">{tr('s.during_a_ride_the_trip_screen_has_sh')}</p>
      </section>

      <section className="sf-sec" aria-labelledby="sf-parcel">
        <h2 id="sf-parcel">{tr('s.parcel_safety')}</h2>
        {a.parcels.map((p) => <Row key={p.id} to={p.link} icon="parcel" title={p.title} sub={`${p.number} · ${p.status} · PIN-verified handover`} />)}
        <Row to={report('parcel', undefined, 'Suspicious delivery')} icon="alert" title={tr('s.report_a_suspicious_delivery')} />
        <Row to={report('parcel', undefined, 'Damaged parcel')} icon="parcel" title={tr('s.report_a_damaged_package')} />
        <Row to={report('parcel', undefined, 'Unsafe delivery behaviour')} icon="user" title={tr('s.report_unsafe_delivery_behaviour')} />
        <Row to="/help/articles/parcel-tracking" icon="book" title={tr('s.what_you_can_t_send_and_how_handover')} />
      </section>

      <section className="sf-sec" aria-labelledby="sf-svc">
        <h2 id="sf-svc">{tr('s.services_safety')}</h2>
        {a.services.map((b) => (
          <div key={b.id} className="sf-live"><Pill tone="info">{b.status}</Pill><strong>{b.title}{b.professional ? ` · ${b.professional}` : ''}</strong>
            {b.professional && <span className="small">{b.verified ? tr('s.p_verified_click_partner') : tr('s.c_verification_pending')}{b.rating ? ` · ★ ${b.rating}` : ''}{b.jobs ? ` · ${b.jobs} jobs` : ''}</span>}
            <div className="mn-row2"><Link to={b.link} className="btn btn--sm btn--outline">{tr('s.booking')}</Link><Link to={report('service', `service_booking:${b.id}`, 'Unsafe behaviour')} className="btn btn--sm btn--outline">{tr('s.report')}</Link></div></div>
        ))}
        <Row to={report('service', undefined, 'Inappropriate conduct')} icon="user" title={tr('s.report_inappropriate_conduct')} />
        <Row to={report('service', undefined, 'Professional didn’t match the profile')} icon="shield" title={tr('s.the_professional_didn_t_match_their')} />
        <p className="small sf-tip">{tr('s.match_the_professional_s_name_and_ph')}</p>
      </section>

      <section className="sf-sec" aria-labelledby="sf-pay">
        <h2 id="sf-pay">{tr('s.payments_amp_account_safety')}</h2>
        <Row to={report('payment', undefined, 'Unauthorised payment')} icon="card" title={tr('s.report_an_unauthorised_payment')} tone="amber" />
        <Row to={report('wallet', undefined, 'Transaction I don’t recognise')} icon="wallet" title={tr('s.a_wallet_transaction_i_don_t_recogni')} />
        <div className="sf-live"><strong>{s.sessions.active} active sign-in{s.sessions.active === 1 ? '' : 's'}</strong>
          <span className="small">{tr('s.signed_in_somewhere_you_don_t_recogn')}</span>
          <Button size="sm" variant="secondary" loading={signOut.isPending} onClick={async () => { if (await confirm({ get title() { return tr('s.k_sign_out_of_other_devices'); }, message: tr('s.p_you_stay_signed_in_here'), confirmLabel: tr('s.p_sign_out_others') })) signOut.mutate(); }}>{tr('s.sign_out_other_devices')}</Button></div>
        {s.sessions.recent.length > 0 && (
          <div className="sf-signins">
            <h3 className="small">{tr('s.recent_sign_ins')}</h3>
            <ul className="mn-list">{s.sessions.recent.map((e) => (
              <li key={e.id} className="mn-row mn-row--static">
                <span className="mn-row__icon"><Icon name={e.event === 'signed_out_others' ? 'logout' : 'shield'} size={18} /></span>
                <span className="mn-row__text"><strong>{e.label}</strong><span className="small mn-muted">{e.device}{e.app === 'partner' ? ' · Click Partner' : ''} · {new Date(e.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}</span></span>
              </li>))}</ul>
          </div>
        )}
        <ul className="mn-bullets small sf-tips"><li>{tr('s.click_never_asks_for_your_otp_upi_pi')}</li>
          <li>Links asking you to “verify” your account outside the app aren’t from Click.</li><li>{tr('s.your_card_details_are_never_stored_b')}</li></ul>
      </section>

      <section className="sf-sec" aria-labelledby="sf-trip">
        <h2 id="sf-trip">{tr('s.travel_stays_amp_bookings')}</h2>
        {[...a.trips, ...a.stays].map((t) => <Row key={t.id} to={t.link} icon="pin" title={t.title} sub={t.status} />)}
        <Row to={report('travel', undefined, 'Safety concern')} icon="bus" title={tr('s.report_a_travel_safety_issue')} />
        <Row to={report('hotels', undefined, 'Suspicious listing')} icon="hotel" title={tr('s.report_a_suspicious_stay_or_listing')} />
        <Row to={report('bookings', undefined, 'Suspicious provider')} icon="temple" title={tr('s.report_a_suspicious_provider')} />
      </section>

      <section className="sf-sec" aria-labelledby="sf-rep">
        <h2 id="sf-rep">{tr('s.your_safety_reports')}</h2>
        {s.reports.length === 0 ? <p className="small">{tr('s.no_safety_reports_anything_you_repor')}</p> : s.reports.map((r) => (
          <Row key={r.id} to={`/help/tickets/${r.id}`} icon="shield" title={r.subject} sub={`${r.reference} · ${r.statusLabel} · ${dateOf(r.createdAt)}`} tone={r.priority === 'urgent' ? 'red' : undefined} />
        ))}
        <Row to="/help/new?safety=1" icon="send" title={tr('s.report_a_problem')} tone="cyan" />
      </section>
    </div>
  );
}
