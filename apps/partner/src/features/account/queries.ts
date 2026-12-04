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
export const useSettings = (enabled = true) =>
  useQuery({ queryKey: [...ACCOUNT_KEY, 'settings'], queryFn: () => api.account.settings(), staleTime: 60_000, enabled });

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

const TEAM_KEY = [...ACCOUNT_KEY, 'team'] as const;
export const useTeam = () => useQuery({ queryKey: TEAM_KEY, queryFn: () => api.account.team(), staleTime: 15_000 });

export function useTeamMutations() {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: TEAM_KEY });
  return {
    invite: useMutation({ mutationFn: (b: Parameters<typeof api.account.invite>[0]) => api.account.invite(b), onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, ...b }: { id: string; role?: 'manager' | 'staff'; isActive?: boolean }) => api.account.updateMember(id, b), onSuccess: done }),
    remove: useMutation({ mutationFn: (id: string) => api.account.removeMember(id), onSuccess: done }),
  };
}

export const useReviews = (q: { days?: number; stars?: number; withComment?: boolean; page: number }) =>
  useQuery({ queryKey: [...ACCOUNT_KEY, 'reviews', q], queryFn: () => api.account.reviews(q), placeholderData: keepPreviousData, staleTime: 60_000 });

const SUPPORT_KEY = [...ACCOUNT_KEY, 'support'] as const;
export const useSupportRequests = (enabled = true) =>
  useQuery({ queryKey: SUPPORT_KEY, queryFn: () => api.account.supportRequests(), staleTime: 15_000, enabled });
export const useSupportRequest = (id: string) =>
  useQuery({ queryKey: [...SUPPORT_KEY, id], queryFn: () => api.account.supportRequest(id), refetchInterval: 30_000 });

export function useSupportMutations() {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: SUPPORT_KEY });
  return {
    raise: useMutation({ mutationFn: (b: { category: string; subject: string; message: string }) => api.account.raiseRequest(b), onSuccess: done }),
    reply: useMutation({ mutationFn: ({ id, body }: { id: string; body: string }) => api.account.replyRequest(id, body), onSuccess: done }),
    close: useMutation({ mutationFn: (id: string) => api.account.closeRequest(id), onSuccess: done }),
  };
}
