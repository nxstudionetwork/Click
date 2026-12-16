import { StrictMode, type ReactNode } from 'react';
import { AuthProvider } from './auth/AuthProvider';
import { App } from './App';

export function Root({ router: Router }: { router: (p: { children: ReactNode }) => ReactNode }) {
  return (
    <StrictMode>
      <Router>
        <AuthProvider>
          <App />
        </AuthProvider>
      </Router>
    </StrictMode>
  );
}
