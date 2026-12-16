import { useEffect, useRef } from 'react';
import type { PartnerHome } from '@click/api';
import { canOpen } from '../../lib/access';
import { usePartnerSession } from '../../session/PartnerSession';
import { useSettings } from './queries';

/** A short two-tone chime (Web Audio, no file to load). Browsers only allow it after the partner has interacted. */
function chime() {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    [880, 1320].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, ctx.currentTime + i * 0.16);
      gain.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + i * 0.16 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.16 + 0.15);
      osc.connect(gain).connect(ctx.destination);
      osc.start(ctx.currentTime + i * 0.16);
      osc.stop(ctx.currentTime + i * 0.16 + 0.16);
    });
    window.setTimeout(() => void ctx.close(), 600);
  } catch {
    /* no audio available */
  }
}

/** Plays the chime when new work needs the partner while the app is open, if "Sound for new work" is on in Settings. */
export function useNewWorkChime(home: PartnerHome | undefined) {
  const { partner } = usePartnerSession();
  // Staff can't read the business settings; the chime stays on for them.
  const settings = useSettings(canOpen(partner.state, '/settings'));
  const last = useRef<number | null>(null);
  const count = home?.actionRequired?.status === 'ok' ? home.actionRequired.data.length : null;
  useEffect(() => {
    if (count === null) return;
    if (last.current !== null && count > last.current && settings.data?.sound !== false) chime();
    last.current = count;
  }, [count, settings.data?.sound]);
}
