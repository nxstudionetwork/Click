import type { HttpClient } from './http';
import type { Money, UUID } from './types';

/** Click Partner — Shop mode (/partner/shop/* on the backend, apps/stores/partner_store.py). */

export type ShopProductState = 'ok' | 'low' | 'out' | 'untracked' | 'off' | 'hidden';
export interface ShopProduct {
  id: UUID; name: string; brand: string; unit: string; price: Money; mrp: Money | null; stock: number | null; isAvailable: boolean; isActive: boolean;
  barcode: string; image: string; state: ShopProductState; unitsSold: number; grocery: boolean; variants: number | null; category: string;
  deal: { id: UUID; percentOff: number; endsAt: string; kind: string } | null;
}
export interface PartnerShopProductDetail extends Omit<ShopProduct, 'variants'> {
  description: string; returnDays: number | null; warranty: string; isCodAvailable: boolean; maxPerOrder: number | null; categoryId: UUID | null;
  images: { id: UUID; src: string; srcSet: string; width: number | null; height: number | null; alt: string }[];
  variants: { id: UUID; options: { name: string; value: string }[]; sku: string; price: Money; mrp: Money | null; stock: number | null; isActive: boolean }[];
  deals: { id: UUID; kind: string; kindLabel: string; percentOff: number; startsAt: string; endsAt: string; isActive: boolean; quantityLimit: number | null; unitsSold: number }[];
}
export interface ShopProducts {
  views: { key: string; label: string; count: number }[]; results: ShopProduct[]; page: number; total: number; hasMore: boolean;
  store: { id: UUID; name: string; type: string; isOpen: boolean }; categories: { id: UUID; name: string }[];
}
export interface ShopStockHistory {
  moves: { id: UUID; product: string; change: number; stockAfter: number; reason: string; note: string; by: string; at: string }[];
  reasons: { value: string; label: string }[];
}
export interface ShopHours {
  store: { id: UUID; name: string; isOpen: boolean; accepting: boolean };
  hours: { weekday: number; day: string; slots: { opensAt: string; closesAt: string }[] }[];
}
export interface ShopInsights {
  days: number; orders: number; sales: Money; avgOrder: Money | null; cancellationRate: number | null; customers: number; repeatCustomers: number;
  top: { name: string; units: number; value: Money }[]; peakHours: { hour: number; orders: number }[]; lowStock: number; outOfStock: number; note: string;
}

export const partnerShopApi = (http: HttpClient) => ({
  products: (q: { view?: string; q?: string; page?: number }) => http.request<ShopProducts>('/partner/shop/products', { query: q }),
  product: (id: UUID) => http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}`),
  createProduct: (body: Record<string, unknown>) => http.request<PartnerShopProductDetail>('/partner/shop/products', { method: 'POST', body }),
  updateProduct: (id: UUID, body: Record<string, unknown>) => http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}`, { method: 'PATCH', body }),
  adjustStock: (id: UUID, body: { change: number; reason: string; note?: string }) =>
    http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}/stock`, { method: 'POST', body }),
  addVariant: (id: UUID, body: Record<string, unknown>) => http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}/variants`, { method: 'POST', body }),
  updateVariant: (id: UUID, vid: UUID, body: Record<string, unknown>) =>
    http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}/variants/${vid}`, { method: 'PATCH', body }),
  addPhoto: (id: UUID, file: File) => {
    const body = new FormData();
    body.append('file', file);
    return http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}/photos`, { method: 'POST', body });
  },
  removePhoto: (id: UUID, imageId: UUID) => http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}/photos/${imageId}`, { method: 'DELETE' }),
  deal: (id: UUID, body: { percentOff?: number; endsAt?: string; kind?: string; quantityLimit?: number; dealId?: UUID }) =>
    http.request<PartnerShopProductDetail>(`/partner/shop/products/${id}/deals`, { method: 'POST', body }),
  stockHistory: () => http.request<ShopStockHistory>('/partner/shop/stock-history'),
  hours: () => http.request<ShopHours>('/partner/shop/hours'),
  setHours: (hours: ShopHours['hours']) =>
    http.request<ShopHours>('/partner/shop/hours', { method: 'PUT', body: { hours: hours.map(({ weekday, slots }) => ({ weekday, slots })) } }),
  insights: (days = 30) => http.request<ShopInsights>('/partner/shop/insights', { query: { days } }),
});
