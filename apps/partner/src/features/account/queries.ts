import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { PayoutAccountInput, ProfileEdit } from '@click/api';
import { api } from '../../lib/api';
import { PARTNER_QUERY_KEY } from '../../session/PartnerSession';

export const ACCOUNT_KEY = ['partner', 'account'] as const;
const ACTIVITY_KEY = ['partner', 'activity'] as const;

function useRefresh() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ACCOUNT_KEY });
    void qc.invalidateQueries({ queryKey: ACTIVITY_KEY });
    void qc.invalidateQueries({ queryKey: PARTNER_QUERY_KEY });
  };
}

export const useProfile = () => useQuery({ queryKey: [...ACCOUNT_KEY, 'profile'], queryFn: () => api.account.profile(), staleTime: 15_000 });
export const usePayments = () => useQuery({ queryKey: [...ACCOUNT_KEY, 'payments'], queryFn: () => api.account.payments(), staleTime: 15_000 });
export const useWallet = (page: number) =>
  useQuery({ queryKey: [...ACCOUNT_KEY, 'wallet', page], queryFn: () => api.account.wallet(page), placeholderData: keepPreviousData, staleTime: 15_000 });
export const useSettings = () => useQuery({ queryKey: [...ACCOUNT_KEY, 'settings'], queryFn: () => api.account.settings(), staleTime: 60_000 });

export function useSubmitProfile() {
  const done = useRefresh();
  return useMutation({ mutationFn: (body: ProfileEdit) => api.account.submitProfile(body), onSuccess: done });
}

export function useSubmitPayout() {
  const done = useRefresh();
  return useMutation({ mutationFn: (body: PayoutAccountInput) => api.account.submitPayout(body), onSuccess: done });
}

export function useWithdraw() {
  const done = useRefresh();
  return useMutation({ mutationFn: (id: string) => api.account.withdraw(id), onSettled: done });
}

export function useUploadImage() {
  return useMutation({ mutationFn: ({ file, kind }: { file: File; kind: 'logo' | 'cover' }) => api.account.uploadImage(file, kind) });
}

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Parameters<typeof api.account.updateSettings>[0]) => api.account.updateSettings(body),
    onSuccess: (data) => qc.setQueryData([...ACCOUNT_KEY, 'settings'], data),
  });
}
