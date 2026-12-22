import { tr } from '../../i18n';
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import type { BuzzItem, BuzzReportReason } from '@click/api';
import { useAuth } from '../../auth/AuthProvider';
import { Button, Icon, Sheet, useToast } from '../../components/ui';
import { api } from '../../lib/api';

const REASONS: { value: BuzzReportReason; label: string }[] = [
  { value: 'misleading', get label() { return tr('s.k_misleading_or_false_offer'); } }, { value: 'spam', get label() { return tr('s.k_spam'); } },
  { value: 'offensive', get label() { return tr('s.k_offensive_or_harassing'); } }, { value: 'illegal', get label() { return tr('s.k_illegal_or_unsafe'); } }, { value: 'other', get label() { return tr('s.k_something_else'); } },
];

export const postId = (item: BuzzItem) => (item.kind === 'post' ? item.id.slice('post:'.length) : null);

/** Counts a view once the slide is mostly on screen (the server counts each viewer once a day). */
export function useBuzzView(item: BuzzItem) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const id = postId(item);
    const el = ref.current;
    if (!id || !el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(([e]) => {
      if (e?.isIntersecting) { void api.buzz.event(id, 'view').catch(() => undefined); io.disconnect(); }
    }, { threshold: 0.6 });
    io.observe(el);
    return () => io.disconnect();
  }, [item]);
  return ref;
}

/** Shares a Buzz item: the system share sheet where available, otherwise the link is copied. */
export async function shareBuzz(item: BuzzItem, toast: (m: string, t?: 'error') => void) {
  const url = `${window.location.origin}/buzz?item=${encodeURIComponent(item.id)}`;
  const text = `${item.title} on Click.`;
  try {
    if (navigator.share) { await navigator.share({ title: 'Click. Buzz', text, url }); return; }
    await navigator.clipboard.writeText(`${text} ${url}`);
    toast(tr('s.p_link_copied'));
  } catch (e) {
    if ((e as Error)?.name !== 'AbortError') toast(tr('s.p_couldnt_share_right_now'), 'error');
  }
}

/**
 * Like, save and share every Buzz instant; partner posts can also be reported. Counts are real reactions from the
 * server. Signed-out viewers are sent to sign in first (sharing works for everyone).
 */
export function PostEngage({ item, onSavedChange }: { item: BuzzItem; onSavedChange?: (saved: boolean) => void }) {
  const id = postId(item);
  const { status } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const [liked, setLiked] = useState(item.engage?.liked ?? false);
  const [likes, setLikes] = useState(item.engage?.likes ?? 0);
  const [saved, setSaved] = useState(item.engage?.saved ?? false);
  const [pop, setPop] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [reason, setReason] = useState<BuzzReportReason>('misleading');
  const [busy, setBusy] = useState(false);

  const signedIn = status === 'authenticated';
  const needAuth = () => navigate(`/login?next=${encodeURIComponent(`/buzz?item=${item.id}`)}`);

  async function toggle(kind: 'like' | 'save') {
    if (!signedIn) return needAuth();
    // Optimistic, then corrected by the server's answer.
    if (kind === 'like') { setLiked(!liked); setLikes(likes + (liked ? -1 : 1)); if (!liked) { setPop(true); setTimeout(() => setPop(false), 450); } }
    else setSaved(!saved);
    try {
      const r = id ? await (kind === 'like' ? api.buzz.like(id) : api.buzz.save(id)) : await api.buzz.itemReact(item.id, kind);
      if (kind === 'like') { setLiked(r.on); setLikes(r.count); } else { setSaved(r.on); onSavedChange?.(r.on); toast(r.on ? tr('s.p_saved_to_your_buzz') : tr('s.p_removed_from_saved')); }
      void qc.invalidateQueries({ queryKey: ['buzz'] });
    } catch {
      if (kind === 'like') { setLiked(liked); setLikes(likes); } else setSaved(saved);
      toast(tr('s.p_couldnt_update_that_try_again'), 'error');
    }
  }

  async function report() {
    if (!id) return;
    setBusy(true);
    try {
      await api.buzz.report(id, reason);
      toast(tr('s.p_thanks_click_will_review_this_post'));
      setReporting(false);
    } catch {
      toast(tr('s.p_couldnt_send_the_report_try_again'), 'error');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="buzz-engage">
      <button type="button" className={`buzz-engage__btn ${liked ? 'is-on' : ''} ${pop ? 'is-pop' : ''}`} aria-pressed={liked} aria-label={`${liked ? "Unlike" : "Like"}, ${likes} ${likes === 1 ? "like" : "likes"}`} onClick={() => void toggle('like')}>
        <Icon name="heart" size={26} /><span>{likes > 0 ? likes.toLocaleString('en-IN') : tr('s.p_like')}</span>
      </button>
      <button type="button" className={`buzz-engage__btn ${saved ? 'is-on is-saved' : ''}`} aria-pressed={saved} aria-label={saved ? tr('s.p_remove_from_saved') : tr('common.save')} onClick={() => void toggle('save')}>
        <Icon name="bookmark" size={26} /><span>{saved ? tr('settings.saved') : tr('common.save')}</span>
      </button>
      <button type="button" className="buzz-engage__btn" aria-label={tr('s.share')} onClick={() => void shareBuzz(item, toast)}>
        <Icon name="share" size={26} /><span>{tr('s.share')}</span>
      </button>
      {id && (
        <button type="button" className="buzz-engage__btn buzz-engage__btn--quiet" aria-label={tr('s.report_this_post')} onClick={() => (signedIn ? setReporting(true) : needAuth())}>
          <Icon name="alert" size={22} /><span>{tr('s.report')}</span>
        </button>
      )}
      {id && createPortal(<Sheet open={reporting} onClose={() => setReporting(false)} label={tr('s.report_this_post')}>
        <div className="buzz-report">
          <h2>{tr('s.report_this_post')}</h2>
          <fieldset>
            <legend className="muted">{tr('s.what_s_wrong_with_it')}</legend>
            {REASONS.map((r) => (
              <label key={r.value} className="buzz-report__opt">
                <input type="radio" name="buzz-reason" value={r.value} checked={reason === r.value} onChange={() => setReason(r.value)} /> {r.label}
              </label>
            ))}
          </fieldset>
          <Button block loading={busy} onClick={() => void report()}>{tr('s.send_report')}</Button>
        </div>
      </Sheet>, document.body)}
    </div>
  );
}
