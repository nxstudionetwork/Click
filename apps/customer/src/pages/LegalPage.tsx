import { tr } from '../i18n';
import { Link } from 'react-router-dom';
import { Icon } from '../components/ui';
import { MoneyHead } from '../features/money/parts';
import { WEBSITE_LINKS, websiteLink } from '../config/website';

type Doc = 'about' | 'terms' | 'privacy';
const TITLE: Record<Doc, string> = { about: 'About Click.', terms: 'Terms of use', privacy: 'Privacy policy' };

/**
 * About / Terms / Privacy. These are plain-language summaries of how the app actually works today. They are not the
 * final legal documents, and say so; the legally reviewed versions should replace these texts when published.
 */
export function LegalPage({ doc }: { doc: Doc }) {
  return (
    <div className="mn-page">
      <MoneyHead title={TITLE[doc]} />
      <article className="mn-article">
        {doc === 'about' && (
          <>
            <h2>{tr('s.one_app_many_needs_one_trusted_exper')}</h2>
            <p>Click. is a technology platform that connects you with independent partners — restaurants, stores, drivers, delivery partners,
              professionals, hotels, venues, pharmacies and other providers. Partners provide the products and services; Click. provides discovery,
              booking, payments, tracking, support and rewards.</p>
            <p>{tr('s.every_order_or_booking_shows_who_pro')}</p>
            <p>Click. is a venture of IFX Group. Contact: click.startup2026@gmail.com</p>
            <h3>{tr('s.more_from_click')}</h3>
            <div className="set-card about-links" aria-label={tr('s.on_the_click_website')}>
              {WEBSITE_LINKS.map((l) => (
                <a key={l.id} href={websiteLink(l.path)} className="set-row" target="_blank" rel="noopener">
                  <span className="set-row__icon"><Icon name={l.icon} size={18} /></span>
                  <span className="set-row__text"><strong>{l.title}</strong><span>{l.hint}</span></span>
                  <Icon name="right" size={18} className="set-row__chev" />
                </a>
              ))}
            </div>
          </>
        )}
        {doc === 'terms' && (
          <>
            <p className="mn-banner mn-banner--warn small">{tr('s.summary_of_how_click_works_the_full')}</p>
            <h3>{tr('s.the_service')}</h3><p>Click. lists partners and lets you order, book or request from them. The partner is responsible for what they supply;
              Click. handles the platform, payments it processes and support.</p>
            <h3>{tr('s.prices_and_payments')}</h3><p>The total you see before you confirm is what you pay. Payments are confirmed by the payment provider or by
              Click. Wallet; Click. never stores card numbers, CVVs or UPI PINs.</p>
            <h3>{tr('s.cancellations_and_refunds')}</h3><p>Each order or booking shows its cancellation and refund policy before you confirm. Refunds go back to
              where you paid, as shown on the order.</p>
            <h3>{tr('s.your_account')}</h3><p>One Click. account works across every service. Keep your phone number secure; you can sign out other devices in
              Safety Center and delete your account from Profile → Security.</p>
            <h3>{tr('s.reviews_and_content')}</h3><p>Reviews must be about real experiences. Click. can hide content that is abusive, misleading or shares
              personal information.</p>
          </>
        )}
        {doc === 'privacy' && (
          <>
            <p className="mn-banner mn-banner--warn small">{tr('s.summary_of_what_the_app_does_with_yo')}</p>
            <h3>{tr('s.what_we_keep')}</h3><p>Your name, phone (verified by a one-time code), email, saved addresses, profile photo if you add one, and the orders,
              bookings, payments, reviews and support requests you make.</p>
            <h3>{tr('s.what_we_don_t_keep')}</h3><p>Card numbers, CVVs, UPI PINs or one-time codes in readable form. Prescriptions are visible only to you and the
              pharmacy you chose.</p>
            <h3>{tr('s.personalisation')}</h3><p>If “Personalise my Click.” is on, your orders and searches tailor recommendations and recent searches. You can turn
              it off in <Link to="/settings">{tr('settings.title')}</Link>, which also clears saved searches. Sponsored placements never use your orders or searches.</p>
            <h3>{tr('s.sharing')}</h3><p>{tr('s.partners_see_what_they_need_to_fulfi')}</p>
            <h3>{tr('s.your_choices')}</h3><p>Notification preferences, sign-in management and account deletion are in the app. Questions:
              click.startup2026@gmail.com</p>
          </>
        )}
      </article>
    </div>
  );
}
