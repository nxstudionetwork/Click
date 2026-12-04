import { cityList } from './site';

export interface Faq { q: string; a: string; group: 'Using Click.' | 'Account & security' | 'Partners' | 'Company' }

export const FAQS: Faq[] = [
  { group: 'Using Click.', q: 'What is Click.?',
    a: 'Click. is a platform that connects you with local businesses and service partners: restaurants, stores, drivers, hotels, cinemas, pharmacies and professionals. You find, order, book and track it all in one app, with one account.' },
  { group: 'Using Click.', q: 'Does Click. provide the services itself?',
    a: 'No. The food, rides, stays, products and services on Click. are provided by independent partner businesses. Click. is the platform that connects you with them, handles your account and orders, and helps when something goes wrong.' },
  { group: 'Using Click.', q: 'Where is Click. available?',
    a: `Click. is live in ${cityList()}. We open new cities one at a time and announce each one here and in the app. Want Click. in your city? Tell us through the contact form.` },
  { group: 'Using Click.', q: 'Do I need a different account for each service?',
    a: 'No. One Click. account works across everything. Your addresses, wallet, rewards, orders and bookings are shared, so you set things up once.' },
  { group: 'Using Click.', q: 'How do I pay?',
    a: 'You can pay with cash on delivery where it is offered, and use your Click. Wallet balance from refunds, cashback and rewards. More payment options will be added as they launch.' },
  { group: 'Account & security', q: 'Why do I sign in with my phone number and no password?',
    a: 'A one-time code sent to your phone (on WhatsApp or by SMS) proves it is you. There is no password to forget, reuse or leak. Click. will never call you to ask for the code.' },
  { group: 'Account & security', q: 'Who can see my phone number?',
    a: 'Shops, drivers and other partners do not see your number. Calls and messages about an order or a trip go through Click.' },
  { group: 'Account & security', q: 'Can I delete my account?',
    a: 'Yes. You can ask for your account to be deleted from Settings in the app. Your personal details are removed and every sign-in is ended; records the law requires us to keep, such as invoices, are retained only as long as required.' },
  { group: 'Partners', q: 'How do I list my business on Click.?',
    a: 'Open the Click. Partner app, sign in with your phone and choose your business type. Add your details and documents and you get a Partner ID straight away. Your business goes live once the Click. team has verified it.' },
  { group: 'Partners', q: 'What kinds of businesses can join?',
    a: 'Restaurants, drivers and riders, shops of every kind, home-service professionals, hotels, cinemas and venues, travel operators, pharmacies, parcel and delivery companies, manpower providers and event specialists.' },
  { group: 'Partners', q: 'Can my staff use the Partner app?',
    a: 'Yes. Owners can add managers and staff and decide what each person can see and do, for example taking orders without seeing payouts.' },
  { group: 'Company', q: 'Who is behind Click.?',
    a: 'Click. is a startup and a venture of IFX Group, built by a small team focused on making everyday services simple and connected for the people who use them and the businesses that provide them.' },
  { group: 'Company', q: 'How can I work with Click.?',
    a: 'Choose “Careers” on the contact form and tell us what you do best. We read every message.' },
  { group: 'Company', q: 'How can I contact Click.?',
    a: 'Use the contact form on this website and pick the type that fits, or email us. For help with an order or booking, the fastest route is Help & Support inside the app.' },
];
