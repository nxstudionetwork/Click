import type { HttpClient } from './http';
import type { Money, UUID } from './types';

/** Click Partner — Hotel mode (/partner/hotel/* on the backend, apps/hotels/partner_hotel.py). */

export interface HotelRate {
  id: UUID; name: string; mealPlan: string; mealPlanLabel: string; refundable: boolean; freeCancelDays: number | null;
  cancelFeePercent: number; payment: string; paymentLabel: string; price: Money; weekendPrice: Money | null; extraAdultPrice: Money;
  minNights: number; isActive: boolean; policy: string;
}
export interface HotelRoomType {
  id: UUID; name: string; roomClass: string; roomClassLabel: string; beds: string; maxAdults: number; maxChildren: number;
  maxOccupancy: number; sizeSqm: number | null; view: string; description: string; totalUnits: number; isActive: boolean;
  roomsListed: number; rates: HotelRate[];
}
export interface Choice { value: string; label: string }
export interface HotelRooms {
  property: { id: UUID; name: string; checkInTime: string; checkOutTime: string; isListed: boolean };
  roomTypes: HotelRoomType[];
  choices: { roomClass: Choice[]; mealPlan: Choice[]; payment: Choice[] };
}

export interface HotelCalendar {
  start: string; days: number; today: string;
  rooms: { roomId: UUID; name: string; totalUnits: number;
    nights: { date: string; units: number; booked: number; free: number; closed: boolean; price: Money | null; overridden: boolean }[] }[];
  occupancy: { date: string; percent: number | null }[];
}
export interface CalendarChange {
  roomId: UUID; start: string; end: string; units?: number | null; closed?: boolean; price?: string | null; weekdays?: number[];
}

export interface HotelAction { key: string; label: string; style: 'primary' | 'secondary' | 'danger'; confirm?: string; needsReason?: boolean }
export interface HotelReservation {
  id: UUID; number: string; guest: string; phone: string; roomType: string; roomNumber: string | null; checkIn: string; checkOut: string;
  nights: number; rooms: number; adults: number; children: number; rate: string; mealPlan: string; total: Money; paymentStatus: string;
  paymentLabel: string; status: string; statusLabel: string; specialRequests: string; actions: HotelAction[];
}
export interface HotelReservationDetail extends HotelReservation {
  email: string; otherGuests: string[]; nightly: { date: string; price: string }[]; roomTotal: Money; discount: Money; offer: string;
  tax: Money; refunded: Money; refundable: boolean; freeCancelUntil: string | null; cancelFeePercent: number; cancelReason: string;
  roomTypeId: UUID; checkedInAt: string | null; bookedAt: string;
  history: { to: string; note: string; at: string }[];
  assignableRooms: { id: UUID; number: string; status: string; statusLabel: string }[];
}
export interface HotelReservations {
  views: { key: string; label: string; count: number | null }[]; results: HotelReservation[]; page: number; total: number; hasMore: boolean;
}

export interface HotelHousekeeping {
  rooms: { id: UUID; number: string; floor: string; roomType: string; roomTypeId: UUID; status: string; statusLabel: string; note: string;
    occupied: boolean; arrivingToday: boolean }[];
  summary: Record<string, number>;
  statuses: Choice[];
  roomTypes: { id: UUID; name: string; totalUnits: number; listed: number }[];
}

export interface HotelOfferRow {
  id: UUID; title: string; kind: string; kindLabel: string; percent: number; maxDiscount: Money | null; minNights: number; code: string;
  minDaysAhead: number | null; maxDaysAhead: number | null; startsAt: string; endsAt: string; state: string; stateLabel: string;
  reviewNote: string; used: number;
}
export interface HotelOffers { offers: HotelOfferRow[]; kinds: Choice[] }

export interface HotelInsights {
  days: number; currency: string; occupancy: number | null; adr: Money | null; revpar: Money | null; roomRevenue: Money; roomNights: number;
  capacity: number; bookings: number; cancelled: number; noShows: number; cancellationRate: number | null; avgLeadDays: number | null;
  avgStayNights: number | null; rating: { average: string; count: number };
  byDay: { date: string; rooms: number; revenue: Money }[]; byRoomType: { name: string; roomNights: number; revenue: Money }[]; note: string;
}

export const hotelApi = (http: HttpClient) => ({
  rooms: () => http.request<HotelRooms>('/partner/hotel/room-types'),
  createRoom: (body: Record<string, unknown>) => http.request<HotelRoomType>('/partner/hotel/room-types', { method: 'POST', body }),
  updateRoom: (id: UUID, body: Record<string, unknown>) => http.request<HotelRoomType>(`/partner/hotel/room-types/${id}`, { method: 'PATCH', body }),
  createRate: (roomId: UUID, body: Record<string, unknown>) =>
    http.request<HotelRoomType>(`/partner/hotel/room-types/${roomId}/rates`, { method: 'POST', body }),
  updateRate: (id: UUID, body: Record<string, unknown>) => http.request<HotelRoomType>(`/partner/hotel/rates/${id}`, { method: 'PATCH', body }),
  calendar: (start?: string, days = 14) => http.request<HotelCalendar>('/partner/hotel/calendar', { query: { start, days } }),
  setCalendar: (body: CalendarChange) => http.request<HotelCalendar>('/partner/hotel/calendar', { method: 'POST', body }),
  reservations: (q: { view?: string; q?: string; date?: string; page?: number }) =>
    http.request<HotelReservations>('/partner/hotel/reservations', { query: q }),
  reservation: (id: UUID) => http.request<HotelReservationDetail>(`/partner/hotel/reservations/${id}`),
  act: (id: UUID, action: string, body: { roomId?: string; reason?: string } = {}) =>
    http.request<HotelReservationDetail>(`/partner/hotel/reservations/${id}/${action}`, { method: 'POST', body }),
  housekeeping: () => http.request<HotelHousekeeping>('/partner/hotel/housekeeping'),
  addRooms: (body: { roomTypeId: UUID; numbers: string; floor?: string }) =>
    http.request<HotelHousekeeping>('/partner/hotel/housekeeping', { method: 'POST', body }),
  updateHkRoom: (id: UUID, body: { status?: string; note?: string; remove?: boolean }) =>
    http.request<HotelHousekeeping>(`/partner/hotel/housekeeping/${id}`, { method: 'PATCH', body }),
  offers: () => http.request<HotelOffers>('/partner/hotel/offers'),
  createOffer: (body: Record<string, unknown>) => http.request<HotelOffers>('/partner/hotel/offers', { method: 'POST', body }),
  pauseOffer: (id: UUID, paused: boolean) => http.request<HotelOffers>(`/partner/hotel/offers/${id}/${paused ? 'pause' : 'resume'}`, { method: 'POST' }),
  insights: (days = 30) => http.request<HotelInsights>('/partner/hotel/insights', { query: { days } }),
});
