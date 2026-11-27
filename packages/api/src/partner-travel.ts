import type { HttpClient } from './http';
import type { Money, UUID } from './types';

/** Click Partner — Travel mode: tours, packages, activities and ticketed places (/partner/travel/*, apps/experiences/partner_travel.py). */

export interface TripListing {
  id: UUID; kind: string; kindLabel: string; name: string; description: string; bookingModel: 'ticket' | 'slot'; durationMinutes: number | null;
  days: number[]; dayLabels: string[]; slotTimes: string[]; capacity: number; maxPerBooking: number; isActive: boolean; fromPrice: Money | null;
  upcomingBooked: number; itineraryDays: number; pickupPoints: number;
}
export interface TripPrice { visitor: string; label: string; note: string; amount: Money; units: number }
export interface TripListingDetail extends TripListing {
  includes: string[]; excludes: string[]; itinerary: { title: string; detail: string }[]; pickupPointList: string[]; minAge: number | null;
  requirements: string; taxPercent: string; bookAheadDays: number; prices: TripPrice[];
  schedule: { date: string; state: string; slots: { time: string | null; booked: number; left: number }[] }[];
}
export interface TripListings {
  place: { id: UUID; name: string; kindLabel: string; city: string; area: string; bookable: boolean; isOpen: boolean; rating: string | null; ratingCount: number;
    photos: number; policy: { refundable: boolean; freeCancelHours: number; cancelFeePercent: number } };
  travel: boolean; kinds: { value: string; label: string }[]; visitors: { value: string; label: string }[]; offerings: TripListing[];
  closures: { id: UUID; date: string; reason: string }[];
}
export interface TripListingInput {
  kind?: string; name?: string; description?: string; bookingModel?: 'ticket' | 'slot'; days?: number[]; slotTimes?: string[]; capacity?: number | string;
  maxPerBooking?: number | string; durationMinutes?: number | string | null; minAge?: number | string | null; includes?: string[]; excludes?: string[];
  itinerary?: { title: string; detail: string }[]; pickupPoints?: string[]; requirements?: string; bookAheadDays?: number | string;
  taxPercent?: string; isActive?: boolean; prices?: { visitor: string; label?: string; note?: string; amount: string; units?: number }[];
}
export interface TripBooking {
  id: UUID; number: string; title: string; offeringId: UUID; date: string; slot: string | null; startsAt: string; travellers: number;
  lines: { label: string; qty: number }[]; lead: string; phone: string; pickup: string; names: string[]; total: Money; status: string; statusLabel: string;
  paymentLabel: string; checkedInAt: string | null; cancelledAt: string | null; cancelReason: string; cancelledBy: string;
  refund: { status: 'refunded' | 'none'; label: string; amount: Money } | null; canCancel: boolean; canCheckIn: boolean;
}
export interface TripBookingDetail extends TripBooking {
  email: string; subtotal: Money; discount: Money; offer: string; tax: Money; policy: string; timeline: { label: string; at: string }[];
}
export interface TripBookings { views: { key: string; label: string; count: number }[]; results: TripBooking[]; page: number; total: number; hasMore: boolean }
export interface TripRun {
  offeringId: UUID; title: string; kindLabel: string; time: string | null; startsAt: string; capacity: number; booked: number; travellers: number;
  checkedIn: number; closed: boolean; pickups: { point: string; travellers: number }[]; bookings: TripBooking[];
}
export interface TripDay { date: string; closed: string | null; trips: TripRun[]; summary: { trips: number; travellers: number; checkedIn: number } }
export interface TripCheckIn { valid: boolean; code: string; message: string; booking: TripBooking | null }
export interface TripPhotos { photos: { id: UUID; url: string; thumb: string; caption: string; position: number }[]; max: number }
export interface TripOffer {
  id: UUID; title: string; code: string; percent: number; maxDiscount: Money | null; minAmount: Money; startsAt: string; endsAt: string;
  isActive: boolean; state: 'live' | 'paused' | 'ended' | 'scheduled'; uses: number;
}
export interface TripOffers { offers: TripOffer[]; note: string }
export interface TripPolicy { refundable: boolean; freeCancelHours: number; cancelFeePercent: number; text: string; note: string }
export interface TripReviews {
  average: string | null; count: number; distribution: { stars: number; count: number }[];
  reviews: { id: UUID; rating: number; comment: string; title: string; name: string; at: string }[];
}
export interface TripInsights {
  days: number; bookings: number; travellers: number; revenue: Money; avgBooking: Money | null; occupancy: number | null; checkInRate: number | null;
  cancelled: number; cancelledByYou: number; refunded: Money; avgLeadDays: number | null;
  packages: { title: string; bookings: number; travellers: number; revenue: Money; occupancy: number | null }[];
  weekdays: { day: string; travellers: number }[]; rating: string | null; ratingCount: number; note: string;
}

