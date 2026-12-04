/** Contact form rules, mirrored by the server (backend/apps/website/views.py) so both say the same thing. */

/** The contact form's types. Same values and labels as Enquiry.Topic on the server. */
export const TOPICS = [
  { value: 'general', label: 'General' },
  { value: 'customer', label: 'Customer' },
  { value: 'partner', label: 'Partner' },
  { value: 'business', label: 'Business' },
  { value: 'feedback', label: 'Feedback' },
  { value: 'partnership', label: 'Partnership' },
  { value: 'become_partner', label: 'Want to be a Partner' },
  { value: 'careers', label: 'Careers' },
  { value: 'other', label: 'Other' },
];

const EMAIL = /^[^\s@]+@[^\s@.]+(\.[^\s@.]+)*\.[a-z]{2,}$/i;

/** An error message, or '' when the email is fine. */
export function checkEmail(v: string) {
  const s = v.trim();
  if (!s) return 'Enter your email so we can reply.';
  return EMAIL.test(s) ? '' : 'Enter a valid email address, like name@example.com.';
}

/** Optional: '' when empty or valid. 10-digit Indian mobiles start with 6–9; international numbers use +country code. */
export function checkPhone(v: string) {
  const compact = v.trim().replace(/[\s\-()]/g, '');
  if (!compact) return '';
  const ok = /^\+?\d{10,15}$/.test(compact) && !(compact.length === 10 && !/^[6-9]/.test(compact));
  return ok ? '' : 'Enter a valid phone number, e.g. 98765 43210 or +91 98765 43210.';
}
