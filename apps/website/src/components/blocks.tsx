import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Icon, type IconName } from '@click/ui';
import { vars } from '../lib/style';

/** Dark brand hero used at the top of every inner page. */
export function PageHero({ eyebrow, title, lead, children, art }: { eyebrow: string; title: ReactNode; lead: ReactNode; children?: ReactNode; art?: ReactNode }) {
  return (
    <section className="page-hero">
      <div className="hero-glow" aria-hidden="true" />
      <div className={`container page-hero__inner ${art ? 'page-hero__inner--art' : ''}`}>
        <div>
          <p className="eyebrow eyebrow--dark">{eyebrow}</p>
          <h1 className="display">{title}</h1>
          <p className="lead lead--dark">{lead}</p>
          {children && <div className="hero-actions">{children}</div>}
        </div>
        {art && <div className="page-hero__art">{art}</div>}
      </div>
    </section>
  );
}

export function SectionHead({ eyebrow, title, lead, center, id }: { eyebrow?: string; title: ReactNode; lead?: ReactNode; center?: boolean; id?: string }) {
  return (
    <div className={`section-head reveal ${center ? 'section-head--center' : ''}`}>
      {eyebrow && <p className="eyebrow">{eyebrow}</p>}
      <h2 id={id} className="h2">{title}</h2>
      {lead && <p className="lead">{lead}</p>}
    </div>
  );
}

/** A coloured icon tile in a service's own accent. */
export function Glyph({ icon, color, size = 'md' }: { icon: IconName; color: string; size?: 'sm' | 'md' | 'lg' }) {
  return <span className={`glyph glyph--${size}`} style={vars({ '--c': color })}><Icon name={icon} size={size === 'lg' ? 28 : size === 'sm' ? 18 : 22} /></span>;
}

export function ArrowLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="arrow-link">{children}<Icon name="right" size={16} /></Link>;
}

export function CtaBand({ title, lead, children }: { title: ReactNode; lead: ReactNode; children: ReactNode }) {
  return (
    <section className="section section--tight">
      <div className="container">
        <div className="cta-band reveal">
          <div className="cta-band__glow" aria-hidden="true" />
          <div className="cta-band__copy">
            <h2 className="h2 h2--light">{title}</h2>
            <p className="lead lead--dark">{lead}</p>
          </div>
          <div className="cta-band__actions">{children}</div>
        </div>
      </div>
    </section>
  );
}
