import { tr } from '../i18n';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Icon } from '../components/ui';
import { BuzzMedia, KIND_ICON } from '../features/buzz/BuzzCard';
import { useBuzz } from '../features/buzz/useBuzz';
import { PostEngage, postId, useBuzzView } from '../features/buzz/PostEngage';
import { api } from '../lib/api';
import type { BuzzItem } from '@click/api';

/**
 * Click. Buzz: vertical instants. Each one is a real Click. record with exactly one action into the matching flow
 * (order, shop, book). Own full-screen layout, outside the normal header and bottom navigation.
 */
export function BuzzPage() {
  const buzz = useBuzz(30);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const feed = useRef<HTMLDivElement>(null);
  const start = params.get('item');
  const [onlySaved, setOnlySaved] = useState(false);
  const [savedIds, setSavedIds] = useState<Set<string>>(new Set());
  useEffect(() => { if (buzz.data) setSavedIds(new Set(buzz.data.results.filter((i) => i.engage?.saved).map((i) => i.id))); }, [buzz.data]);
  const items = (buzz.data?.results ?? []).filter((i) => !onlySaved || savedIds.has(i.id));
  const markSaved = (id: string, on: boolean) => setSavedIds((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });

  useEffect(() => {
    if (!start || !buzz.data) return;
    const el = feed.current?.querySelector<HTMLElement>(`[data-id="${CSS.escape(start)}"]`);
    el?.scrollIntoView({ block: 'start' });
  }, [start, buzz.data]);

  return (
    <div className="buzz-page" data-theme="buzz">
      <header className="buzz-page__head">
        <button className="icon-btn icon-btn--glass" aria-label={tr('common.back')} onClick={() => (window.history.length > 1 ? navigate(-1) : navigate('/'))}><Icon name="back" /></button>
        <h1><span>Click.</span> BUZZ</h1>
        <button type="button" className={`buzz-page__saved ${onlySaved ? 'is-on' : ''}`} aria-pressed={onlySaved} onClick={() => setOnlySaved((v) => !v)}>
          <Icon name="bookmark" size={16} />{onlySaved ? tr('orders.all') : tr('settings.saved')}{!onlySaved && savedIds.size > 0 && <b>{savedIds.size}</b>}
        </button>
      </header>

      {buzz.isPending ? (
        <div className="buzz-feed"><div className="buzz-slide"><div className="skeleton buzz-slide__card" /></div></div>
      ) : buzz.isError ? (
        <div className="buzz-page__state" role="alert">
          <h2>{tr('err.generic')}</h2><p>{tr('s.we_couldn_t_load_buzz_right_now')}</p>
          <button className="btn btn--buzz" onClick={() => buzz.refetch()}>{tr('common.retry')}</button>
        </div>
      ) : onlySaved && items.length === 0 ? (
        <div className="buzz-page__state">
          <h2>{tr('s.nothing_saved_yet')}</h2><p>{tr('s.tap_save_on_any_instant_to_keep_it_h')}</p>
          <button className="btn btn--buzz" onClick={() => setOnlySaved(false)}>{tr('s.see_all_instants')}</button>
        </div>
      ) : buzz.data.results.length === 0 ? (
        <div className="buzz-page__state">
          <h2>{tr('s.nothing_buzzing_yet')}</h2><p>{tr('s.offers_shows_and_new_places_will_app')}</p>
          <Link to="/explore" className="btn btn--buzz">{tr('s.explore_click')}</Link>
        </div>
      ) : (
        <div className="buzz-feed" ref={feed} aria-label={tr('s.buzz_instants')}>
          {items.map((item, i) => <Slide key={item.id} item={item} index={i} total={items.length} onSavedChange={(on) => markSaved(item.id, on)} />)}
          <div className="buzz-slide buzz-slide--end">
            <p>{tr('s.you_re_all_caught_up')}</p>
            <Link to="/" className="btn btn--buzz">{tr('s.back_to_home')}</Link>
          </div>
        </div>
      )}
    </div>
  );
}

/** One instant: like, save and share on every item; partner posts also show the featured item, can be reported, and count views and taps. */
function Slide({ item, index, total, onSavedChange }: { item: BuzzItem; index: number; total: number; onSavedChange: (saved: boolean) => void }) {
  const ref = useBuzzView(item);
  const id = postId(item);
  const it = item.post?.item;
  return (
    <article ref={ref} className="buzz-slide" data-id={item.id} aria-label={`${item.title}, ${index + 1} of ${total}`}>
      <div className="buzz-slide__card" data-theme={item.theme}>
        <BuzzMedia item={item} eager={index < 2} />
        <span className="buzz-slide__shade" aria-hidden="true" />
        <span className="buzz-card__tag"><Icon name={KIND_ICON[item.kind]} size={12} />{item.tag}</span>
        <PostEngage item={item} onSavedChange={onSavedChange} />
        <div className="buzz-slide__body">
          <span className="buzz-card__handle">@{item.source.handle}{item.kind === 'post' ? ` · ${item.source.name}` : ''}</span>
          <h2>{item.title}</h2>
          {item.body && <p>{item.body}</p>}
          {it && <p className="buzz-slide__item">{it.name} · ₹{Number(it.price).toFixed(0)}{!it.available && <strong> · Unavailable right now</strong>}</p>}
          {item.post?.offer && <p className="buzz-slide__item"><Icon name="tag" size={14} /> {item.post.offer}</p>}
          <Link to={item.action.path} className="btn btn--light buzz-slide__cta"
            onClick={() => { if (id) void api.buzz.event(id, 'click').catch(() => undefined); }}>{item.action.label} <Icon name="right" size={16} /></Link>
        </div>
      </div>
    </article>
  );
}
