import { Link } from 'react-router-dom';
import { Icon } from '@click/ui';
import { CtaBand, PageHero } from '../components/blocks';
import { FAQS, type Faq } from '../content/faq';

const GROUPS: Faq['group'][] = ['Using Click.', 'Account & security', 'Partners', 'Company'];
const slug = (g: string) => g.toLowerCase().replace(/[^a-z]+/g, '-').replace(/^-|-$/g, '');

export function FaqPage() {
  return (
    <>
      <PageHero eyebrow="FAQ" title="Questions, answered." lead="Everything people usually ask about Click. Can’t find yours? We’re one message away." />
      <section className="section">
        <div className="container faq-layout">
          <nav className="faq-nav" aria-label="FAQ topics">
            {GROUPS.map((g) => <a key={g} href={`#${slug(g)}`}>{g}</a>)}
          </nav>
          <div>
            {GROUPS.map((g) => (
              <section key={g} id={slug(g)} className="faq-group" aria-labelledby={`${slug(g)}-h`}>
                <h2 id={`${slug(g)}-h`} className="h3">{g}</h2>
                <div className="faq-list">
                  {FAQS.filter((f) => f.group === g).map((f) => (
                    <details key={f.q} className="faq"><summary>{f.q}<Icon name="plus" size={18} /></summary><p>{f.a}</p></details>
                  ))}
                </div>
              </section>
            ))}
          </div>
        </div>
      </section>
      <CtaBand title="Still have a question?" lead="Send it to the Click. team and we’ll get back to you by email.">
        <Link to="/contact" className="cta cta--amber">Contact us</Link>
      </CtaBand>
    </>
  );
}
