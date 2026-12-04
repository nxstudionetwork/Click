import type { JSX } from 'react';
import { Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { Seo } from './components/Seo';
import { AboutPage } from './pages/About';
import { AccountPage } from './pages/Account';
import { AuthPage } from './pages/auth/AuthPage';
import { ContactPage } from './pages/Contact';
import { DownloadPage } from './pages/Download';
import { FaqPage } from './pages/Faq';
import { HomePage } from './pages/Home';
import { PrivacyPage, TermsPage } from './pages/Legal';
import { NotFoundPage } from './pages/NotFound';
import { PartnersPage } from './pages/Partners';
import { SafetyPage } from './pages/Safety';
import { ServicesPage } from './pages/Services';

const SITE: [string, () => JSX.Element][] = [
  ['/', HomePage], ['/services', ServicesPage], ['/partners', PartnersPage], ['/safety', SafetyPage],
  ['/about', AboutPage], ['/download', DownloadPage], ['/faq', FaqPage], ['/contact', ContactPage],
  ['/privacy', PrivacyPage], ['/terms', TermsPage], ['/account', AccountPage],
];

export function App() {
  return (
    <>
      <Seo />
      <Routes>
        <Route path="/login" element={<AuthPage key="login" mode="login" />} />
        <Route path="/signup" element={<AuthPage key="signup" mode="signup" />} />
        {SITE.map(([path, Page]) => <Route key={path} path={path} element={<Layout><Page /></Layout>} />)}
        <Route path="*" element={<Layout><NotFoundPage /></Layout>} />
      </Routes>
    </>
  );
}
