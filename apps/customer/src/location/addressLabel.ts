import { tr } from '../i18n';

/** A saved address's type ("home", "work", "other") in the reader's language; a custom name is shown as typed. */
export function addressLabel(label: string): string {
  const k = label.trim().toLowerCase();
  if (k === 'home') return tr('s.addr_home');
  if (k === 'work') return tr('s.work');
  if (k === 'other') return tr('s.other');
  return label ? label[0]!.toUpperCase() + label.slice(1) : label;
}
