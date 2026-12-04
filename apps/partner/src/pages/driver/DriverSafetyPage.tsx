import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { AppShell } from '../../components/AppShell';

/** Safety centre: emergency first, then what Click does and how to report a trip. In a trip, Safety is on the trip card. */
export function DriverSafetyPage() {
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Safety</h1></div>
        <a className="btn btn--danger btn--block" href="tel:112"><Icon name="phone" size={18} /> Emergency: call 112</a>
        <section className="mod" aria-labelledby="sf1">
          <h2 id="sf1" className="mod__title"><Icon name="shield" size={18} />During a trip</h2>
          <ul className="help">
            <li>Tap <strong>Safety</strong> on your active trip to alert Click’s safety team with the trip details, or to report an issue.</li>
            <li>Start the trip only when the rider is in your vehicle. Check the pickup name before you start.</li>
            <li>If you feel unsafe before pickup, cancel the ride. Click finds the rider another driver.</li>
            <li>Riders never see your phone number or address.</li>
          </ul>
        </section>
        <section className="mod" aria-labelledby="sf2">
          <h2 id="sf2" className="mod__title"><Icon name="alert" size={18} />After a trip</h2>
          <p className="small">Open <Link to="/driver/rides?view=history">Trip history</Link> and tap <strong>Report</strong> on the trip.
            Click’s safety team reviews every report.</p>
        </section>
      </div>
    </AppShell>
  );
}
