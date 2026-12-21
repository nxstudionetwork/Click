import type { HttpClient } from './http';

/** Click. Travel for bus operators: their own services (routes), running days and fares. Owner only. */
export interface BusFareClass { code: string; name: string; capacity: number; baseFare: string; taxPercent: string }
export interface BusStop { seq: number; place: string; arrive: string | null; depart: string | null; boarding: boolean; dropping: boolean }
export interface BusService {
  id: string; number: string; name: string; route: string; departs: string | null; arrives: string | null;
  busType: string; ac: boolean; vehicle: string; runningDays: number[]; dayLabels: string[]; isActive: boolean;
  bookingWindowDays: number; upcomingBookings: number; stops: BusStop[]; classes: BusFareClass[];
}
export interface BusServices { operator: string; services: BusService[]; note: string }
export interface BusServiceEdit { runningDays?: number[]; isActive?: boolean; bookingWindowDays?: number }

export const partnerBusApi = (http: HttpClient) => ({
  services: () => http.request<BusServices>('/partner/bus/services'),
  updateService: (id: string, body: BusServiceEdit) =>
    http.request<BusService>(`/partner/bus/services/${id}`, { method: 'PATCH', body: body as Record<string, unknown> }),
  setFare: (id: string, code: string, baseFare: string) =>
    http.request<BusService>(`/partner/bus/services/${id}/classes/${encodeURIComponent(code)}`, { method: 'PATCH', body: { baseFare } }),
});
