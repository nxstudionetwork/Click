import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { AppShell, WORK_LABEL } from '../components/AppShell';
import { menuSections } from '../components/menuLinks';
import { initials } from '../components/PartnerCard';
import { useHome } from '../features/home/queries';
import { usePartnerSession } from '../session/PartnerSession';

/** Everything the partner can open, for every partner type: work tools, business, money, account. */
export function MenuPage() {
  const { partner: state, logout } = usePartnerSession();
  const home = useHome();
  const partner = state.state?.partner;
  if (!partner) return null;
  const live = home.data?.workspace.state === 'live';
  const work = live ? WORK_LABEL[home.data!.workspace.workNoun]?.title : undefined;
  const sections = menuSections(live || ['restaurant', 'driver', 'hotel', 'parcel', 'pharmacy', 'services', 'store', 'cinema', 'experiences'].includes(partner.mode ?? '') ? partner.mode : undefined, work, partner.partnerType.slug);
  const c = partner.profile?.completion;

  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Menu</h1></div>
        <Link to="/profile" className="menu-who more__item">
          <span className="menu-who__logo" aria-hidden="true">{partner.profile?.logoUrl ? <img src={partner.profile.logoUrl} alt="" /> : initials(partner.businessName)}</span>
          <div>
            <strong>{partner.businessName}</strong>
            <span className="small muted">{partner.category.name} · <span className="mono">{partner.partnerCode}</span></span>
            {c && c.percent < 100 && <span className="small">Profile {c.percent}% complete</span>}
          </div>
          <Icon name="right" size={16} />
        </Link>
        {sections.map((s) => (
          <nav key={s.key} className="menu-sec" aria-labelledby={`menu-${s.key}`}>
            <h2 id={`menu-${s.key}`}>{s.title}</h2>
            <ul className="more">
              {s.links.map((l) => (
                <li key={l.to}>
                  <Link to={l.to} className="more__item">
                    <span className="quick__icon" aria-hidden="true"><Icon name={l.icon} size={20} /></span>
                    <span><strong>{l.label}</strong><span className="small muted">{l.hint}</span></span>
                    <Icon name="right" size={16} />
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
        <button type="button" className="btn btn--outline" onClick={() => void logout()}><Icon name="logout" size={18} /> Sign out</button>
      </div>
    </AppShell>
  );
}
