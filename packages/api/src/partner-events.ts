import type { HttpClient } from './http';

type UUID = string;

/** Click. Events partner (planner, decorator, photographer, entertainer, makeup, caterer, staff, venue). */
export interface EventsService { slug: string; name: string; icon: string; group: string }
export interface EventsPackage {
  id: UUID; name: string; description: string; includes: string[]; basis: 'fixed' | 'per_guest'; price: string; priceLabel: string;
  minGuests: number; maxGuests: number; durationHours: number; terms: string; services: EventsService[]; eventTypes: string[];
  isActive: boolean;
}
export interface EventsPackageInput {
  name: string; description?: string; includes?: string[]; basis?: 'fixed' | 'per_guest'; price: string; minGuests?: number; maxGuests: number;
  durationHours: string; terms?: string; isActive?: boolean; services?: string[]; eventTypes?: string[];
}
export interface EventsProfile {
  id: UUID; name: string; listed: boolean; tagline: string; about: string; experienceYears: number | null; teamSize: number | null;
  languages: string[]; serviceRadiusKm: number; maxEventsPerDay: number; minNoticeDays: number; minGuests: number | null; maxGuests: number | null;
  faqs: { q?: string; a?: string; question?: string; answer?: string }[]; freeCancellationDays: number; lateCancellationFeePercent: number;
  blockedDates: string[]; packages: EventsPackage[]; portfolio: { id: UUID; caption: string; src: string; thumb: string }[];
  selectedServices: string[]; selectedEventTypes: string[];
  options: { services: EventsService[]; eventTypes: { slug: string; name: string }[] };
  logoUrl?: string | null;
}
export type EventsProfileEdit = Partial<Pick<EventsProfile, 'tagline' | 'about' | 'experienceYears' | 'teamSize' | 'languages' | 'serviceRadiusKm'
  | 'maxEventsPerDay' | 'minNoticeDays' | 'minGuests' | 'maxGuests' | 'freeCancellationDays' | 'lateCancellationFeePercent'>>
  & { services?: string[]; eventTypes?: string[] };

/** A customer's quote request, with the plan, photos, the conversation and every quote sent so far. */
export interface EventsQuote {
  id: UUID; version: number; items: { label: string; amount: string; optional?: boolean }[]; amount: string; tax: string; total: string;
  durationHours: number | null; teamSize: number | null; terms: string; notes: string; validUntil: string | null; expired: boolean;
  status: string; statusLabel: string; customerNote: string; createdAt: string;
}
export interface EventsEnquiry {
  id: UUID; status: string; statusLabel: string; message: string; createdAt: string; package: { id: UUID; name: string } | null;
  quotes: EventsQuote[]; messages: { id: UUID; fromCustomer: boolean; body: string; at: string }[]; bookingId: UUID | null;
  plan: { number: string; eventType: string; date: string | null; dateNote: string; guests: number; area: string; services: string[];
    requirements: string; budget: { min: string | null; max: string | null; flexible: boolean }; attachments: { id: UUID; src: string; thumb: string }[] };
}
export interface EventsQuoteInput {
  items: { label: string; amount: string; optional?: boolean }[]; durationHours?: string | null; teamSize?: number | null;
  terms?: string; notes?: string; validUntil?: string | null;
}

export const partnerEventsApi = (http: HttpClient) => ({
  profile: () => http.request<EventsProfile>('/partner/eventhub/profile'),
  saveProfile: (body: EventsProfileEdit) => http.request<EventsProfile>('/partner/eventhub/profile', { method: 'PATCH', body }),
  uploadImage: (kind: 'logo' | 'cover', file: File) => {
    const body = new FormData();
    body.append(kind, file);
    return http.request<EventsProfile>('/partner/eventhub/profile', { method: 'POST', body });
  },
  saveDates: (blocked: string[]) => http.request<{ blocked: string[] }>('/partner/eventhub/dates', { method: 'PUT', body: { blocked } }),
  addPackage: (body: EventsPackageInput) => http.request<EventsPackage>('/partner/eventhub/packages', { method: 'POST', body: body as unknown as Record<string, unknown> }),
  updatePackage: (id: UUID, body: Partial<EventsPackageInput>) =>
    http.request<EventsPackage>(`/partner/eventhub/packages/${id}`, { method: 'PATCH', body: body as unknown as Record<string, unknown> }),
  removePackage: (id: UUID) => http.request<{ switchedOff?: boolean } | void>(`/partner/eventhub/packages/${id}`, { method: 'DELETE' }),
  addPhoto: (file: File, caption = '') => {
    const body = new FormData();
    body.append('file', file);
    body.append('caption', caption);
    return http.request<{ id: UUID; caption: string; src: string; thumb: string }>('/partner/eventhub/portfolio', { method: 'POST', body });
  },
  removePhoto: (id: UUID) => http.request<void>(`/partner/eventhub/portfolio/${id}`, { method: 'DELETE' }),
  enquiry: (id: UUID) => http.request<EventsEnquiry>(`/partner/eventhub/enquiries/${id}`),
  sendQuote: (id: UUID, body: EventsQuoteInput) =>
    http.request<EventsEnquiry>(`/partner/eventhub/enquiries/${id}/quote`, { method: 'POST', body: body as unknown as Record<string, unknown> }),
  sendMessage: (id: UUID, text: string) => http.request<EventsEnquiry>(`/partner/eventhub/enquiries/${id}/message`, { method: 'POST', body: { body: text } }),
  declineEnquiry: (id: UUID, reason: string) => http.request<EventsEnquiry>(`/partner/eventhub/enquiries/${id}/decline`, { method: 'POST', body: { reason } }),
});
