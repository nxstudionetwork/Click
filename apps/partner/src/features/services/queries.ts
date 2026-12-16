import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { HOME_KEY, LIVE_POLL_MS, WORK_KEY } from '../home/queries';

export const SERVICES_KEY = ['partner', 'services'] as const;

export const useServiceJobs = (q: { view: string; q: string; page: number }) =>
  useQuery({ queryKey: [...SERVICES_KEY, 'jobs', q], queryFn: () => api.services.jobs(q), placeholderData: keepPreviousData,
    refetchInterval: LIVE_POLL_MS, refetchIntervalInBackground: false });
export const useServiceJob = (id: string | null) =>
  useQuery({ queryKey: [...SERVICES_KEY, 'job', id], queryFn: () => api.services.job(id!), enabled: !!id, refetchInterval: LIVE_POLL_MS });
export const useServicesCatalog = () => useQuery({ queryKey: [...SERVICES_KEY, 'catalog'], queryFn: () => api.services.catalog() });
export const useServicesSchedule = () => useQuery({ queryKey: [...SERVICES_KEY, 'schedule'], queryFn: () => api.services.schedule() });
export const useServicesPortfolio = () => useQuery({ queryKey: [...SERVICES_KEY, 'portfolio'], queryFn: () => api.services.portfolio() });
export const useServicesPerformance = (days: number) =>
  useQuery({ queryKey: [...SERVICES_KEY, 'performance', days], queryFn: () => api.services.performance(days), placeholderData: keepPreviousData });

export function useServicesMutation<T>(fn: (v: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: SERVICES_KEY });
      void qc.invalidateQueries({ queryKey: HOME_KEY });
      void qc.invalidateQueries({ queryKey: WORK_KEY });
    },
  });
}
