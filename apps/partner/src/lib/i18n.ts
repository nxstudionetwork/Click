/**
 * Click Partner translations. Text is keyed by its English source, so a screen moves to `t('…')` without inventing
 * keys, and anything not yet translated falls back to English (never a blank or a key name).
 *
 * The language is the partner's saved setting (Settings › Language), remembered on this device so every team member
 * sees their own choice even before Settings loads. Business names, menus, products and customer text are never
 * translated: they are the partner's own words.
 *
 * Adding a language: add its code to `Lang` and a dictionary below (or a lazy-loaded file once dictionaries grow).
 * Hindi and Telugu cover navigation and shared states today; Kannada and Tamil fall back to English until translated.
 * Translations should be reviewed by native speakers before launch in each language.
 */
import { useSyncExternalStore } from 'react';

export type Lang = 'en' | 'hi' | 'te' | 'kn' | 'ta';
const LANGS: Lang[] = ['en', 'hi', 'te', 'kn', 'ta'];
const KEY = 'click.partner.lang';

type Dict = Record<string, string>;

const hi: Dict = {
  Home: 'होम', Orders: 'ऑर्डर', Menu: 'मेनू', More: 'और', Work: 'काम', Products: 'प्रोडक्ट', Insights: 'जानकारी', Hours: 'समय',
  'Stock history': 'स्टॉक इतिहास', Buzz: 'बज़', 'Click Buzz': 'क्लिक बज़', Earnings: 'कमाई', Shows: 'शो', Bookings: 'बुकिंग',
  Entry: 'प्रवेश', Screens: 'स्क्रीन', Titles: 'टाइटल', 'Food & drinks': 'खाना और ड्रिंक', Offers: 'ऑफ़र', Trips: 'ट्रिप',
  Visits: 'विज़िट', 'Check-in': 'चेक-इन', Photos: 'फ़ोटो', Reviews: 'रिव्यू', Kitchen: 'किचन', Rides: 'राइड', Deliveries: 'डिलीवरी',
  Jobs: 'काम', Stays: 'ठहराव', Events: 'इवेंट', Reservations: 'रिज़र्वेशन', Calendar: 'कैलेंडर', Rooms: 'कमरे',
  Housekeeping: 'हाउसकीपिंग', Prescriptions: 'प्रिस्क्रिप्शन', Medicines: 'दवाइयाँ', Schedule: 'शेड्यूल', Services: 'सेवाएँ',
  Portfolio: 'पोर्टफ़ोलियो', Preferences: 'पसंद', Safety: 'सुरक्षा', Compliance: 'अनुपालन', Team: 'टीम', Settings: 'सेटिंग्स',
  'Help & support': 'मदद और सपोर्ट', Notifications: 'सूचनाएँ', Wallet: 'वॉलेट', 'Payments & payouts': 'भुगतान और पेआउट',
  'Business profile': 'बिज़नेस प्रोफ़ाइल', 'Partner card': 'पार्टनर कार्ड', Documents: 'दस्तावेज़', 'Your work': 'आपका काम',
  'Your business': 'आपका बिज़नेस', Money: 'पैसा', Account: 'खाता', 'Sign out': 'साइन आउट', Alerts: 'अलर्ट', 'Try again': 'फिर से कोशिश करें',
  'Back to Home': 'होम पर वापस जाएँ', 'Loading…': 'लोड हो रहा है…', Language: 'भाषा',
};

