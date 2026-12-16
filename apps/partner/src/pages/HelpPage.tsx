import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Icon } from '@click/ui';
import { AppShell } from '../components/AppShell';
import { SupportRequests } from '../features/account/SupportRequests';
import { canOpen } from '../lib/access';
import { http } from '../lib/api';
import { usePartnerSession } from '../session/PartnerSession';

const FAQ: { q: string; a: string }[] = [
  { q: 'How do I start receiving work?', a: 'Turn your status on from Home (Online, Open or Accepting). New work appears in “Action required” on Home and in your work tab. Click must have verified you and connected your listing first.' },
  { q: 'Why is my profile change not showing to customers?', a: 'Every change to your business profile, address or payout account is inspected by Click first. Customers keep seeing your current details until it’s approved. Track it under Business profile, or in Status & activity in the header.' },
  { q: 'How and when am I paid?', a: 'Customers pay Click. Click deducts the commission and fees in your agreement and pays the rest to your verified payout account on your settlement schedule. See Payments & payouts and your Wallet.' },
  { q: 'Can I change my prices or mark something unavailable?', a: 'Yes. Restaurants use Menu; other partners manage their listing from their work tools. Availability changes are immediate; Click checks new offers before customers see them.' },
  { q: 'How do I promote my business?', a: 'Use Click Buzz: post photos or a short video with a button to your listing. Click reviews each post, then customers see it in Buzz.' },
  { q: 'A document is expiring. What happens?', a: 'Upload the renewed details under Documents before it expires. An expired required document stops you going online until Click verifies the new one.' },
  { q: 'How do I report a problem with a customer or an order?', a: 'Open the order, booking or trip and use Report or Safety. For anything else, send a support request below; Click partner support replies in the app.' },
];

/** Partner help: answers first, then how to reach Click partner support (contacts come from the server). */
export function HelpPage() {
  const { partner } = usePartnerSession();
  const [query, setQuery] = useState('');
  const help = useQuery({
    queryKey: ['support', 'help'],
    queryFn: () => http.request<{ contact: { email: string; phone: string; phoneCallable: boolean } }>('/support/help', { auth: false }),
    staleTime: 600_000,
  });
  const q = query.trim().toLowerCase();
  const items = FAQ.filter((f) => !q || f.q.toLowerCase().includes(q) || f.a.toLowerCase().includes(q));
  const code = partner.state?.partner?.partnerCode;
  const c = help.data?.contact;
  return (
    <AppShell>
      <div className="page">
        <div className="page__head"><h1>Help & support</h1><p className="muted small">Partner support is separate from customer support.</p></div>
        <label className="field">
          <span className="visually-hidden">Search help</span>
          <input className="field__input" type="search" placeholder="Search help, e.g. payout" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <section className="mod">
          {items.length === 0 ? <p className="muted">No answers match. Contact support below.</p> : items.map((f) => (
            <details key={f.q} className="faq">
              <summary><strong>{f.q}</strong></summary>
              <p className="small">{f.a}</p>
            </details>
          ))}
        </section>
        {canOpen(partner.state, '/help/requests') && <SupportRequests />}
        <section className="mod">
          <h2 className="mod__title"><Icon name="help" size={18} />Contact Click partner support</h2>
          <p className="small muted">Have your Partner ID ready{code ? <>: <span className="mono">{code}</span></> : ''}.</p>
          {c ? (
            <div className="work__actions">
              {c.email && <a className="btn btn--outline btn--sm" href={`mailto:${c.email}?subject=${encodeURIComponent(`Partner support ${code ?? ''}`)}`}><Icon name="send" size={16} /> {c.email}</a>}
              {c.phone && c.phoneCallable && <a className="btn btn--outline btn--sm" href={`tel:${c.phone}`}><Icon name="phone" size={16} /> {c.phone}</a>}
            </div>
          ) : <p className="small muted">{help.isError ? 'Couldn’t load the support contacts.' : 'Loading…'}</p>}
        </section>
      </div>
    </AppShell>
  );
}
