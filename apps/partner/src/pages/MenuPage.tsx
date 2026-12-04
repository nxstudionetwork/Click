import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { AppShell, WORK_LABEL } from '../components/AppShell';
import { menuSections } from '../components/menuLinks';
import { initials } from '../components/PartnerCard';
import { useHome } from '../features/home/queries';
import { levelOf } from '../lib/access';
import { currentLanguage, LANGUAGES, setLanguage, useT } from '../lib/i18n';
import { usePartnerSession } from '../session/PartnerSession';

/** Everything the partner can open, for every partner type: work tools, business, money, account. */
export function MenuPage() {
  const { partner: state, logout } = usePartnerSession();
  const home = useHome();
  const t = useT();
  const lang = currentLanguage();
  const partner = state.state?.partner;
  if (!partner) return null;
  const live = home.data?.workspace.state === 'live';
  const work = live ? WORK_LABEL[home.data!.workspace.workNoun]?.title : undefined;
  const sections = menuSections(live || ['restaurant', 'driver', 'hotel', 'parcel', 'pharmacy', 'services', 'store', 'cinema', 'experiences'].includes(partner.mode ?? '') ? partner.mode : undefined, work, partner.partnerType.slug, levelOf(state.state));
  const c = partner.profile?.completion;

  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>{t('Menu')}</h1></div>
        <Link to={levelOf(state.state) === 3 ? '/profile' : '/card'} className="menu-who more__item">
          <span className="menu-who__logo" aria-hidden="true">{partner.profile?.logoUrl ? <img src={partner.profile.logoUrl} alt="" /> : initials(partner.businessName)}</span>
          <div>
            <strong>{partner.businessName}</strong>
            <span className="small muted">{partner.category.name} · <span className="mono">{partner.partnerCode}</span></span>
            {c && c.percent < 100 && levelOf(state.state) === 3 && <span className="small">Profile {c.percent}% complete</span>}
          </div>
          <Icon name="right" size={16} />
        </Link>
        {sections.map((s) => (
          <nav key={s.key} className="menu-sec" aria-labelledby={`menu-${s.key}`}>
            <h2 id={`menu-${s.key}`}>{t(s.title)}</h2>
            <ul className="more">
              {s.links.map((l) => (
                <li key={l.to}>
                  <Link to={l.to} className="more__item">
                    <span className="quick__icon" aria-hidden="true"><Icon name={l.icon} size={20} /></span>
                    <span><strong>{t(l.label)}</strong><span className="small muted">{l.hint}</span></span>
                    <Icon name="right" size={16} />
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
        {levelOf(state.state) < 3 && (
          <label className="field">
            <span className="field__label">{t('Language')}</span>
            <select className="field__input" value={lang} onChange={(e) => setLanguage(e.target.value)}>
              {LANGUAGES.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
            </select>
            <span className="small muted">On this device. Menus and navigation are translated; other screens are rolling out.</span>
          </label>
        )}
        <button type="button" className="btn btn--outline" onClick={() => void logout()}><Icon name="logout" size={18} /> {t('Sign out')}</button>
      </div>
    </AppShell>
  );
}