const te: Dict = {
  Home: 'హోమ్', Orders: 'ఆర్డర్లు', Menu: 'మెనూ', More: 'మరిన్ని', Work: 'పని', Products: 'ఉత్పత్తులు', Insights: 'వివరాలు',
  Hours: 'సమయాలు', 'Stock history': 'స్టాక్ చరిత్ర', Buzz: 'బజ్', 'Click Buzz': 'క్లిక్ బజ్', Earnings: 'సంపాదన', Shows: 'షోలు',
  Bookings: 'బుకింగ్‌లు', Entry: 'ప్రవేశం', Screens: 'స్క్రీన్లు', Titles: 'టైటిల్స్', 'Food & drinks': 'ఆహారం & పానీయాలు',
  Offers: 'ఆఫర్లు', Trips: 'ట్రిప్‌లు', Visits: 'సందర్శనలు', 'Check-in': 'చెక్-ఇన్', Photos: 'ఫోటోలు', Reviews: 'రివ్యూలు',
  Kitchen: 'కిచెన్', Rides: 'రైడ్‌లు', Deliveries: 'డెలివరీలు', Jobs: 'పనులు', Stays: 'బసలు', Events: 'ఈవెంట్లు',
  Reservations: 'రిజర్వేషన్లు', Calendar: 'క్యాలెండర్', Rooms: 'గదులు', Housekeeping: 'హౌస్‌కీపింగ్', Prescriptions: 'ప్రిస్క్రిప్షన్లు',
  Medicines: 'మందులు', Schedule: 'షెడ్యూల్', Services: 'సేవలు', Portfolio: 'పోర్ట్‌ఫోలియో', Preferences: 'ప్రాధాన్యతలు',
  Safety: 'భద్రత', Compliance: 'నిబంధనలు', Team: 'టీమ్', Settings: 'సెట్టింగ్‌లు', 'Help & support': 'సహాయం & సపోర్ట్',
  Notifications: 'నోటిఫికేషన్లు', Wallet: 'వాలెట్', 'Payments & payouts': 'చెల్లింపులు & పేఅవుట్లు', 'Business profile': 'వ్యాపార ప్రొఫైల్',
  'Partner card': 'పార్ట్‌నర్ కార్డ్', Documents: 'పత్రాలు', 'Your work': 'మీ పని', 'Your business': 'మీ వ్యాపారం', Money: 'డబ్బు',
  Account: 'ఖాతా', 'Sign out': 'సైన్ అవుట్', Alerts: 'అలర్ట్‌లు', 'Try again': 'మళ్ళీ ప్రయత్నించండి', 'Back to Home': 'హోమ్‌కు వెళ్ళండి',
  'Loading…': 'లోడ్ అవుతోంది…', Language: 'భాష',
};

const DICTS: Partial<Record<Lang, Dict>> = { hi, te };

/** The languages Click Partner offers (same list as Settings on the server). */
export const LANGUAGES: { value: Lang; label: string }[] = [
  { value: 'en', label: 'English' }, { value: 'hi', label: 'हिन्दी' }, { value: 'te', label: 'తెలుగు' }, { value: 'kn', label: 'ಕನ್ನಡ' }, { value: 'ta', label: 'தமிழ்' },
];

export const currentLanguage = (): Lang => current;

const listeners = new Set<() => void>();

function stored(): Lang {
  try {
    const v = localStorage.getItem(KEY) as Lang | null;
    return v && LANGS.includes(v) ? v : 'en';
  } catch {
    return 'en';
  }
}

let current: Lang = stored();

export function setLanguage(lang: string) {
  const next = (LANGS as string[]).includes(lang) ? (lang as Lang) : 'en';
  try { localStorage.setItem(KEY, next); } catch { /* private mode: this session only */ }
  if (next === current) return;
  current = next;
  document.documentElement.lang = next;
  listeners.forEach((l) => l());
}

export function translate(lang: Lang, text: string, vars?: Record<string, string | number>): string {
  let out = DICTS[lang]?.[text] ?? text;
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.replace(`{${k}}`, String(v));
  return out;
}

/** `const t = useT(); t('Home')` — re-renders when the language changes. */
export function useT() {
  const lang = useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb); }, () => current, () => 'en' as Lang);
  return (text: string, vars?: Record<string, string | number>) => translate(lang, text, vars);
}

if (typeof document !== 'undefined') document.documentElement.lang = current;
