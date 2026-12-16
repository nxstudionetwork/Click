import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '../../test/utils';

vi.mock('../../auth/AuthProvider', () => ({ useAuth: () => ({ status: 'authenticated', user: {} }) }));
vi.mock('../../lib/api', () => ({
  api: {
    customer: { wallet: vi.fn().mockResolvedValue({ balance: '150.00', topUpAvailable: false }) },
    money: { payments: { overview: vi.fn().mockResolvedValue({ onlineMethods: { available: true, testMode: true, where: '', note: '',
      methods: [{ code: 'upi', label: 'UPI' }, { code: 'card', label: 'Card' }] } }) } },
  },
}));
const { PayMethodPicker } = await import('./BookingPay');
const { api } = await import('../../lib/api');

function Harness({ total }: { total: string }) {
  const [m, setM] = useState<'wallet' | 'upi' | 'card' | 'netbanking'>('wallet');
  return <><PayMethodPicker total={total} value={m} onChange={setM} /><output>{m}</output></>;
}

describe('PayMethodPicker', () => {
  it('suggests an online method when the wallet can’t cover the total, and the customer can still choose', async () => {
    renderWithProviders(<Harness total="999.00" />);
    expect(await screen.findByText(/not enough for this/)).toBeInTheDocument();
    expect(await screen.findByRole('radio', { name: /UPI/ })).toBeChecked();
    await userEvent.click(screen.getByRole('radio', { name: /Card/ }));
    expect(screen.getByText('card')).toBeInTheDocument();
    expect(screen.getByText(/never sees or stores card numbers/)).toBeInTheDocument();
  });

  it('keeps the wallet when it covers the total', async () => {
    renderWithProviders(<Harness total="100.00" />);
    expect(await screen.findByText(/Balance ₹150/)).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /Click\. Wallet/ })).toBeChecked();
  });

  it('starts on the customer’s saved default method when it is offered', async () => {
    vi.mocked(api.money.payments.overview).mockResolvedValueOnce({ defaultMethod: 'card', onlineMethods: { available: true, testMode: true, where: '', note: '',
      methods: [{ code: 'upi', label: 'UPI' }, { code: 'card', label: 'Card' }] } } as never);
    renderWithProviders(<Harness total="100.00" />);
    expect(await screen.findByRole('radio', { name: /Card/ })).toBeChecked();
  });
});
