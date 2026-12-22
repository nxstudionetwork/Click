import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import { DeliveryTips, FreeDeliveryBar } from './DeliveryExtras';

function Notes() {
  const [note, setNote] = useState('Gate code 1234');
  return <><DeliveryTips note={note} onChange={setNote} /><output>{note}</output></>;
}

describe('Delivery extras', () => {
  it('instruction chips toggle their phrase in the note and keep what the customer typed', async () => {
    renderWithProviders(<Notes />);
    await userEvent.click(screen.getByRole('button', { name: 'Leave at the door' }));
    await userEvent.click(screen.getByRole('button', { name: 'Avoid calling' }));
    expect(screen.getByText('Gate code 1234 · Leave at the door · Avoid calling')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Leave at the door/ }));
    expect(screen.getByText('Gate code 1234 · Avoid calling')).toBeInTheDocument();
  });

  it('shows how much more unlocks free delivery, and nothing without a threshold', () => {
    const { rerender } = renderWithProviders(<FreeDeliveryBar subtotal="150" remaining="49" store="Green Basket" />);
    expect(screen.getByText(/more from Green Basket for free delivery/)).toBeInTheDocument();
    rerender(<FreeDeliveryBar subtotal="150" remaining={null} />);
    expect(screen.queryByText(/free delivery/)).toBeNull();
  });
});
