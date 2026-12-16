import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { metaFor } from '../lib/seo';

/** Keeps the title and description right during client-side navigation (prerendered HTML already has them). */
export function Seo() {
  const { pathname } = useLocation();
  useEffect(() => {
    const meta = metaFor(pathname.replace(/\/$/, '') || '/');
    document.title = meta.title;
    document.querySelector('meta[name="description"]')?.setAttribute('content', meta.description);
  }, [pathname]);
  return null;
}
