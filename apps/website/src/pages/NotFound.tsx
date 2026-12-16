import { Link } from 'react-router-dom';
import { ClickMark } from '@click/ui';

export function NotFoundPage() {
  return (
    <section className="page-hero page-hero--center">
      <div className="hero-glow" aria-hidden="true" />
      <div className="container nf">
        <ClickMark size={72} />
        <p className="eyebrow eyebrow--dark">Error 404</p>
        <h1 className="display">This page is one click too far.</h1>
        <p className="lead lead--dark">The page you’re looking for doesn’t exist or has moved.</p>
        <div className="hero-actions"><Link to="/" className="cta cta--amber">Back to home</Link><Link to="/contact" className="cta cta--ghost-dark">Contact us</Link></div>
      </div>
    </section>
  );
}
