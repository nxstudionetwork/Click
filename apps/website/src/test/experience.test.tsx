import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { VoicesSection } from '../components/Voices';
import { TeamGrid } from '../components/TeamGrid';
import { PartnerMarquee } from '../components/PartnerMarquee';
import { ClickFilm } from '../components/ClickFilm';
import { BuddySection } from '../components/Buddy';
import { TEAM } from '../content/team';
import { PARTNER_TYPES } from '../content/partners';
import { CUSTOMER } from '../lib/config';
import { api } from '../lib/api';

vi.mock('../auth/AuthProvider', () => ({ initials: (n: string) => n.split(' ').map((p) => p[0]).join('').slice(0, 2).toUpperCase() }));
vi.mock('../lib/api', () => ({ api: { site: { voices: vi.fn() } } }));
const voices = api.site.voices as unknown as ReturnType<typeof vi.fn>;
const wrap = (ui: React.ReactNode) => render(<MemoryRouter>{ui}</MemoryRouter>);

describe('Voices of Click.', () => {
  it('shows only published voices from the API (first name and city)', async () => {
    voices.mockResolvedValue({ voices: [{ name: 'Asha', context: 'Customer, Hyderabad', quote: 'Dinner and a cab from one app.', rating: 5 }] });
    wrap(<VoicesSection />);
    expect(await screen.findByText('Dinner and a cab from one app.')).toBeInTheDocument();
    expect(screen.getByText('Customer, Hyderabad')).toBeInTheDocument();
    expect(screen.getByLabelText('Rated 5 out of 5')).toBeInTheDocument();
  });

  it('invites real stories instead of inventing any when there are none', async () => {
    voices.mockResolvedValue({ voices: [] });
    wrap(<VoicesSection />);
    await waitFor(() => expect(voices).toHaveBeenCalled());
    expect(screen.getByText('Your story could be the first one here.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Share your experience/ })).toHaveAttribute('href', '/contact?topic=feedback');
    expect(document.querySelector('blockquote')).toBeNull();
  });
});

describe('Team', () => {
  it('opens a profile with the person’s details and moves between people', async () => {
    const user = userEvent.setup();
    wrap(<TeamGrid people={TEAM} />);
    await user.click(screen.getByRole('button', { name: new RegExp(TEAM[0]!.name) }));
    const dialog = document.querySelector('dialog')!;
    expect(dialog).toHaveAttribute('open');
    expect(within(dialog).getByRole('heading', { name: TEAM[0]!.name })).toBeInTheDocument();
    expect(within(dialog).getByText(TEAM[0]!.line)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: new RegExp(`Next: ${TEAM[1]!.name}`) }));
    expect(within(dialog).getByRole('heading', { name: TEAM[1]!.name })).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(dialog).not.toHaveAttribute('open');
  });
});

describe('Home page additions', () => {
  it('scrolls kinds of business (not invented brands) until real partners are added', () => {
    wrap(<PartnerMarquee />);
    const list = screen.getByLabelText('Kinds of partner businesses');
    PARTNER_TYPES.forEach((t) => expect(within(list).getAllByText(t.name).length).toBeGreaterThan(0));
  });

  it('plays the film with chapter controls', async () => {
    const user = userEvent.setup();
    wrap(<ClickFilm />);
    expect(screen.getByRole('heading', { name: 'Click. in 30 seconds.' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Scene 4:/ }));
    expect(screen.getByRole('button', { name: /Scene 4:/ })).toHaveAttribute('aria-current', 'step');
  });

  it('sends a question asked on the website to Buddy in the app', async () => {
    const user = userEvent.setup();
    const assign = vi.fn();
    Object.defineProperty(window, 'location', { value: { ...window.location, assign }, writable: true });
    wrap(<BuddySection />);
    await user.type(screen.getByLabelText('Ask Buddy'), 'Hotels in Mumbai this weekend');
    await user.click(screen.getByRole('button', { name: 'Ask Buddy in the Click. app' }));
    expect(assign).toHaveBeenCalledWith(`${CUSTOMER.buddy}?q=Hotels%20in%20Mumbai%20this%20weekend`);
  });
});
