import type { HttpClient } from './http';
import type { BuddyAction, BuddyCard, ISODateTime, UUID } from './types';

/** Buddy conversations and the secure action layer (apps/ai on the backend). Actions are validated and
 *  permission-checked on the server; confirmation-tier actions return a summary and wait for confirm(). */

export interface BuddyConversation { id: UUID; title: string; archived: boolean; mode: 'man' | 'go'; topic: string; updatedAt: ISODateTime; preview?: string }
export interface BuddyMessage {
  id: UUID; role: 'user' | 'assistant'; content: string; cards: BuddyCard[]; actions: BuddyAction[];
  attachment: { kind?: string; id?: string; label?: string }; viaVoice: boolean; createdAt: ISODateTime;
  /** Assistant replies: the customer's thumbs up / down, if given. */
  feedback?: BuddyFeedback | null;
  /** Buddy read the customer's message with a phrasing it learned — shown so they can say if that was wrong. */
  readAs?: string | null;
}
export type BuddyFeedbackReason = 'misunderstood' | 'wrong_info' | 'not_helpful' | 'too_long' | 'other';
export interface BuddyFeedback { helpful: boolean; reason: BuddyFeedbackReason | '' }
/** What Buddy remembers about the signed-in customer (apps.ai.learning). */
export interface BuddyMemory { lines: string[]; preferences: Record<string, unknown> }
export interface BuddyActionRun {
  id: UUID; action: string; tier: 'safe' | 'confirm' | 'high'; status: 'done' | 'awaiting_confirmation' | 'confirmed' | 'cancelled' | 'failed' | 'expired';
  summary: string; result: { message?: string; navigate?: string; plan?: BuddyPlan; undo?: { action: string; args: Record<string, unknown> }; next?: { label: string; path: string }; code?: string };
  error: string; expiresAt: ISODateTime | null;
}
/** A Buddy Plan: one view over several Click services. Each item keeps its own service lifecycle; `live` is the
 *  underlying record's status read from that service (a hotel booking, a ride) once Buddy acted on it. */
export type BuddyPriceKind = 'exact' | 'estimate' | 'from' | 'free' | 'unknown';
export interface BuddyPlanOption {
  id: string; title: string; subtitle: string; amount: string | null; priceKind: BuddyPriceKind; priceNote: string; why: string;
  facts: string[]; path: string; execute: 'book' | 'schedule' | 'checkout' | 'open';
}
export type BuddyPlanItemState = 'proposed' | 'skipped' | 'unavailable' | 'booked' | 'checkout' | 'later' | 'failed';
export interface BuddyPlanItem {
  id: UUID; role: string; service: 'stay' | 'travel' | 'ride' | 'food' | 'activity' | 'show'; title: string; icon: string;
  state: BuddyPlanItemState; stateLabel: string; live: { status: string; label: string; path: string; number: string } | null;
  options: BuddyPlanOption[]; chosen: number; note: string; error: string; result: { outcome?: string; path?: string; message?: string; amount?: string };
  lifecycle: string[];
}
export interface BuddyPlan {
  id: UUID; title: string; status: 'draft' | 'partly_booked' | 'booked' | 'closed'; statusLabel: string;
  summary: { city: string; from: string; dates: string; nights: number; people: number; style: string; mixed: Record<string, string> };
  items: BuddyPlanItem[];
  totals: { exact: string; estimate: string; booked: string; total: string; budget: string | null; remaining: string | null; hasEstimates: boolean };
  days: { label: string; slots: { part: string; text: string }[] }[];
  pending: UUID[]; updatedAt: ISODateTime;
}

export type BuddyAttachment = { kind: 'order' | 'service_booking' | 'event_booking' | 'hotel_booking' | 'parcel' | 'address'; id: string };
export type BuddyEventKind = 'opened' | 'mode_man' | 'mode_go' | 'action_requested' | 'action_completed' | 'action_failed' | 'navigated'
  | 'voice_started' | 'voice_success' | 'voice_failed' | 'mic_denied';

export const buddyApi = (http: HttpClient) => ({
  conversations: (archived = false, page = 1) =>
    http.request<{ results: BuddyConversation[]; hasMore: boolean }>('/customer/assistant/conversations', { query: { archived: archived ? 'true' : undefined, page: String(page) } }),
  start: (mode: 'man' | 'go' = 'man') => http.request<BuddyConversation>('/customer/assistant/conversations', { method: 'POST', body: { mode } }),
  conversation: (id: string) => http.request<BuddyConversation & { messages: BuddyMessage[] }>(`/customer/assistant/conversations/${id}`),
  edit: (id: string, body: { title?: string; archived?: boolean }) =>
    http.request<BuddyConversation>(`/customer/assistant/conversations/${id}`, { method: 'PATCH', body }),
  remove: (id: string) => http.request<void>(`/customer/assistant/conversations/${id}`, { method: 'DELETE' }),
  say: (id: string, content: string, opts: { viaVoice?: boolean; attachment?: BuddyAttachment | null; language?: string; signal?: AbortSignal } = {}) =>
    http.request<{ message: BuddyMessage; conversation: BuddyConversation; understoodAs: string | null; mode: string }>(
      `/customer/assistant/conversations/${id}/messages`,
      { method: 'POST', body: { content, viaVoice: !!opts.viaVoice, attachment: opts.attachment ?? undefined, language: opts.language ?? 'en' }, signal: opts.signal }),
  act: (action: string, args: Record<string, unknown>, conversationId?: string | null) =>
    http.request<BuddyActionRun>('/customer/assistant/actions', { method: 'POST', body: { action, args, conversationId: conversationId ?? null } }),
  decide: (runId: string, decision: 'confirm' | 'cancel') => http.request<BuddyActionRun>(`/customer/assistant/actions/${runId}/${decision}`, { method: 'POST', body: {} }),
  plans: () => http.request<{ results: Pick<BuddyPlan, 'id' | 'title' | 'status' | 'statusLabel' | 'updatedAt'>[] }>('/customer/assistant/plans'),
  plan: (id: string) => http.request<BuddyPlan>(`/customer/assistant/plans/${id}`),
  feedback: (messageId: string, body: { helpful: boolean; reason?: BuddyFeedbackReason | ''; note?: string }) =>
    http.request<BuddyFeedback>(`/customer/assistant/messages/${messageId}/feedback`, { method: 'POST', body }),
  memory: () => http.request<BuddyMemory>('/customer/assistant/learning'),
  forget: () => http.request<void>('/customer/assistant/learning', { method: 'DELETE' }),
  track: (kind: BuddyEventKind, detail = '', latencyMs?: number) =>
    http.request<void>('/customer/assistant/events', { method: 'POST', body: { kind, detail, latencyMs: latencyMs ?? null } }).catch(() => undefined),
});
