import type { HttpClient } from './http';
import type { Money, UUID } from './types';

/** Click Partner — Cinema mode (/partner/cinema/* on the backend, apps/bookings/partner_cinema.py). */

export type CinemaShowState = 'scheduled' | 'selling' | 'almost_full' | 'full' | 'running' | 'completed' | 'cancelled';
export interface CinemaTierPrice { tier: string; name: string; price: Money }
export interface CinemaShow {
  id: UUID; title: string; eventId: UUID; poster: string; certification: string; screen: string; screenId: UUID | null;
  startsAt: string; endsAt: string; runtime: number; language: string; format: string; state: CinemaShowState; stateLabel: string;
  sold: number; capacity: number; available: number; checkedIn: number; occupancy: number; revenue: Money; food: Money; bookings: number;
  prices: CinemaTierPrice[]; cancelReason: string; editable: boolean;
}
export type CinemaSeatState = 'available' | 'sold' | 'checked_in' | 'held' | 'blocked';
export interface CinemaSeatRow { row: string; tier: string; gaps: number[]; seats: { n: number; label: string; state: CinemaSeatState; accessible: boolean }[] }
export interface CinemaBooking {
  id: UUID; reference: string; title: string; showId: UUID; screen: string; startsAt: string; seats: string[]; tickets: number;
  amount: Money; food: Money; total: Money; status: 'confirmed' | 'cancelled'; statusLabel: string; customer: string;
  payment: { status: string; label: string; method?: string }; checkedInAt: string | null; cancelledAt: string | null; cancelledBy: string;
  cancelReason: string; refund: { status: 'refunded' | 'pending' | 'none'; label: string; amount: Money } | null; createdAt: string; canCancel: boolean;
}
export interface CinemaShowDetail extends CinemaShow {
  seatMap: CinemaSeatRow[]; held: number; tiers: { code: string; name: string }[]; bookingList: CinemaBooking[]; refunded?: number;
}
export interface CinemaSchedule {
  venue: { id: UUID; name: string; locality: string; isOpen: boolean }; from: string; days: number; shows: CinemaShow[];
  screens: { id: UUID; name: string }[]; summary: { shows: number; sold: number; capacity: number; revenue: Money };
}
export interface CinemaBookings { views: { key: string; label: string; count: number }[]; results: CinemaBooking[]; page: number; total: number; hasMore: boolean }
export interface CinemaBookingDetail extends CinemaBooking {
  foodItems: { name: string; quantity: number; total: Money }[]; convenienceFee: Money; tax: Money; discount: Money; offer: string;
  timeline: { label: string; at: string }[];
}
export interface CinemaCheckIn { valid: boolean; code: string; message: string; booking: CinemaBooking | null }
export interface CinemaLayout {
  tiers: { code: string; name: string }[];
  rows: { row: string; tier: string; seats: number; gaps?: number[]; unavailable?: number[]; accessible?: number[] }[];
}
export interface CinemaScreen {
  id: UUID; name: string; formats: string[]; sound: string; capacity: number; blocked: number; accessible: number;
  tiers: { code: string; name: string; seats: number }[]; layout: CinemaLayout; upcomingShows: number;
}
export interface CinemaScreens { screens: CinemaScreen[]; formats: string[] }
export interface CinemaTitle {
  id: UUID; title: string; kind: string; status: string; statusLabel: string; poster: string; languages: string[]; genres: string[];
  certification: string; runtime: number | null; releaseDate: string | null; cast: string; upcomingHere: number;
}
export interface CinemaTitles { titles: CinemaTitle[]; note: string }
export interface CinemaFoodItem { id: UUID; name: string; description: string; category: string; categoryLabel: string; price: Money; isVeg: boolean; isAvailable: boolean; sold30d: number }
export interface CinemaFood { items: CinemaFoodItem[]; categories: { value: string; label: string }[] }
export interface CinemaOffer {
  id: UUID; title: string; description: string; discountType: 'percent' | 'flat'; value: Money; maxDiscount: Money | null; minSeats: number;
  minAmount: Money; event: string | null; eventId: UUID | null; paymentMethod: string; startsAt: string | null; endsAt: string | null;
  isActive: boolean; state: 'live' | 'paused' | 'ended' | 'scheduled'; uses: number; discountGiven: Money;
}
export interface CinemaOffers { offers: CinemaOffer[]; note: string }
export interface CinemaInsights {
  days: number; shows: number; ticketsSold: number; occupancy: number | null; ticketRevenue: Money; foodRevenue: Money; avgTicket: Money | null;
  foodPerTicket: Money | null; checkInRate: number | null; bookings: number; cancellationRate: number | null; offerBookings: number; offerDiscount: Money;
  titles: { title: string; shows: number; sold: number; occupancy: number | null; revenue: Money }[];
  bands: { key: string; label: string; shows: number; occupancy: number | null }[];
  screens: { name: string; shows: number; occupancy: number | null }[]; note: string;
}
export interface CinemaShowInput {
  eventId?: UUID; screenId?: UUID; startsAt?: string; format?: string; language?: string; prices?: { tier: string; price: string }[];
}

