import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { HOME_KEY, LIVE_POLL_MS } from '../home/queries';

export const PHARMACY_KEY = ['partner', 'pharmacy'] as const;

export const useRxQueue = (view: string, q: string) =>
  useQuery({ queryKey: [...PHARMACY_KEY, 'rx', view, q], queryFn: () => api.pharmacy.prescriptions(view, q), placeholderData: keepPreviousData,
    refetchInterval: LIVE_POLL_MS * 2, refetchIntervalInBackground: false });
export const useMedicines = (view: string, q: string) =>
  useQuery({ queryKey: [...PHARMACY_KEY, 'medicines', view, q], queryFn: () => api.pharmacy.medicines(view, q), placeholderData: keepPreviousData });
export const useStockHistory = () => useQuery({ queryKey: [...PHARMACY_KEY, 'history'], queryFn: () => api.pharmacy.stockHistory() });
export const useCompliance = () => useQuery({ queryKey: [...PHARMACY_KEY, 'compliance'], queryFn: () => api.pharmacy.compliance() });
export const usePharmacyInsights = (days: number) =>
  useQuery({ queryKey: [...PHARMACY_KEY, 'insights', days], queryFn: () => api.pharmacy.insights(days), placeholderData: keepPreviousData });

export function usePharmacyMutation<T>(fn: (v: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => { void qc.invalidateQueries({ queryKey: PHARMACY_KEY }); void qc.invalidateQueries({ queryKey: HOME_KEY }); },
  });
}
