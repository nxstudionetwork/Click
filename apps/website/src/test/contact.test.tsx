import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { ApiError } from '@click/api';
import { ContactPage } from '../pages/Contact';
import { api } from '../lib/api';

vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ user: null, status: 'anonymous' }) }));
vi.mock('../lib/api', () => ({
  api: { site: { topics: vi.fn(() => Promise.reject(new Error('offline'))), sendEnquiry: vi.fn() } },
}));

const send = api.site.sendEnquiry as unknown as ReturnType<typeof vi.fn>;
const page = (url = '/contact') => render(<MemoryRouter initialEntries={[url]}><ContactPage /></MemoryRouter>);

async function fill(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(/^Name/), 'Asha Rao');
  await user.type(screen.getByLabelText(/^Email/), 'asha@example.com');
  await user.type(screen.getByLabelText(/^Phone/), '98765 43210');
  await user.selectOptions(screen.getByLabelText(/^Type/), 'become_partner');
  await user.type(screen.getByLabelText(/^Message/), 'I run a bakery in Hyderabad and want to join.');
  await user.click(screen.getByRole('checkbox'));
}

beforeEach(() => { send.mockReset(); Element.prototype.scrollIntoView = vi.fn(); });

// These tests type a lot; give them room on a busy machine.
describe('Contact form', { timeout: 30_000 }, () => {
  it('shows every required-field error and sends nothing', async () => {
    const user = userEvent.setup();
    page();
    await user.click(screen.getByRole('button', { name: /send message/i }));
    expect(screen.getByText('Enter your name.')).toBeInTheDocument();
    expect(screen.getByText('Enter your email so we can reply.')).toBeInTheDocument();
    expect(screen.getByText('Choose what your message is about.')).toBeInTheDocument();
    expect(screen.getByText('Write your message.')).toBeInTheDocument();
    expect(screen.getByText('Please agree so we can reply to you.')).toBeInTheDocument();
    expect(screen.getByLabelText(/^Name/)).toHaveFocus();
    expect(send).not.toHaveBeenCalled();
  });

  it('rejects an invalid email and phone', async () => {
    const user = userEvent.setup();
    page();
    await user.type(screen.getByLabelText(/^Email/), 'asha@example');
    await user.type(screen.getByLabelText(/^Phone/), '12345');
    await user.tab();
    expect(screen.getByText(/valid email address/)).toBeInTheDocument();
    expect(screen.getByText(/valid phone number/)).toBeInTheDocument();
  });

  it('offers the agreed types and preselects one from the link', () => {
    page('/contact?topic=careers');
    const select = screen.getByLabelText(/^Type/) as HTMLSelectElement;
    expect(select.value).toBe('careers');
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toContain('Want to be a Partner');
  });

  it('sends a valid message and shows the reference', async () => {
    send.mockResolvedValue({ reference: 'WEB-TEST123', received: true });
    const user = userEvent.setup();
    page();
    await fill(user);
    await user.click(screen.getByRole('button', { name: /send message/i }));
    expect(await screen.findByText('Message received')).toBeInTheDocument();
    expect(screen.getByText('WEB-TEST123')).toBeInTheDocument();
    expect(send).toHaveBeenCalledWith(expect.objectContaining({ topic: 'become_partner', name: 'Asha Rao', phone: '98765 43210', consent: true }));
  });

  it('keeps the message and explains when sending fails', async () => {
    send.mockRejectedValue(new ApiError(0, { code: 'network_error', message: 'offline' }));
    const user = userEvent.setup();
    page();
    await fill(user);
    await user.click(screen.getByRole('button', { name: /send message/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/couldn’t reach Click/);
    expect(screen.getByLabelText(/^Message/)).toHaveValue('I run a bakery in Hyderabad and want to join.');
  });
});
