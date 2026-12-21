import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type InboxNotification, type NotificationGroup } from '@click/api';
import { BackBar } from '../components/layout/BackBar';
import { Button, ErrorState, Icon, Skeleton, useToast } from '../components/ui';
import { notificationKeys } from '../features/notifications/hooks';
import { groupByDay, iconFor, timeOf } from '../features/money/parts';
import { useI18n, tr } from '../i18n';
import type { Key } from '../i18n/en';
import { api } from '../lib/api';

const GROUPS: { id: '' | NotificationGroup; key: Key }[] = [
  { id: '', key: 'notif.all' }, { id: 'orders', key: 'notif.g.orders' }, { id: 'rides', key: 'notif.g.rides' }, { id: 'bookings', key: 'notif.g.bookings' },
  { id: 'payments', key: 'notif.g.payments' }, { id: 'wallet', key: 'notif.g.wallet' }, { id: 'offers', key: 'notif.g.offers' },
  { id: 'rewards', key: 'notif.g.rewards' }, { id: 'account', key: 'notif.g.account' },
];
/** Service colour per category, so a glance tells you what each notification is about. */
const THEME: Record<string, string> = {
  orders: 'food', deliveries: 'parcel', rides: 'ride', bookings: 'bookings', payments: 'wallet', wallet: 'wallet',
  offers: 'offers', rewards: 'rewards', support: 'services', system: 'default',
};

/**
 * Notifications: what Click. told you (Activity is what you did). Filter by type, search, open one to go straight to
 * the order / ride / booking it is about (opening marks it read). Choosing which types you get is in Settings.
 */
