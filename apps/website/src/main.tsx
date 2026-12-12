import { createRoot, hydrateRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { Root } from './Root';
import { captureAttribution } from './lib/attribution';
import './styles';

captureAttribution();

const el = document.getElementById('root')!;
const app = <Root router={BrowserRouter} />;
// Prerendered pages hydrate. If a host served another page's HTML for this URL (a SPA fallback), or in the dev server
// (empty root), render from scratch instead, so the markup never has to be patched over.
const here = location.pathname.replace(/\/$/, '') || '/';
if (el.firstElementChild && el.dataset.route === here) hydrateRoot(el, app);
else { el.replaceChildren(); createRoot(el).render(app); }
