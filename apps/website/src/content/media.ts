/**
 * Real Click. videos (screen recordings of the app, walkthroughs, launch films). Files go in public/media/video/.
 * Export each as H.264 MP4 (and optionally WebM), 1080p or smaller, with a poster frame as .webp.
 * When a video is set, it replaces the built-in animated walkthrough in that spot; when empty, the animation is used.
 */
export interface SiteVideo { src: string; webm?: string; poster: string; title: string; captions?: string }

export const VIDEOS: { walkthrough?: SiteVideo } = {};
