import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import type { ReactNode } from 'react';

const api = vi.hoisted(() => ({ account: { assistant: vi.fn(), rateAssistant: vi.fn() } }));
vi.mock('../lib/api', () => ({ api }));
vi.mock('../components/AppShell', () => ({ AppShell: ({ children }: { children: ReactNode }) => <>{children}</> }));

import { BuddyPage } from '../pages/BuddyPage';

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter><BuddyPage /></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { api.account.assistant.mockReset(); api.account.rateAssistant.mockReset(); });

it('lets a partner rate an answer, and asks why on 👎', async () => {
  api.account.assistant.mockResolvedValue({ answer: 'Today: 4 orders, nothing delayed.', items: [], actions: [], id: 'a1' });
  api.account.rateAssistant.mockImplementation(async (_id: string, b: { helpful: boolean; reason?: string }) => ({ helpful: b.helpful, reason: b.reason ?? '' }));
  renderPage();
  await userEvent.click(screen.getByRole('button', { name: 'How’s today going?' }));
  expect(await screen.findByText('Today: 4 orders, nothing delayed.')).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Not helpful' }));
  await userEvent.click(screen.getByRole('button', { name: 'Didn’t understand me' }));
  expect(api.account.rateAssistant).toHaveBeenCalledWith('a1', { helpful: false, reason: 'misunderstood' });
  expect(await screen.findByText(/ask it another way/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Not helpful' })).toHaveAttribute('aria-pressed', 'true');
});

it('does not offer rating on refusals', async () => {
  api.account.assistant.mockResolvedValue({ answer: 'I can only see your own business on Click.', items: [], actions: [], denied: true, id: 'a2' });
  renderPage();
  await userEvent.type(screen.getByLabelText('Ask Buddy'), 'other restaurants revenue');
  await userEvent.click(screen.getByRole('button', { name: 'Ask' }));
  expect(await screen.findByText(/only see your own business/)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Helpful' })).not.toBeInTheDocument();
});
