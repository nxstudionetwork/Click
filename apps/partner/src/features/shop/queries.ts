import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { HOME_KEY } from '../home/queries';

export const SHOP_KEY = ['partner', 'shop'] as const;

export const useShopProducts = (q: { view: string; q: string; page: number }) =>
  useQuery({ queryKey: [...SHOP_KEY, 'products', q], queryFn: () => api.shop.products(q), placeholderData: keepPreviousData });
export const useShopProduct = (id: string | null) =>
  useQuery({ queryKey: [...SHOP_KEY, 'product', id], queryFn: () => api.shop.product(id!), enabled: !!id });
export const useShopHistory = () => useQuery({ queryKey: [...SHOP_KEY, 'history'], queryFn: () => api.shop.stockHistory() });
export const useShopHours = () => useQuery({ queryKey: [...SHOP_KEY, 'hours'], queryFn: () => api.shop.hours() });
export const useShopInsights = (days: number) =>
  useQuery({ queryKey: [...SHOP_KEY, 'insights', days], queryFn: () => api.shop.insights(days), placeholderData: keepPreviousData });

export function useShopMutation<T>(fn: (v: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => { void qc.invalidateQueries({ queryKey: SHOP_KEY }); void qc.invalidateQueries({ queryKey: HOME_KEY }); },
  });
}
