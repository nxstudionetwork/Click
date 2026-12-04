import type { HttpClient } from './http';
import type { Money, PartnerField, UUID } from './types';

/**
 * Click Partner — account (/partner/profile, /payments, /wallet, /settings, /activity; backend apps/partners/account.py).
 * Profile and payout edits never change the live record directly: Click inspects them in the Business OS first.
 */

export type ChangeStatus = 'pending' | 'approved' | 'rejected' | 'changes_requested' | 'withdrawn';
export interface PartnerChange {
  id: UUID; kind: 'profile' | 'payout'; status: ChangeStatus; statusLabel: string; reviewNote: string;
  submittedAt: string; decidedAt: string | null; reference: string;
  changes: { field: string; label: string; old: unknown; new: unknown }[];
}

export interface PartnerAddressInput {
  line1?: string; line2?: string; landmark?: string; city?: string; state?: string; postalCode?: string;
  latitude?: string; longitude?: string; serviceArea?: string; serviceRadiusKm?: string;
}

export interface LiveProfile {
  businessName: string; contactName: string; email: string; businessPhone: string; website: string; description: string;
  logoUrl: string; coverUrl: string; details: Record<string, unknown>; address: PartnerAddressInput;
}

export interface ProfileCompletion { percent: number; missing: { key: string; label: string }[] }

export interface PartnerProfileView {
  live: LiveProfile;
  pending: PartnerChange | null;
  lastDecision: PartnerChange | null;
  completion: ProfileCompletion;
  fields: PartnerField[];
  identity: { individual: boolean; businessNameLabel: string; businessNameHelp?: string };
  location: { title?: string; addressLabel?: string; serviceArea: boolean; serviceRadius: boolean };
  category: { slug: string; name: string; type: string };
}

export type ProfileEdit = Partial<Omit<LiveProfile, 'address'>> & { address?: PartnerAddressInput };

export interface PayoutAccount {
  id: UUID; method: 'bank' | 'upi'; methodLabel: string; holderName: string; bankName: string; masked: string; ifsc: string;
  verifiedAt: string | null;
}

export interface PartnerPayments {
  payoutAccount: PayoutAccount | null;
  pending: PartnerChange | null;
  agreement: {
    commissionPct: string; platformFeePct: string; fixedFee: Money; taxOnFeesPct: string; settlementFrequency: string;
    paymentTermsDays: number; model: string; ownAgreement: boolean;
  } | null;
  settlements: {
    id: UUID; number: string; periodTo: string; status: string; statusLabel: string; transactions: number; gross: Money;
    commission: Money; fees: Money; refunds: Money; adjustments: Money; netPayable: Money; paidAt: string | null;
  }[];
  currency: string;
}

export interface PayoutAccountInput {
  method: 'bank' | 'upi'; holderName: string; bankName?: string; accountNumber?: string; confirmAccountNumber?: string;
  ifsc?: string; upiId?: string;
}

export interface PartnerWallet {
  balance: Money; pendingSales: Money; adjustments: Money; paidTotal: Money;
  lastPayout: { amount: Money; at: string } | null; settlementFrequency: string | null; payoutAccount: PayoutAccount | null;
  transactions: { id: string; kind: string; label: string; at: string; gross: Money; commission: Money; amount: Money; status: string }[];
  page: number; hasMore: boolean; currency: string;
}

export interface PartnerSettings {
  notify: { key: string; label: string; on: boolean; locked: boolean }[];
  emailSummary: boolean; sound: boolean; language: string; languages: { value: string; label: string }[];
  account: { partnerCode: string; status: string; phone: string };
}

export interface PartnerActivity {
  status: {
    availability: { on: boolean; label: string; hint: string; blockedReason: string } | null;
    verification: { verified: boolean; label: string };
    actionRequired: number; active: number; workNoun: string;
    profileInInspection: boolean; payoutInInspection: boolean; profilePercent: number;
  };
  activity: { kind: string; icon: string; title: string; body: string; at: string; link: string }[];
}

export const partnerAccountApi = (http: HttpClient) => ({
  profile: () => http.request<PartnerProfileView>('/partner/profile'),
  submitProfile: (body: ProfileEdit) => http.request<PartnerProfileView>('/partner/profile', { method: 'POST', body }),
  uploadImage: (file: File, kind: 'logo' | 'cover') => {
    const body = new FormData();
    body.append('file', file);
    body.append('kind', kind);
    return http.request<{ url: string }>('/partner/profile/media', { method: 'POST', body });
  },
  withdraw: (id: UUID) => http.request<void>(`/partner/changes/${id}`, { method: 'DELETE' }),
  payments: () => http.request<PartnerPayments>('/partner/payments'),
  submitPayout: (body: PayoutAccountInput) => http.request<PartnerPayments>('/partner/payments/payout-account', { method: 'POST', body }),
  wallet: (page = 1) => http.request<PartnerWallet>('/partner/wallet', { query: { page } }),
  settings: () => http.request<PartnerSettings>('/partner/settings'),
  updateSettings: (body: Partial<{ notify: Record<string, boolean>; emailSummary: boolean; sound: boolean; language: string }>) =>
    http.request<PartnerSettings>('/partner/settings', { method: 'PATCH', body }),
  activity: () => http.request<PartnerActivity>('/partner/activity'),
});
