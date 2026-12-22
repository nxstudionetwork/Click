import { tr } from '../i18n';
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { BuddyMark } from '../components/shell/BuddyMark';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, type BuddyAttachment, type BuddyConversation } from '@click/api';
import { useAuth } from '../auth/AuthProvider';
import { Icon, Sheet, Skeleton, useConfirm } from '../components/ui';
import { useCapabilities } from '../features/assist/useCapabilities';
import { useRecorder } from '../features/assist/useRecorder';
import { speechSupported, useSpeech } from '../features/assist/useSpeech';
import { ConfirmCard, MessageView, QUICK } from '../features/buddy/parts';
import { useBuddyChat } from '../features/buddy/useBuddyChat';
import { track } from '../lib/analytics';
import { api } from '../lib/api';
import { useDeliveryLocation } from '../location/LocationProvider';

const desktopEnter = () => typeof window !== 'undefined' && window.matchMedia?.('(pointer: fine)').matches;

/**
 * Buddy MAN — Click.'s conversational workspace (its own layout: no Click header or bottom navigation; the Home icon
 * returns to Click). Conversations are stored on the server and only ever shown again, never re-run. Buddy answers
 * from real Click data, runs safe actions through the server's action layer, and asks before anything that needs a
 * confirmation. It never pays: payments happen in Click.'s normal checkout.
 */
