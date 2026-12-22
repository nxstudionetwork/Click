import { StrictMode } from 'react';
import { LanguageProvider } from './i18n';
import { track } from './lib/analytics';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ApiError } from '@click/api';
import { App } from './App';
import { PageBoundary } from './components/layout/PageBoundary';
import { AuthProvider } from './auth/AuthProvider';
import { ConfirmProvider, ToastProvider } from './components/ui';
import { LocationProvider } from './location/LocationProvider';
import '@fontsource-variable/inter';
import './styles/tokens.css';
import './styles/base.css';
import '@click/ui/ui.css';
import './styles/ui.css';
import './styles/layout.css';
import './styles/features.css';
import './styles/onboarding.css';
import './styles/home.css';
import './styles/explore.css';
import './styles/profile.css';
import './styles/settings.css';
import './styles/service.css';
import './styles/ride.css';
import './styles/shop.css';
import './styles/showtime.css';
import './styles/groceries.css';
import './styles/parcel.css';
import './styles/pros.css';
import './styles/events.css';
import './styles/hotels.css';
import './styles/travel.css';
import './styles/bookings.css';
import './styles/buddy.css';
import './styles/money.css';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // Don't retry client errors (4xx); retry transient failures twice.
      retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
    },
  },
});

track('app_opened');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <LanguageProvider>
          <LocationProvider>
            <ToastProvider>
              <ConfirmProvider>
                <PageBoundary><App /></PageBoundary>
              </ConfirmProvider>
            </ToastProvider>
          </LocationProvider>
          </LanguageProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
