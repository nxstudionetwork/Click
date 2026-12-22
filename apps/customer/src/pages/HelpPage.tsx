import { useEffect, useState } from 'react';
import type { HelpContact } from '@click/api';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../auth/AuthProvider';
import { EmptyState, ErrorState, Icon, Skeleton } from '../components/ui';
import { MoneyHead, Pill, Section, dateOf, iconFor } from '../features/money/parts';
import { api } from '../lib/api';
import { useT } from '../i18n';
import { withParts } from '../i18n/parts';
import type { Key } from '../i18n/en';

const QUICK: { label: Key; to: string; icon: Parameters<typeof Icon>[0]['name'] }[] = [
  { label: 'hp.q.order', to: '/help/new?category=order', icon: 'bag' },
  { label: 'hp.q.payment', to: '/help/new?category=payment', icon: 'card' },
  { label: 'hp.q.ride', to: '/help/new?category=ride', icon: 'ride' },
  { label: 'hp.q.booking', to: '/help/new?category=bookings', icon: 'ticket' },
  { label: 'hp.q.wallet', to: '/help/new?category=wallet', icon: 'wallet' },
  { label: 'hp.q.account', to: '/help/new?category=account', icon: 'shield' },
];
const OPEN = new Set(['open', 'in_progress', 'awaiting_customer', 'reopened']);
export const statusTone = (s: string) => (s === 'resolved' || s === 'closed' ? 'ok' : s === 'awaiting_customer' ? 'pending' : 'info');

/** Help & Support: answers first (searchable articles written from how Click. actually works), then a request that
 *  carries the order or booking it's about. */
export function HelpPage() {
  const { status } = useAuth();
  const t = useT();
  const home = useQuery({ queryKey: ['help', 'home'], queryFn: api.money.support.home });
  const tickets = useQuery({ queryKey: ['customer', 'support', 'list'], queryFn: () => api.money.support.list(), enabled: status === 'authenticated' });
  const [q, setQ] = useState('');
  const [term, setTerm] = useState('');
  useEffect(() => { const t = setTimeout(() => setTerm(q.trim()), 300); return () => clearTimeout(t); }, [q]);
  const search = useQuery({ queryKey: ['help', 'search', term], queryFn: () => api.money.support.search(term), enabled: term.length >= 2 });
  const [cat, setCat] = useState('');
  const open = tickets.data?.results.filter((t) => OPEN.has(t.status)) ?? [];

  return (
    <div className="mn-page">
      <MoneyHead title={t('hp.title')} />
      <div className="mn-search mn-search--lg"><Icon name="search" size={20} />
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('hp.search')} aria-label={t('hp.searchAria')} /></div>
      {term.length >= 2 && (
        <Section title={t('hp.results', { term })} id="mn-help-results">
          {!search.data ? <Skeleton height={100} /> : search.data.results.length === 0 ? (
            <EmptyState icon="help" title={t('hp.noMatch')} message={t('hp.noMatchHint')} action={<Link to="/help/new" className="btn btn--primary">{t('wal.contact')}</Link>} />
          ) : <ArticleList rows={search.data.results} />}
        </Section>
      )}

      {open.length > 0 && (
        <Section title={t('hp.open')} id="mn-open" action={<Link to="/help/tickets" className="mn-link small">{t('hp.allReq')}</Link>}>
          <ul className="mn-list">{open.slice(0, 3).map((tk) => (
            <li key={tk.id}><Link to={`/help/tickets/${tk.id}`} className="mn-row"><span className="mn-row__icon"><Icon name={iconFor(tk.category)} size={18} /></span>
              <span className="mn-row__text"><strong className="truncate">{tk.subject}</strong><span className="small mn-muted">{tk.reference} · {t('hp.updated', { date: dateOf(tk.lastUpdate) })}</span></span>
              <Pill tone={statusTone(tk.status)}>{tk.statusLabel}</Pill></Link></li>
          ))}</ul>
        </Section>
      )}

      <Section title={t('hp.quick')} id="mn-quick">
        <div className="mn-quick">{QUICK.map((x) => <Link key={x.label} to={x.to} className="mn-quick__item"><Icon name={x.icon} size={22} /><span>{t(x.label)}</span></Link>)}</div>
      </Section>

      {home.isError ? <ErrorState error={home.error} onRetry={() => home.refetch()} /> : !home.data ? <Skeleton height={240} /> : (
        <>
          <Section title={t('hp.popular')} id="mn-popular"><ArticleList rows={home.data.popular} /></Section>
          <Section title={t('hp.browse')} id="mn-cats">
            <div className="mn-chips mn-chips--wrap">
              {home.data.categories.filter((c) => c.articles > 0).map((c) => <button key={c.code} type="button" className="mn-chip" aria-pressed={cat === c.code} onClick={() => setCat(cat === c.code ? '' : c.code)}>
                <Icon name={iconFor(c.code)} size={15} />{c.label}</button>)}
            </div>
            {cat && (
              <>
                <ArticleList rows={home.data.articles.filter((a) => a.category === cat)} />
                <Link to={`/help/new?category=${cat}`} className="mn-row mn-row--card"><span className="mn-row__icon"><Icon name="send" size={18} /></span>
                  <span className="mn-row__text"><strong>{t('hp.still')}</strong><span className="small mn-muted">{t('hp.raiseAbout', { topic: home.data.categories.find((c) => c.code === cat)?.label ?? '' })}</span></span><Icon name="right" size={16} /></Link>
              </>
            )}
          </Section>
          <Section title={t('help.contactTitle')} id="mn-contact">
            <div className="mn-card mn-contact">
              <Link to="/help/new" className="btn btn--primary">{t('help.raise')}</Link>
              <p className="small mn-muted">{t('help.fastest')}</p>
              <ContactCard c={home.data.contact} />
            </div>
          </Section>
        </>
      )}
      {status === 'authenticated' && <Link to="/help/tickets" className="mn-row mn-row--card"><span className="mn-row__icon"><Icon name="history" size={18} /></span>
        <span className="mn-row__text"><strong>{t('hp.mine')}</strong><span className="small mn-muted">{tickets.data ? t('hp.total', { n: tickets.data.count ?? tickets.data.results.length }) : t('hp.allHint')}</span></span><Icon name="right" size={16} /></Link>}
    </div>
  );
}

