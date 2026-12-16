import { Link } from 'react-router-dom';
import { Icon, Logo } from '@click/ui';
import { SocialLinks } from './SocialLinks';
import { COMPANY, CONTACT, cityList } from '../content/site';
import { CUSTOMER, PARTNER, TEAM } from '../lib/config';

type L = { label: string; to?: string; href?: string };
const COLS: { title: string; links: L[] }[] = [
  { title: 'Explore', links: [{ label: 'What’s on Click.', to: '/services' }, { label: 'How it works', to: '/#how' }, { label: 'Meet Buddy', to: '/#buddy' }, { label: 'Where we’re live', to: '/#cities' }] },
  { title: 'For customers', links: [{ label: 'Use Click. on the web', href: CUSTOMER.home }, { label: 'Log in', to: '/login' }, { label: 'Create account', to: '/signup' }, { label: 'Download the app', to: '/download' }] },
  { title: 'For partners', links: [{ label: 'Partner with Click.', to: '/partners' }, { label: 'Open Click. Partner', href: PARTNER.open }, { label: 'Join as a partner', href: PARTNER.join }, { label: 'Partner FAQ', to: '/faq#partners' }] },
  { title: 'Company', links: [{ label: 'About Click.', to: '/about' }, { label: 'Our Team', to: '/about#team' }, { label: 'Join Click.', to: '/about#careers' }, { label: 'Trust & safety', to: '/safety' }, { label: 'Contact', to: '/contact' }] },
];

export function Footer() {
  return (
    <footer className="site-footer">
      <div className="container">
        <div className="site-footer__top">
          <div className="site-footer__brand">
            <Logo tone="dark" size={36} />
            <p className="site-footer__tag">One platform connecting people with the businesses and service partners around them. Live in {cityList()}.</p>
            <a className="site-footer__mail" href={`mailto:${CONTACT.email}`}><Icon name="send" size={16} />{CONTACT.email}</a>
            <SocialLinks className="socials--dark" note />
          </div>
          {COLS.map((c) => (
            <nav key={c.title} className="site-footer__col" aria-label={c.title}>
              <h2>{c.title}</h2>
              <ul>
                {c.links.map((l) => (
                  <li key={l.label}>{l.to ? <Link to={l.to}>{l.label}</Link> : <a href={l.href}>{l.label}</a>}</li>
                ))}
              </ul>
            </nav>
          ))}
        </div>
        <div className="site-footer__bottom">
          <span>© {new Date().getFullYear()} Click. All rights reserved.</span>
          <nav className="site-footer__legal" aria-label="Legal">
            <Link to="/privacy">Privacy</Link><Link to="/terms">Terms</Link><Link to="/faq">FAQ</Link><a href={TEAM.signIn}>Team sign-in</a>
          </nav>
          <span className="site-footer__venture">A startup by <strong>{COMPANY.parent}</strong> · Made in India</span>
        </div>
      </div>
      <div className="site-footer__word" aria-hidden="true">click<span>.</span></div>
    </footer>
  );
}