export function BuddyPage() {
  const { status } = useAuth();
  const navigate = useNavigate();
  const confirm = useConfirm();
  useEffect(() => { track('buddy_opened'); }, []);
  const [sp, setSp] = useSearchParams();
  const cid = sp.get('c');
  const chat = useBuddyChat('man', cid, (id) => setSp({ c: id }, { replace: true }));
  const [draft, setDraft] = useState('');
  const [historyOpen, setHistoryOpen] = useState(false);
  const [attachOpen, setAttachOpen] = useState(false);
  const [attachment, setAttachment] = useState<(BuddyAttachment & { label: string }) | null>(null);
  const [online, setOnline] = useState(typeof navigator === 'undefined' ? true : navigator.onLine);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const caps = useCapabilities();
  const transcribe = useMutation({
    mutationFn: (audio: Blob) => api.customer.assistant.transcribe(audio),
    onSuccess: (r) => { if (r.text) { api.buddy.track('voice_success'); chat.send(r.text, { viaVoice: true }); } },
    onError: () => api.buddy.track('voice_failed'),
  });
  const rec = useRecorder((audio) => transcribe.mutate(audio));
  const serverVoice = caps.data?.voice === true;
  // Click.'s speech service when configured, otherwise the browser's own recogniser.
  const speech = useSpeech((t) => { api.buddy.track('voice_success'); chat.send(t, { viaVoice: true }); });
  const voiceOn = serverVoice || speechSupported();
  const listening = rec.state === 'listening' || speech.state === 'listening';

  useEffect(() => { endRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' }); }, [chat.messages.length, chat.busy, chat.pending]);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    window.addEventListener('online', on); window.addEventListener('offline', off);
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off); };
  }, []);
  useEffect(() => { if (rec.state === 'denied') api.buddy.track('mic_denied'); }, [rec.state]);
  // A question handed over from search / GO ("?q=") is sent once.
  const q0 = sp.get('q');
  useEffect(() => {
    if (q0 && status === 'authenticated') {
      // "Ask Buddy about this order / booking": the item rides along as an attachment the server checks is yours.
      const [kind, aid] = (sp.get('att') ?? '').split(':');
      const att = kind && aid && ['order', 'hotel_booking', 'service_booking', 'event_booking', 'parcel'].includes(kind)
        ? { kind: kind as BuddyAttachment['kind'], id: aid } : null;
      setSp(cid ? { c: cid } : {}, { replace: true });
      chat.send(q0, { attachment: att });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q0, status]);
  useEffect(() => { const t = inputRef.current; if (t) { t.style.height = 'auto'; t.style.height = `${Math.min(160, t.scrollHeight)}px`; } }, [draft]);

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (!draft.trim() || chat.busy) return;
    chat.send(draft, { attachment: attachment ? { kind: attachment.kind, id: attachment.id } : null });
    setDraft(''); setAttachment(null);
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && desktopEnter()) { e.preventDefault(); submit(); }
  };
  const newChat = async () => {
    if ((draft.trim() || chat.pending) && !(await confirm({ get title() { return tr('s.k_start_a_new_chat'); }, message: chat.pending ? tr('s.p_the_action_waiting_for_your_ok') : tr('s.p_your_unsent_message_will_be_cleared'), confirmLabel: tr('s.new_chat') }))) return;
    chat.reset(); setDraft(''); setAttachment(null); setSp({}, { replace: true }); inputRef.current?.focus();
  };
  const open = (c: BuddyConversation) => { setHistoryOpen(false); setSp({ c: c.id }, { replace: true }); chat.load(c.id); };

  if (status !== 'authenticated') {
    return (
      <div className="bd-page" data-theme="buddy">
        <div className="bd-gate"><BuddyMark size={30} /><h1>Buddy</h1><p>{tr('s.sign_in_so_buddy_can_use_your_addres')}</p>
          {/* Keep the question (e.g. one asked on the Click. website) so Buddy answers it right after sign-in. */}
          {sp.get('q') && <p className="small">After you sign in, Buddy will answer: “{sp.get('q')}”</p>}
          <Link to={`/login?next=${encodeURIComponent(`/buddy${sp.get('q') ? `?q=${encodeURIComponent(sp.get('q')!)}` : ''}`)}`} className="bd-btn">{tr('common.signIn')}</Link><Link to="/" className="bd-link small">{tr('s.back_to_click')}</Link></div>
      </div>
    );
  }

  return (
    <div className="bd-page" data-theme="buddy">
      <header className="bd-header">
        <div className="bd-brand"><BuddyMark size={30} /><span><strong>Buddy</strong>{chat.title && <span className="small bd-muted">{chat.title}</span>}</span></div>
        <nav className="bd-header__acts" aria-label="Buddy">
          <button type="button" className="bd-icon" onClick={newChat} aria-label={tr('s.new_chat')} title={tr('s.new_chat')}><Icon name="plus" size={20} /></button>
          <button type="button" className="bd-icon" onClick={() => navigate('/')} aria-label="Click. Home" title={tr('nav.home')}><Icon name="home" size={20} /></button>
          <button type="button" className="bd-icon" onClick={() => setHistoryOpen(true)} aria-label={tr('s.recent_chats')} title={tr('s.recent_chats')}><Icon name="history" size={20} /></button>
        </nav>
      </header>
      {!online && <div className="bd-banner" role="status"><Icon name="alert" size={14} /> {tr('s.you_re_offline_buddy_will_answer_whe')}</div>}

      <main className="bd-main" aria-live="polite">
        {chat.loading ? <div className="bd-stream"><Skeleton height={60} /><Skeleton height={120} /></div> : chat.messages.length === 0 ? (
          <section className="bd-welcome">
            <BuddyMark size={72} />
            <h1>{tr('s.hi_i_m_buddy')}</h1>
            <p>{tr('s.what_would_you_like_to_do_with_click')}</p>
            <div className="bd-quick">{QUICK.map((x) => (
              <button key={x.label} type="button" className="bd-quickbtn" onClick={() => chat.send(x.prompt)}><Icon name={x.icon} size={18} /> {x.label}</button>
            ))}</div>
            <p className="small bd-muted"><Icon name="shield" size={12} /> {tr('s.buddy_uses_click_data_only_asks_befo')}</p>
          </section>
        ) : (
          <div className="bd-stream">
            {chat.messages.map((m) => (
              <MessageView key={m.id} m={m} acting={chat.acting} onPrompt={(t) => chat.send(t)} onAction={(a) => chat.runAction(a.action, a.args, a.label)} act={chat.runAction} />
            ))}
            {chat.busy && <div className="bd-msg bd-msg--buddy"><span className="bd-avatar bd-avatar--live" aria-hidden="true" /><div className="bd-thinking" aria-label={tr('s.buddy_is_thinking')}><span /><span /><span /> <span className="small bd-muted">Checking Click…</span></div></div>}
            {chat.pending && <ConfirmCard p={chat.pending} busy={chat.acting} onDecide={(d) => chat.decide(d)} />}
            {chat.error && (
              <div className="bd-error" role="alert"><Icon name="alert" size={16} /><span>{chat.error.message}</span>
                {chat.error.text && <button type="button" className="bd-chip" onClick={chat.retry}>{tr('s.retry')}</button>}
                <button type="button" className="bd-x" aria-label={tr('s.dismiss')} onClick={() => chat.setError(null)}><Icon name="close" size={14} /></button></div>
            )}
            <div ref={endRef} />
          </div>
        )}
      </main>

      <form className="bd-input" onSubmit={submit}>
        {attachment && <div className="bd-attached small"><Icon name="pin" size={12} /> {attachment.label}<button type="button" aria-label={tr('s.remove_attachment')} onClick={() => setAttachment(null)}><Icon name="close" size={12} /></button></div>}
        {(rec.state === 'denied' || speech.state === 'denied' || rec.state === 'unsupported' || transcribe.isError || speech.state === 'nomatch' || speech.state === 'error') && (
          <p className="bd-voicenote small" role="status">{rec.state === 'denied' || speech.state === 'denied' ? tr('s.p_microphone_access_is_blocked_allow_it_2') : rec.state === 'unsupported' ? tr('s.p_this_browser_cant_record_audio') : speech.state === 'nomatch' ? tr('s.k_didn_t_catch_that_tap_the_mic_and_try') : tr('s.p_couldnt_hear_that_clearly_try_again')}</p>
        )}
        <div className="bd-input__bar">
          <button type="button" className="bd-icon" aria-label={tr('s.attach_click_context')} onClick={() => setAttachOpen(true)}><Icon name="pin" size={20} /></button>
          <textarea ref={inputRef} rows={1} value={draft} maxLength={2000} placeholder={listening ? (speech.interim || 'Listening…') : transcribe.isPending ? tr('s.p_understanding') : tr('s.p_ask_buddy_anything')}
            aria-label={tr('s.ask_buddy_anything')} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} />
          <button type="button" className={`bd-icon bd-mic${listening ? ' is-live' : ''}`} style={{ ['--lvl' as string]: serverVoice ? rec.level : listening ? 0.35 : 0 }}
            disabled={!voiceOn || transcribe.isPending || chat.busy} aria-pressed={listening}
            aria-label={!voiceOn ? tr('s.p_voice_isnt_available_in_this_browser') : listening ? tr('s.p_stop_listening') : tr('s.p_speak_to_buddy')}
            title={!voiceOn ? tr('s.p_this_browser_cant_take_voice_input') : undefined}
            onClick={() => {
              if (rec.state === 'listening') rec.stop(); else if (speech.state === 'listening') speech.stop();
              else { api.buddy.track('voice_started'); if (serverVoice) rec.start(); else speech.start(); }
            }}>
            <Icon name="mic" size={20} />
          </button>
          {chat.busy ? <button type="button" className="bd-send bd-send--stop" onClick={chat.stop} aria-label={tr('s.stop')}><span /></button>
            : <button type="submit" className="bd-send" disabled={!draft.trim()} aria-label={tr('s.send')}><Icon name="send" size={18} /></button>}
        </div>
      </form>

      <AttachSheet open={attachOpen} onClose={() => setAttachOpen(false)} onPick={(a) => { setAttachment(a); setAttachOpen(false); inputRef.current?.focus(); }}
        imageOn={caps.data?.visualSearch === true} />
      <HistoryPanel open={historyOpen} onClose={() => setHistoryOpen(false)} onOpen={open} currentId={chat.id} onDeleted={(id) => { if (id === chat.id) { chat.reset(); setSp({}, { replace: true }); } }} />
    </div>
  );
}