function ArticleList({ rows }: { rows: { slug: string; title: string; summary: string; category: string }[] }) {
  return (
    <ul className="mn-list">{rows.map((a) => (
      <li key={a.slug}><Link to={`/help/articles/${a.slug}`} className="mn-row"><span className="mn-row__icon"><Icon name={iconFor(a.category)} size={18} /></span>
        <span className="mn-row__text"><strong>{a.title}</strong><span className="small mn-muted">{a.summary}</span></span><Icon name="right" size={16} /></Link></li>
    ))}</ul>
  );
}

/** Every configured way to reach Click.: quick actions first (call, WhatsApp, email), then the details. */
function ContactCard({ c }: { c: HelpContact }) {
  const t = useT();
  const mapLink = c.address ? `https://www.openstreetmap.org/search?query=${encodeURIComponent(c.address)}` : null;
  return (
    <>
      <div className="hc-actions">
        {c.phoneCallable && c.phoneDial && <a className="hc-action" href={`tel:${c.phoneDial}`}><Icon name="phone" size={20} /><span>{t('help.call')}</span></a>}
        {c.whatsappLink && <a className="hc-action hc-action--wa" href={c.whatsappLink} target="_blank" rel="noopener noreferrer"><Icon name="chat" size={20} /><span>{t('help.whatsapp')}</span></a>}
        {c.email && <a className="hc-action" href={`mailto:${c.email}`}><Icon name="send" size={20} /><span>{t('help.email')}</span></a>}
      </div>
      <dl className="mn-dl">
        {c.phone && <div><dt>{t('help.phone')}</dt><dd>{c.phoneCallable && c.phoneDial ? <a href={`tel:${c.phoneDial}`} className="mn-link">{c.phone}</a> : c.phone}</dd></div>}
        {c.whatsapp && c.whatsappLink && <div><dt>{t('help.whatsapp')}</dt><dd><a href={c.whatsappLink} target="_blank" rel="noopener noreferrer" className="mn-link">{c.whatsapp}</a></dd></div>}
        {c.email && <div><dt>{t('help.email')}</dt><dd><a href={`mailto:${c.email}`} className="mn-link">{c.email}</a></dd></div>}
        {c.hours && <div><dt>{t('help.hours')}</dt><dd>{c.hours}</dd></div>}
        {(c.company || c.address) && <div><dt>{t('help.office')}</dt><dd>{c.company && <strong>{c.company}</strong>}{c.company && c.address && <br />}
          {c.address && mapLink && <a href={mapLink} target="_blank" rel="noopener noreferrer" className="mn-link">{c.address}</a>}</dd></div>}
      </dl>
      {c.grievance && (
        <div className="hc-grievance">
          <strong>{t('help.grievance')}</strong>
          <p className="small mn-muted">{t('help.grievanceNote')}</p>
          <p className="small">{c.grievance.name && <>{c.grievance.name}<br /></>}
            {c.grievance.email && <a href={`mailto:${c.grievance.email}`} className="mn-link">{c.grievance.email}</a>}
            {c.grievance.phone && <><br /><a href={`tel:${c.grievance.phone}`} className="mn-link">{c.grievance.phone}</a></>}</p>
        </div>
      )}
      <p className="small mn-muted"><Icon name="alert" size={13} /> {withParts(t('help.emergency'), { number: <a href={`tel:${c.emergency}`} className="mn-link">{c.emergency}</a> })}</p>
    </>
  );
}
