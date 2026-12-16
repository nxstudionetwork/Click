import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { HOME_KEY, LIVE_POLL_MS, WORK_KEY } from '../home/queries';

export const PARCEL_KEY = ['partner', 'parcel'] as const;

export const useDeliveries = (q: { view: string; q: string; page: number }) =>
  useQuery({ queryKey: [...PARCEL_KEY, 'deliveries', q], queryFn: () => api.parcel.deliveries(q), placeholderData: keepPreviousData,
    refetchInterval: LIVE_POLL_MS, refetchIntervalInBackground: false });
export const useDelivery = (id: string | null) =>
  useQuery({ queryKey: [...PARCEL_KEY, 'delivery', id], queryFn: () => api.parcel.delivery(id!), enabled: !!id, refetchInterval: LIVE_POLL_MS });
export const useParcelPrefs = () => useQuery({ queryKey: [...PARCEL_KEY, 'prefs'], queryFn: () => api.parcel.prefs() });
export const useParcelPerformance = (days: number) =>
  useQuery({ queryKey: [...PARCEL_KEY, 'performance', days], queryFn: () => api.parcel.performance(days), placeholderData: keepPreviousData });

export function useDeliveryAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action, code, reason }: { id: string; action: string; code?: string; reason?: string }) => api.parcel.act(id, action, { code, reason }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: PARCEL_KEY });
      void qc.invalidateQueries({ queryKey: HOME_KEY });
      void qc.invalidateQueries({ queryKey: WORK_KEY });
    },
  });
}

export function useUpdateParcelPrefs() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Parameters<typeof api.parcel.updatePrefs>[0]) => api.parcel.updatePrefs(body),
    onSuccess: (data) => { qc.setQueryData([...PARCEL_KEY, 'prefs'], data); void qc.invalidateQueries({ queryKey: [...PARCEL_KEY, 'deliveries'] }); },
  });
}