function AttachSheet({ open, onClose, onPick, imageOn }: { open: boolean; onClose: () => void; onPick: (a: BuddyAttachment & { label: string }) => void; imageOn: boolean }) {
  const { addresses } = useDeliveryLocation();
  const orders = useQuery({ queryKey: ['buddy', 'attach', 'orders'], queryFn: () => api.customer.orders.list(), enabled: open });
  const stays = useQuery({ queryKey: ['buddy', 'attach', 'hotels'], queryFn: () => api.hotels.bookings('upcoming'), enabled: open });
  const services = useQuery({ queryKey: ['buddy', 'attach', 'services'], queryFn: () => api.services.bookings('active'), enabled: open });
  const events = useQuery({ queryKey: ['buddy', 'attach', 'events'], queryFn: () => api.eventHub.bookings('active'), enabled: open });
  const items: (BuddyAttachment & { label: string; detail: string; icon: string })[] = [
    ...(orders.data?.results ?? []).slice(0, 4).map((o) => ({ kind: 'order' as const, id: o.id, label: `Order ${o.number}`, detail: o.store.name, icon: 'receipt' })),
    ...(stays.data?.results ?? []).slice(0, 3).map((b) => ({ kind: 'hotel_booking' as const, id: b.id, label: `Stay ${b.number}`, detail: b.property.name, icon: 'hotel' })),
    ...(services.data?.results ?? []).slice(0, 3).map((b) => ({ kind: 'service_booking' as const, id: b.id, label: `Service ${b.number}`, detail: b.job.name, icon: 'wrench' })),
    ...(events.data?.results ?? []).slice(0, 3).map((b) => ({ kind: 'event_booking' as const, id: b.id, label: `Event ${b.number}`, detail: b.title, icon: 'gift' })),
    ...addresses.slice(0, 3).map((a) => ({ kind: 'address' as const, id: a.id, label: `Address: ${a.label}`, detail: a.line1, icon: 'pin' })),
  ];
  return (
    <Sheet open={open} onClose={onClose} label={tr('s.attach')}>
      <div className="bd-sheet">
        <h2>{tr('s.attach_to_your_message')}</h2>
        <p className="small bd-muted">{tr('s.point_buddy_at_one_of_your_click_ite')}</p>
        {orders.isPending ? <Skeleton height={120} /> : items.length === 0 ? <p className="small">{tr('s.nothing_to_attach_yet')}</p> : (
          <ul className="bd-attachlist">{items.map((it) => (
            <li key={`${it.kind}-${it.id}`}><button type="button" onClick={() => onPick({ kind: it.kind, id: it.id, label: it.label })}>
              <Icon name={it.icon as never} size={18} /><span><strong>{it.label}</strong><span className="small bd-muted">{it.detail}</span></span></button></li>
          ))}</ul>
        )}
        <div className="bd-attach-off small"><Icon name="camera" size={16} /> {imageOn ? tr('s.p_photo_search_lives_in_click_search') : tr('s.p_photos_and_documents_image_understanding_isnt')}</div>
      </div>
    </Sheet>
  );
}

