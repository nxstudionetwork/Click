import type { HttpClient } from './http';
import type { Money, UUID, WorkItem } from './types';

/** Click Partner — Parcel mode (/partner/parcel/* on the backend, apps/parcels/partner_parcel.py). */

export interface ParcelDeliveries {
  views: { key: 'requests' | 'active' | 'history'; label: string; count: number }[];
  results: WorkItem[]; page: number; hasMore: boolean; available: boolean;
}

export interface DeliveryPlace { label: string; address: string; name: string; phone: string; instructions: string; lat: number; lng: number; altPhone?: string }

export interface ParcelDelivery {
  item: WorkItem; number: string; status: string; statusLabel: string; offer: boolean; service: string; vehicle: string;
  pickup: DeliveryPlace; drop: DeliveryPlace;
  stops: { position: number; label: string; address: string; name: string; phone: string; instructions: string; done: boolean }[];
  package: { category: string; size: string; weightKg: string; dimensions: string; declaredValue: Money | null; notes: string };
  trip: { distanceKm: string; durationMinutes: number; scheduledFor: string | null; deliverBy: string | null };
  payment: { method: string; cashToCollect: Money | null; total: Money };
  pinNeeded: { pickup: boolean; delivery: boolean };
  proofs: { kind: string; method: string; at: string }[];
  timeline: { status: string; label: string; at: string | null; done?: boolean }[];
  failureReason: string; cancelReason: string;
}

export interface ParcelPrefs {
  radiusKm: string; services: string[]; maxWeightKg: string | null; acceptCash: boolean; acceptStops: boolean;
  serviceChoices: { value: string; label: string; hint: string }[];
  vehicleType: string; vehicleMaxKg: string; vehicles: { name: string; maxWeightKg: string }[];
}

export interface ParcelPerformance {
  days: number; currency: string; delivered: number; failed: number; cancelled: number; value: Money; cashCollected: Money; paidViaClick: Money;
  distanceKm: string; onTimeRate: number | null; successRate: number | null; acceptanceRate: number | null;
  avgPickupMinutes: number | null; avgDeliveryMinutes: number | null;
  byDay: { date: string; deliveries: number; value: Money }[];
  recent: { number: string; route: string; value: Money; payment: string; at: string | null }[];
  note: string;
}

export const parcelApi = (http: HttpClient) => ({
  deliveries: (q: { view?: string; q?: string; page?: number }) => http.request<ParcelDeliveries>('/partner/parcel/deliveries', { query: q }),
  delivery: (id: UUID) => http.request<ParcelDelivery>(`/partner/parcel/deliveries/${id}`),
  act: (id: UUID, action: string, body: { code?: string; reason?: string } = {}) =>
    http.request<ParcelDelivery | { declined: true }>(`/partner/parcel/deliveries/${id}/${action}`, { method: 'POST', body }),
  prefs: () => http.request<ParcelPrefs>('/partner/parcel/preferences'),
  updatePrefs: (body: Partial<{ radiusKm: string | number; services: string[]; maxWeightKg: string | null; acceptCash: boolean; acceptStops: boolean }>) =>
    http.request<ParcelPrefs>('/partner/parcel/preferences', { method: 'PATCH', body }),
  performance: (days = 30) => http.request<ParcelPerformance>('/partner/parcel/performance', { query: { days } }),
});
