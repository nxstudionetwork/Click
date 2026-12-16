import { Link } from 'react-router-dom';
import { COMPANY } from '../content/site';

/*
 * Plain-language policies that describe how Click actually works (phone OTP sign-in, private numbers, partner sharing,
 * Wallet credits). Have them reviewed by counsel before public launch and update UPDATED when they change.
 */
const UPDATED = '3 December 2026';

interface Section { id: string; title: string; body: (string | string[])[] }

const PRIVACY: Section[] = [
  { id: 'who', title: 'Who we are', body: [`Click is operated by ${COMPANY.parent}. This policy explains what personal information Click collects when you use the Click website and apps, why we collect it, and the choices you have.`] },
  { id: 'collect', title: 'What we collect', body: [
    'We collect only what we need to provide Click:',
    ['Account details: your mobile number (verified with a one-time code), name, email address and, if you add one, a profile photo.',
      'Addresses you save for deliveries and pickups, and your location when you choose to share it (for example to pin an address or follow a ride).',
      'Orders, rides, bookings, payments, refunds, Wallet and Rewards activity, reviews and support conversations.',
      'Device and usage information needed to keep Click secure and working, such as sign-in sessions and error reports.',
      'Messages you send us through this website, such as the contact form.'],
  ] },
  { id: 'use', title: 'How we use it', body: [[
    'To create and secure your account and sign you in.',
    'To deliver orders, run rides and fulfil bookings, together with the partner you chose.',
    'To process payments, refunds, Wallet credits and Rewards.',
    'To provide support and keep Click safe, including preventing fraud and abuse.',
    'To send the notifications you have chosen. Essential messages about your orders and account are always sent.',
    'To improve Click, using information that does not identify you wherever possible.',
  ]] },
  { id: 'share', title: 'Who we share it with', body: [
    'We share only what each party needs to complete what you asked for:',
    ['Partners (restaurants, stores, drivers, professionals and others) receive the details needed to fulfil your order or booking, such as your name and delivery address. They do not see your phone number; calls and messages go through Click.',
      'Service providers who help us run Click (for example hosting, messaging and payments) under contracts that limit how they use it.',
      'Authorities, when the law requires it or to protect someone’s safety.'],
    'We do not sell your personal information.',
  ] },
  { id: 'choices', title: 'Your choices and rights', body: [[
    'See and update your profile, addresses and notification preferences in the app.',
    'Clear your recent searches at any time.',
    'Ask for a copy of your information, or for it to be corrected.',
    'Delete your account from Settings. Your personal details are removed and every sign-in ends; records we must keep by law, such as invoices, are kept only as long as required.',
  ]] },
  { id: 'security', title: 'How we protect it', body: ['Sign-in uses one-time codes instead of passwords. Access tokens are kept in memory and refresh tokens in secure, httpOnly cookies. Access to customer information inside Click is limited by role and recorded in an audit trail.'] },
  { id: 'contact', title: 'Contact', body: ['Questions about privacy? Use the contact form and choose “General question”, or reach us through Help & Support in the app.'] },
];

const TERMS: Section[] = [
  { id: 'about', title: 'About these terms', body: [`These terms apply when you use the Click website and apps (“Click”), operated by ${COMPANY.parent}. By creating an account or using Click you agree to them.`] },
  { id: 'role', title: 'What Click does', body: ['Click is a platform that connects you with independent partners (restaurants, stores, drivers, professionals, hotels, venues and others) who provide the goods and services you order or book. Each partner is responsible for what they provide; Click is responsible for the platform, payments it processes and the support it offers.'] },
  { id: 'account', title: 'Your account', body: [[
    'You need a valid mobile number to create an account, and you must be old enough to enter into a contract where you live.',
    'Keep your phone and sign-in codes to yourself. Click will never ask you for a code.',
    'Give accurate information, including delivery addresses and contact details.',
  ]] },
  { id: 'orders', title: 'Orders, prices and payments', body: [[
    'Prices, fees and estimated times are shown before you confirm. Estimates can change because of traffic, weather or demand.',
    'Cancellation and refund rules depend on the service and are shown before you confirm.',
    'Wallet balance comes from refunds, cashback, rewards and promotional credit. It can be used on Click and is not a bank account; promotional credit may expire as stated when it is given.',
  ]] },
  { id: 'use', title: 'Using Click fairly', body: ['Please don’t misuse Click: no fraud, abuse of partners, riders or staff, fake reviews, manipulation of offers or referrals, or attempts to break the service. We may suspend accounts that do.'] },
  { id: 'partners', title: 'Partners', body: ['Businesses that join Click agree to the Click Partner terms shown during partner sign-up, in addition to these terms.'] },
  { id: 'liability', title: 'Liability', body: ['We work hard to keep Click available and accurate, but we can’t promise it will always be uninterrupted. Nothing in these terms limits rights you have under consumer protection law.'] },
  { id: 'changes', title: 'Changes', body: ['We may update these terms as Click grows. If a change is significant we will tell you in the app before it takes effect.'] },
  { id: 'contact', title: 'Contact', body: ['Questions about these terms? Use the contact form on this website.'] },
];

function LegalPage({ title, lead, sections }: { title: string; lead: string; sections: Section[] }) {
  return (
    <>
      <section className="page-hero page-hero--short">
        <div className="hero-glow" aria-hidden="true" />
        <div className="container page-hero__inner">
          <div>
            <p className="eyebrow eyebrow--dark">Legal</p>
            <h1 className="display">{title}</h1>
            <p className="lead lead--dark">{lead}</p>
            <p className="updated">Last updated {UPDATED}</p>
          </div>
        </div>
      </section>
      <section className="section">
        <div className="container legal">
          <nav className="legal__toc" aria-label="On this page">
            <p className="label">On this page</p>
            {sections.map((s) => <a key={s.id} href={`#${s.id}`}>{s.title}</a>)}
          </nav>
          <article className="prose">
            {sections.map((s) => (
              <section key={s.id} id={s.id}>
                <h2>{s.title}</h2>
                {s.body.map((b, i) => Array.isArray(b) ? <ul key={i}>{b.map((li) => <li key={li}>{li}</li>)}</ul> : <p key={i}>{b}</p>)}
              </section>
            ))}
            <p className="muted">See also: <Link to={title.startsWith('Privacy') ? '/terms' : '/privacy'}>{title.startsWith('Privacy') ? 'Terms of use' : 'Privacy policy'}</Link> · <Link to="/contact">Contact</Link></p>
          </article>
        </div>
      </section>
    </>
  );
}

export const PrivacyPage = () => <LegalPage title="Privacy policy" lead="What we collect, why, and the control you have over it, in plain language." sections={PRIVACY} />;
export const TermsPage = () => <LegalPage title="Terms of use" lead="The ground rules for using Click, written to be read." sections={TERMS} />;
