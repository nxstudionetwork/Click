import type { HttpClient } from './http';
import type { Money, UUID } from './types';
import type { PartnerDocumentStatus } from './partner-driver';

/** Click Partner — Pharmacy mode (/partner/pharmacy/* on the backend, apps/pharma/partner_pharmacy.py). */

export interface PharmacyRx {
  id: UUID; reference: string; status: string; statusLabel: string; customer: string; note: string; pharmacistNote: string;
  alternativeNote: string; fileName: string; fileType: string; fileUrl: string; uploadedAt: string; reviewedAt: string | null;
  validUntil: string | null; approvedItems: { id: UUID; name: string }[]; order: { id: UUID; number: string } | null; canReview: boolean;
}
export interface PharmacyRxQueue {
  views: { key: string; label: string; count: number }[]; results: PharmacyRx[];
  rxProducts: { id: UUID; name: string; unit: string }[]; defaultValidDays: number;
}
export interface RxReview {
  outcome: 'verified' | 'partial' | 'clarification' | 'rejected'; note?: string; approvedProductIds?: UUID[]; alternativeNote?: string; validDays?: number;
}

export interface Medicine {
  id: UUID; name: string; brand: string; unit: string; price: Money; mrp: Money | null; requiresPrescription: boolean; stock: number | null;
  isAvailable: boolean; isActive: boolean; barcode: string; description: string; unitsSold: number;
  state: 'ok' | 'low' | 'out' | 'untracked' | 'off' | 'hidden';
}
export interface Medicines {
  views: { key: string; label: string; count: number }[]; results: Medicine[]; lowStockThreshold: number;
  reasons: { value: string; label: string }[];
}
export interface StockHistory {
  moves: { id: UUID; medicine: string; change: number; stockAfter: number; reason: string; note: string; batch: string; expiresOn: string | null; by: string; at: string }[];
  expiring: { medicine: string; batch: string; expiresOn: string; units: number; expired: boolean }[];
}
export interface PharmacyCompliance {
  pharmacistName: string; pharmacistRegistration: string; lowStockThreshold: number; rxValidDays: number;
  documents: PartnerDocumentStatus[]; rxOnlyListed: number; awaitingReview: number; rules: string[]; ready: boolean;
}
export interface PharmacyInsights {
  days: number; orders: number; sales: Money; avgOrder: Money | null; prescriptions: number; reviewed: number;
  approvalRate: number | null; avgReviewHours: number | null; lowStock: number; outOfStock: number;
  top: { name: string; units: number }[]; note: string;
}

export const pharmacyApi = (http: HttpClient) => ({
  prescriptions: (view = 'review', q = '') => http.request<PharmacyRxQueue>('/partner/pharmacy/prescriptions', { query: { view, q } }),
  review: (id: UUID, body: RxReview) => http.request<PharmacyRx>(`/partner/pharmacy/prescriptions/${id}/review`, { method: 'POST', body }),
  medicines: (view = 'all', q = '') => http.request<Medicines>('/partner/pharmacy/medicines', { query: { view, q } }),
  createMedicine: (body: Record<string, unknown>) => http.request<Medicine>('/partner/pharmacy/medicines', { method: 'POST', body }),
  updateMedicine: (id: UUID, body: Record<string, unknown>) => http.request<Medicine>(`/partner/pharmacy/medicines/${id}`, { method: 'PATCH', body }),
  adjustStock: (id: UUID, body: { change: number; reason: string; note?: string; batch?: string; expiresOn?: string }) =>
    http.request<Medicine>(`/partner/pharmacy/medicines/${id}/stock`, { method: 'POST', body }),
  stockHistory: (medicine?: UUID) => http.request<StockHistory>('/partner/pharmacy/stock-history', { query: { medicine } }),
  compliance: () => http.request<PharmacyCompliance>('/partner/pharmacy/compliance'),
  updateCompliance: (body: Partial<{ pharmacistName: string; pharmacistRegistration: string; lowStockThreshold: number; rxValidDays: number }>) =>
    http.request<PharmacyCompliance>('/partner/pharmacy/compliance', { method: 'PATCH', body }),
  insights: (days = 30) => http.request<PharmacyInsights>('/partner/pharmacy/insights', { query: { days } }),
});
