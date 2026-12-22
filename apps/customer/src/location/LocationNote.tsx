import { Icon } from '../components/ui';
import { useDeliveryLocation } from './LocationProvider';
import { formatArea } from './LocationSelector';
import { tr } from '../i18n';

/**
 * Read-only reminder of the app-wide location on service pages. The location is chosen once on Home and used
 * everywhere; checkout confirms it and lets the customer change it for that order.
 */
export function LocationNote({ verb = tr('s.loc_note_results') }: { verb?: string }) {
  const { selected } = useDeliveryLocation();
  if (!selected) return null;
  return (
    <p className="loc-note">
      <Icon name="pin" size={14} />
      <span>{verb} <strong>{selected.label}</strong> · {formatArea(selected)}</span>
    </p>
  );
}
