/**
 * "Voices of Click." — real feedback only, published with the person's permission.
 * Never add invented names, quotes or ratings. While the list is empty the section invites people to share theirs.
 *
 * A voice can be a short quote, a video (mp4/webm in public/media/voices/ with a poster image) or audio.
 */
export interface Voice {
  kind: 'customer' | 'partner';
  name: string;
  /** e.g. 'Customer, Hyderabad' or 'Restaurant partner, Mumbai'. */
  context: string;
  quote: string;
  /** 1–5, only when the person actually gave this rating. */
  rating?: number;
  video?: { src: string; poster: string; captions?: string };
  audio?: string;
}

export const VOICES: Voice[] = [];
