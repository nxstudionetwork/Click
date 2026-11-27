import type { HttpClient } from './http';
import type { Money, UUID, WorkItem } from './types';

/** Click Partner — Services mode (/partner/services/* on the backend, apps/professionals/partner_services.py). */

export interface ServiceJobs {
  views: { key: 'requests' | 'active' | 'history'; label: string; count: number }[];
  results: WorkItem[]; page: number; hasMore: boolean; available: boolean;
}

export interface ServiceJobDetail {
  item: WorkItem; number: string; status: string; statusLabel: string; offer: boolean;
  job: { name: string; category: string; pricing: string; pricingLabel: string; includes: string[]; excludes: string[]; durationMinutes: number; minHours: number };
  customer: { name: string; phone: string };
  address: { label: string; line: string; area: string; lat: number; lng: number };
  description: string; mode: string; scheduledStart: string | null; scheduledEnd: string | null;
  pricing: { unitPrice: Money | null; hours: number | null; inspectionFee: Money | null; agreed: Money | null; billedHours: string | null;
    discount: Money; tax: Money; total: Money | null; paymentMethod: string };
  quotes: { amount: Money; note: string; status: string; statusLabel: string; at: string }[];
  needs: { quote: boolean; hours: boolean };
  timeline: { to: string; note: string; at: string }[];
  cancelReason: string;
}

export interface ServicesCatalog {
  categories: { id: UUID; name: string; profession: string; offered: boolean; primary: boolean;
    jobs: { id: UUID; name: string; pricing: string; pricingLabel: string; catalogPrice: Money | null; ownPrice: Money | null; priceLabel: string;
      durationMinutes: number; instant: boolean; schedulable: boolean; minHours: number }[] }[];
  instantEnabled: boolean; quoteJobs: boolean; note: string;
}

export interface ServicesSchedule {
  hours: { weekday: number; day: string; slots: { startsAt: string; endsAt: string }[] }[];
  timeOff: { id: UUID; startsOn: string; endsOn: string; reason: string }[];
  upcoming: number;
}

export interface ServicesPortfolio { photos: { id: UUID; url: string; caption: string; category: string }[]; max: number }

export interface ServicesPerformance {
  days: number; currency: string; completed: number; value: Money; cash: Money; paidViaClick: Money; cancelled: number;
  acceptanceRate: number | null; quoteApprovalRate: number | null;
  rating: { overall: string; count: number; periodAverage: number | null; periodCount: number };
  recentReviews: { stars: number; comment: string; at: string }[];
  byDay: { date: string; jobs: number; value: Money }[]; byService: { name: string; jobs: number; value: Money }[]; note: string;
}

export const servicesPartnerApi = (http: HttpClient) => ({
  jobs: (q: { view?: string; q?: string; page?: number }) => http.request<ServiceJobs>('/partner/services/jobs', { query: q }),
  job: (id: UUID) => http.request<ServiceJobDetail>(`/partner/services/jobs/${id}`),
  act: (id: UUID, action: string, body: { amount?: string; note?: string; hours?: string } = {}) =>
    http.request<ServiceJobDetail | { declined: true }>(`/partner/services/jobs/${id}/${action}`, { method: 'POST', body }),
  catalog: () => http.request<ServicesCatalog>('/partner/services/catalog'),
  setFlags: (body: { instantEnabled?: boolean; quoteJobs?: boolean }) => http.request<ServicesCatalog>('/partner/services/catalog', { method: 'PATCH', body }),
  setService: (categoryId: UUID, offered: boolean) =>
    http.request<ServicesCatalog>(`/partner/services/catalog/categories/${categoryId}`, { method: 'POST', body: { offered } }),
  setPrice: (jobId: UUID, price: string | null) => http.request<ServicesCatalog>(`/partner/services/catalog/jobs/${jobId}/price`, { method: 'PUT', body: { price } }),
  schedule: () => http.request<ServicesSchedule>('/partner/services/schedule'),
  setHours: (hours: ServicesSchedule['hours']) =>
    http.request<ServicesSchedule>('/partner/services/schedule', { method: 'PUT', body: { hours: hours.map(({ weekday, slots }) => ({ weekday, slots })) } }),
  addTimeOff: (body: { startsOn: string; endsOn: string; reason?: string }) => http.request<ServicesSchedule>('/partner/services/time-off', { method: 'POST', body }),
  removeTimeOff: (id: UUID) => http.request<ServicesSchedule>(`/partner/services/time-off/${id}`, { method: 'DELETE' }),
  portfolio: () => http.request<ServicesPortfolio>('/partner/services/portfolio'),
  addPhoto: (file: File, caption = '') => {
    const body = new FormData();
    body.append('file', file);
    body.append('caption', caption);
    return http.request<ServicesPortfolio>('/partner/services/portfolio', { method: 'POST', body });
  },
  removePhoto: (id: UUID) => http.request<ServicesPortfolio>(`/partner/services/portfolio/${id}`, { method: 'DELETE' }),
  performance: (days = 30) => http.request<ServicesPerformance>('/partner/services/performance', { query: { days } }),
});