function HistoryPanel({ open, onClose, onOpen, currentId, onDeleted }: {
  open: boolean; onClose: () => void; onOpen: (c: BuddyConversation) => void; currentId: string | null; onDeleted: (id: string) => void;
}) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [archived, setArchived] = useState(false);
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null);
  const list = useInfiniteQuery({
    queryKey: ['buddy', 'conversations', archived], initialPageParam: 1, enabled: open,
    queryFn: ({ pageParam }) => api.buddy.conversations(archived, pageParam), getNextPageParam: (l, all) => (l.hasMore ? all.length + 1 : undefined),
  });
  const edit = useMutation({
    mutationFn: ({ id, body }: { id: string; body: { title?: string; archived?: boolean } }) => api.buddy.edit(id, body),
    onSuccess: () => { setRenaming(null); qc.invalidateQueries({ queryKey: ['buddy', 'conversations'] }); },
  });
  const del = useMutation({ mutationFn: (id: string) => api.buddy.remove(id), onSuccess: (_, id) => { onDeleted(id); qc.invalidateQueries({ queryKey: ['buddy', 'conversations'] }); } });
  const rows = list.data?.pages.flatMap((p) => p.results) ?? [];
  return (
    <Sheet open={open} onClose={onClose} label={tr('s.recent_chats')} variant="full">
      <div className="bd-sheet bd-history">
        <div className="bd-history__head"><h2>{tr('s.recent_chats')}</h2>
          <button type="button" className="bd-chip" aria-pressed={archived} onClick={() => setArchived(!archived)}>{archived ? tr('s.p_show_recent') : tr('s.p_show_archived')}</button></div>
        {list.isError ? <p className="small">{list.error instanceof ApiError ? list.error.message : tr('s.p_couldnt_load_chats')} <button type="button" className="bd-link" onClick={() => list.refetch()}>{tr('s.retry')}</button></p>
          : list.isPending ? <Skeleton height={200} /> : rows.length === 0 ? <p className="small bd-muted">{archived ? tr('s.p_no_archived_chats') : tr('s.p_your_chats_will_appear_here')}</p> : (
            <ul className="bd-convs">{rows.map((c) => (
              <li key={c.id} className={c.id === currentId ? 'is-current' : ''}>
                {renaming?.id === c.id ? (
                  <form className="bd-rename" onSubmit={(e) => { e.preventDefault(); if (renaming.title.trim()) edit.mutate({ id: c.id, body: { title: renaming.title } }); }}>
                    <input value={renaming.title} maxLength={80} autoFocus aria-label={tr('s.chat_name')} onChange={(e) => setRenaming({ id: c.id, title: e.target.value })} />
                    <button type="submit" className="bd-chip bd-chip--primary">{tr('common.save')}</button><button type="button" className="bd-chip" onClick={() => setRenaming(null)}>{tr('common.cancel')}</button>
                  </form>
                ) : (
                  <button type="button" className="bd-conv" onClick={() => onOpen(c)}>
                    <strong>{c.title}</strong><span className="small bd-muted">{c.preview}</span>
                    <span className="bd-conv__meta small">{c.topic && <span className="bd-tag">{c.topic}</span>}{new Date(c.updatedAt).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}</span>
                  </button>
                )}
                {renaming?.id !== c.id && (
                  <div className="bd-conv__acts">
                    <button type="button" className="bd-x" aria-label={`Rename ${c.title}`} onClick={() => setRenaming({ id: c.id, title: c.title })}><Icon name="edit" size={14} /></button>
                    <button type="button" className="bd-x" aria-label={`${archived ? tr('s.p_unarchive') : tr('s.p_archive')} ${c.title}`} onClick={() => edit.mutate({ id: c.id, body: { archived: !archived } })}><Icon name="download" size={14} /></button>
                    <button type="button" className="bd-x" aria-label={`Delete ${c.title}`} onClick={async () => { if (await confirm({ get title() { return tr('s.k_delete_this_chat'); }, message: tr('s.p_it_cant_be_restored'), confirmLabel: tr('s.delete'), danger: true })) del.mutate(c.id); }}><Icon name="close" size={14} /></button>
                  </div>
                )}
              </li>
            ))}</ul>
          )}
        {list.hasNextPage && <button type="button" className="bd-chip" onClick={() => list.fetchNextPage()}>{tr('notif.loadMore')}</button>}
      </div>
    </Sheet>
  );
}
