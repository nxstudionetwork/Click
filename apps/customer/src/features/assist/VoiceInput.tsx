import { tr } from '../../i18n';
import { useEffect, useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Button, Icon } from '../../components/ui';
import { api } from '../../lib/api';
import { useAuth } from '../../auth/AuthProvider';
import { useCapabilities } from './useCapabilities';
import { useRecorder } from './useRecorder';
import { speechSupported, useSpeech } from './useSpeech';

/**
 * Voice input. Uses Click.'s server speech provider when it is configured; otherwise the browser's own speech
 * recogniser (no keys, works signed in or out). Live words appear as the customer speaks; typing always works too.
 * It never pretends to have listened: unsupported browsers and blocked microphones say so plainly.
 */
export function VoiceInput({ onText, placeholder, listeningLabel = tr('s.p_listening'), busy = false, autoStart = true }: {
  onText: (text: string) => void; placeholder: string; listeningLabel?: string; busy?: boolean; autoStart?: boolean;
}) {
  const { status } = useAuth();
  const caps = useCapabilities();
  const [draft, setDraft] = useState('');
  const serverVoice = status === 'authenticated' && caps.data?.voice === true;

  const transcribe = useMutation({
    mutationFn: (audio: Blob) => api.customer.assistant.transcribe(audio),
    onSuccess: (r) => { if (r.text) onText(r.text); },
  });
  const rec = useRecorder((audio) => transcribe.mutate(audio));
  const speech = useSpeech(onText);

  const useServer = serverVoice;
  const listening = useServer ? rec.state === 'listening' : speech.state === 'listening';
  const available = useServer || speechSupported();

  // Opening the voice panel starts listening straight away (one tap, like any voice search).
  useEffect(() => {
    if (!autoStart || caps.isPending && status === 'authenticated') return;
    if (useServer) rec.start(); else if (speechSupported()) speech.start();
  }, [caps.isPending]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = () => {
    if (useServer) { if (listening) rec.stop(); else rec.start(); return; }
    if (listening) speech.stop(); else speech.start();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (draft.trim()) { onText(draft.trim()); setDraft(''); }
  };

  let note: string | null = null;
  const st = useServer ? rec.state : speech.state;
  if (!available) note = tr('s.k_this_browser_can_t_take_voice_input_ty');
  else if (st === 'denied') note = tr('s.k_microphone_access_is_blocked_allow_it');
  else if (st === 'nomatch') note = tr('s.k_didn_t_catch_that_tap_the_mic_and_try');
  else if (st === 'error' || transcribe.isError) note = tr('s.k_couldn_t_hear_that_clearly_try_again_o');

  return (
    <div className="voice">
      <button
        type="button" className={`voice__orb ${listening ? 'voice__orb--live' : ''} ${available ? '' : 'voice__orb--off'}`}
        style={{ ['--lvl' as string]: useServer ? rec.level : listening ? 0.35 : 0 }}
        disabled={!available || transcribe.isPending || busy} aria-pressed={listening}
        aria-label={listening ? tr('s.p_stop_listening') : available ? tr('s.p_start_speaking') : tr('s.p_voice_unavailable')}
        onClick={toggle}
      >
        <Icon name="mic" size={30} />
      </button>
      <p className="voice__status" role="status" aria-live="polite">
        {transcribe.isPending ? tr('s.p_understanding') : listening ? (speech.interim ? `“${speech.interim}”` : listeningLabel) : available ? tr('s.p_tap_to_speak') : ''}
      </p>
      {note && <p className="voice__note">{note}</p>}
      <form className="voice__type" onSubmit={submit}>
        <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={placeholder} aria-label={placeholder} maxLength={500} />
        <Button type="submit" size="sm" disabled={!draft.trim() || busy} loading={busy} aria-label={tr('s.send')}><Icon name="send" size={16} /></Button>
      </form>
    </div>
  );
}