export const cinemaApi = (http: HttpClient) => ({
  schedule: (q: { date?: string; days?: number; screen?: string }) => http.request<CinemaSchedule>('/partner/cinema/schedule', { query: q }),
  createShow: (body: CinemaShowInput) => http.request<CinemaShowDetail>('/partner/cinema/shows', { method: 'POST', body }),
  show: (id: UUID) => http.request<CinemaShowDetail>(`/partner/cinema/shows/${id}`),
  updateShow: (id: UUID, body: CinemaShowInput) => http.request<CinemaShowDetail>(`/partner/cinema/shows/${id}`, { method: 'PATCH', body }),
  cancelShow: (id: UUID, reason: string) => http.request<CinemaShowDetail>(`/partner/cinema/shows/${id}/cancel`, { method: 'POST', body: { reason } }),
  bookings: (q: { view?: string; q?: string; page?: number }) => http.request<CinemaBookings>('/partner/cinema/bookings', { query: q }),
  booking: (id: UUID) => http.request<CinemaBookingDetail>(`/partner/cinema/bookings/${id}`),
  cancelBooking: (id: UUID, reason: string) => http.request<CinemaBookingDetail>(`/partner/cinema/bookings/${id}/cancel`, { method: 'POST', body: { reason } }),
  checkIn: (code: string, showId?: UUID) => http.request<CinemaCheckIn>('/partner/cinema/check-in', { method: 'POST', body: { code, showId } }),
  screens: () => http.request<CinemaScreens>('/partner/cinema/screens'),
  createScreen: (body: { name: string; formats: string[]; sound?: string; layout: CinemaLayout }) =>
    http.request<CinemaScreens>('/partner/cinema/screens', { method: 'POST', body }),
  updateScreen: (id: UUID, body: { name?: string; formats?: string[]; sound?: string; layout?: CinemaLayout }) =>
    http.request<CinemaScreens>(`/partner/cinema/screens/${id}`, { method: 'PATCH', body }),
  titles: () => http.request<CinemaTitles>('/partner/cinema/titles'),
  food: () => http.request<CinemaFood>('/partner/cinema/food'),
  createFood: (body: Record<string, unknown>) => http.request<CinemaFood>('/partner/cinema/food', { method: 'POST', body }),
  updateFood: (id: UUID, body: Record<string, unknown>) => http.request<CinemaFood>(`/partner/cinema/food/${id}`, { method: 'PATCH', body }),
  offers: () => http.request<CinemaOffers>('/partner/cinema/offers'),
  createOffer: (body: Record<string, unknown>) => http.request<CinemaOffers>('/partner/cinema/offers', { method: 'POST', body }),
  updateOffer: (id: UUID, body: Record<string, unknown>) => http.request<CinemaOffers>(`/partner/cinema/offers/${id}`, { method: 'PATCH', body }),
  insights: (days = 30) => http.request<CinemaInsights>('/partner/cinema/insights', { query: { days } }),
});