export function NotificationsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const { t, lang } = useI18n();
  const [params, setParams] = useSearchParams();
  // Day headings in the chosen language: Today / Yesterday / This week, then the month in that language.
  const dayText = (label: string, firstAt: string) => ({ Today: t('day.today'), Yesterday: t('day.yesterday'), 'This week': t('day.thisWeek') } as Record<string, string>)[label]
    ?? new Date(firstAt).toLocaleDateString(`${lang}-IN`, { timeZone: 'Asia/Kolkata', month: 'long', year: 'numeric' });
  const group = (params.get('group') ?? '') as '' | NotificationGroup;
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [q, setQ] = useState('');
  const [term, setTerm] = useState('');
  useEffect(() => { const id = setTimeout(() => setTerm(q.trim()), 300); return () => clearTimeout(id); }, [q]);
  // New notifications appear on their own while the page is open (and when you come back to it).
  const summary = useQuery({ queryKey: notificationKeys.summary, queryFn: api.money.notifications.summary, refetchInterval: 60_000, refetchOnWindowFocus: true });
  const list = useInfiniteQuery({
    queryKey: [...notificationKeys.all, 'list', group, unreadOnly, term],
    queryFn: ({ pageParam }) => api.money.notifications.list({ group, unread: unreadOnly, q: term || undefined, page: pageParam }),
    initialPageParam: 1, getNextPageParam: (l) => (l.hasNext ? l.page + 1 : undefined), refetchInterval: 60_000, refetchOnWindowFocus: true,
  });
  const rows = useMemo(() => list.data?.pages.flatMap((p) => p.results) ?? [], [list.data]);
  const refresh = () => qc.invalidateQueries({ queryKey: notificationKeys.all });
  const read = useMutation({ mutationFn: api.money.notifications.read, onSuccess: refresh });
  const unread = useMutation({ mutationFn: api.money.notifications.unread, onSuccess: refresh });
  const readAll = useMutation({
    mutationFn: () => api.money.notifications.readAll(group || undefined),
    onSuccess: (r) => { void refresh(); toast(r.updated ? t('notif.marked', { n: r.updated }) : t('notif.caughtUp')); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t('common.error'), 'error'),
  });
  const open = (n: InboxNotification) => {
    if (!n.isRead) read.mutate(n.id);
    if (n.linkPath) nav(n.linkPath);
  };
  const s = summary.data;
  const groupUnread = group ? s?.byGroup[group] ?? 0 : s?.unread ?? 0;

  return (
    <div className="nt-page">
      <BackBar fallback="/" />
      <header className="nt-head">
        <div>
          <h1>{t('notif.title')}</h1>
          <p className="small muted" aria-live="polite">{s ? (s.unread ? t('notif.unread', { n: s.unread > 99 ? '99+' : s.unread }) : t('notif.caughtUp')) : ' '}</p>
        </div>
        <div className="nt-head__actions">
          <button type="button" className="nt-head__btn" disabled={!groupUnread || readAll.isPending} onClick={() => readAll.mutate()}>
            <Icon name="check" size={16} /><span>{t('notif.markAll')}</span>
          </button>
          <Link to="/settings#notifications" className="nt-head__btn nt-head__btn--icon" aria-label={t('notif.settings')} title={t('notif.settings')}><Icon name="settings" size={18} /></Link>
        </div>
      </header>

      <div className="nt-tools">
        <div className="mn-search" role="search">
          <Icon name="search" size={18} />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('notif.search')} aria-label={t('notif.search')} />
          {q && <button type="button" className="gsearch__tool" aria-label={t('common.close')} onClick={() => setQ('')}><Icon name="close" size={16} /></button>}
        </div>
        <div className="nt-chips" role="tablist" aria-label={t('notif.title')}>
          {GROUPS.map((g) => {
            const n = g.id ? s?.byGroup[g.id] ?? 0 : s?.unread ?? 0;
            return (
              <button key={g.id || 'all'} type="button" role="tab" className="mn-chip" aria-selected={group === g.id}
                onClick={() => setParams(g.id ? { group: g.id } : {}, { replace: true })}>
                {g.id && <Icon name={iconFor(g.id)} size={15} />}{t(g.key)}{n > 0 && <span className="mn-chip__count">{n > 99 ? '99+' : n}</span>}
              </button>
            );
          })}
          <label className="mn-toggle nt-unread"><input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} /> {t('notif.unreadOnly')}</label>
        </div>
      </div>

      {list.isError ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : !list.data ? (
        <div className="nt-list">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} height={76} radius={18} />)}</div>
      ) : rows.length === 0 ? (
        <div className="nt-empty">
          <span className="nt-empty__icon"><Icon name="bell" size={26} /></span>
          <h2>{term ? t('notif.noMatch', { q: term }) : t('notif.caughtUp')}</h2>
          <p className="small muted">{t('notif.empty')}</p>
          {(term || unreadOnly || group) && <Button variant="outline" size="sm" onClick={() => { setQ(''); setUnreadOnly(false); setParams({}, { replace: true }); }}>{t('notif.all')}</Button>}
        </div>
      ) : (
        <>
          {groupByDay(rows, (n) => n.createdAt).map((g) => (
            <section key={g.label} className="nt-day" aria-label={dayText(g.label, g.rows[0]!.createdAt)}>
              <h2 className="nt-day__h">{dayText(g.label, g.rows[0]!.createdAt)}</h2>
              <ul className="nt-list">{g.rows.map((n) => (
                <li key={n.id} className={`nt-item ${n.isRead ? '' : 'is-unread'} ${n.priority === 'urgent' || n.priority === 'important' ? 'is-important' : ''}`} data-theme={THEME[n.category] ?? 'default'}>
                  <button type="button" className="nt-item__main" onClick={() => open(n)}>
                    <span className="nt-item__icon"><Icon name={iconFor(n.category)} size={18} /></span>
                    <span className="nt-item__text">
                      <strong>{n.title}</strong>
                      {n.body && <span className="nt-item__body">{n.body}</span>}
                      <span className="nt-item__time">{timeOf(n.createdAt)}</span>
                    </span>
                    {!n.isRead && <span className="nt-item__dot" aria-label={tr('s.unread')} />}
                    {n.linkPath && <Icon name="right" size={16} className="nt-item__chev" />}
                  </button>
                  <button type="button" className="nt-item__toggle" onClick={() => (n.isRead ? unread.mutate(n.id) : read.mutate(n.id))}
                    aria-label={`${n.isRead ? t('notif.markUnread') : t('notif.markRead')}: ${n.title}`}>
                    {n.isRead ? t('notif.markUnread') : t('notif.markRead')}
                  </button>
                </li>
              ))}</ul>
            </section>
          ))}
          {list.hasNextPage && <Button variant="secondary" block loading={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>{t('notif.loadMore')}</Button>}
        </>
      )}
    </div>
  );
}