export const partnerTravelApi = (http: HttpClient) => ({
  listings: () => http.request<TripListings>('/partner/travel/listings'),
  listing: (id: UUID) => http.request<TripListingDetail>(`/partner/travel/listings/${id}`),
  createListing: (body: TripListingInput) => http.request<TripListingDetail>('/partner/travel/listings', { method: 'POST', body }),
  updateListing: (id: UUID, body: TripListingInput) => http.request<TripListingDetail>(`/partner/travel/listings/${id}`, { method: 'PATCH', body }),
  addClosure: (body: { date: string; reason: string; cancelBookings?: boolean }) =>
    http.request<{ cancelled: number }>('/partner/travel/closures', { method: 'POST', body }),
  removeClosure: (id: UUID) => http.request<void>(`/partner/travel/closures/${id}`, { method: 'DELETE' }),
  trips: (date?: string) => http.request<TripDay>('/partner/travel/trips', { query: { date } }),
  bookings: (q: { view?: string; q?: string; page?: number }) => http.request<TripBookings>('/partner/travel/bookings', { query: q }),
  booking: (id: UUID) => http.request<TripBookingDetail>(`/partner/travel/bookings/${id}`),
  cancelBooking: (id: UUID, reason: string) => http.request<TripBookingDetail>(`/partner/travel/bookings/${id}/cancel`, { method: 'POST', body: { reason } }),
  checkIn: (code: string) => http.request<TripCheckIn>('/partner/travel/check-in', { method: 'POST', body: { code } }),
  photos: () => http.request<TripPhotos>('/partner/travel/photos'),
  addPhoto: (file: File, caption: string) => {
    const body = new FormData();
    body.append('file', file);
    body.append('caption', caption);
    return http.request<TripPhotos>('/partner/travel/photos', { method: 'POST', body });
  },
  updatePhoto: (id: UUID, body: { caption?: string; makeCover?: boolean }) => http.request<TripPhotos>(`/partner/travel/photos/${id}`, { method: 'PATCH', body }),
  removePhoto: (id: UUID) => http.request<TripPhotos>(`/partner/travel/photos/${id}`, { method: 'DELETE' }),
  offers: () => http.request<TripOffers>('/partner/travel/offers'),
  createOffer: (body: Record<string, unknown>) => http.request<TripOffers>('/partner/travel/offers', { method: 'POST', body }),
  updateOffer: (id: UUID, isActive: boolean) => http.request<TripOffers>(`/partner/travel/offers/${id}`, { method: 'PATCH', body: { isActive } }),
  setPolicy: (body: { refundable: boolean; freeCancelHours: number; cancelFeePercent: number }) =>
    http.request<TripPolicy>('/partner/travel/policy', { method: 'PUT', body }),
  reviews: () => http.request<TripReviews>('/partner/travel/reviews'),
  insights: (days = 30) => http.request<TripInsights>('/partner/travel/insights', { query: { days } }),
});
