/**
 * Provider-neutral phone sign-in. The app talks only to this interface; Click OTP is the adapter today.
 * The SMS provider is chosen on the backend (CLICK_SMS_PROVIDER); a different identity provider would add an adapter here + a backend verifier in
 * apps/identity and change VITE_PHONE_AUTH_PROVIDER. No screen needs to change.
 */
export type OtpChannel = 'whatsapp' | 'sms';
export interface OtpChannels { whatsapp: boolean; sms: boolean }

export interface PhoneVerification {
  /** E.164 number the code was sent to. */
  phoneNumber: string;
  /** Where the code went: WhatsApp first, SMS as the second choice (or when WhatsApp couldn't deliver). */
  channel?: OtpChannel;
  /** Where a code could be sent, so the app can offer "Send by SMS instead". */
  channels?: OtpChannels;
  /** Verifies the code; returns a credential for POST /auth/identity/exchange. */
  confirm(code: string): Promise<{ provider: string; token: string }>;
}

export interface PhoneAuthProvider {
  id: string;
  /** Sends an OTP. `verifierContainer` can host a bot-protection widget if a future provider needs one. */
  start(phoneE164: string, verifierContainer?: HTMLElement, options?: { channel?: OtpChannel }): Promise<PhoneVerification>;
  /** Where codes can be sent right now (WhatsApp, SMS). */
  channels?(): Promise<OtpChannels>;
  /** Releases widgets/sessions held by the provider. */
  reset(): Promise<void>;
}

export type PhoneAuthErrorCode =
  | 'invalid_phone' | 'invalid_code' | 'code_expired' | 'too_many_requests' | 'quota_exceeded'
  | 'captcha_failed' | 'network' | 'not_configured' | 'unavailable' | 'unknown';

export class PhoneAuthError extends Error {
  constructor(readonly code: PhoneAuthErrorCode, message: string, readonly detail?: string) {
    super(message);
    this.name = 'PhoneAuthError';
  }
}

export const FRIENDLY: Record<PhoneAuthErrorCode, string> = {
  invalid_phone: 'That phone number doesn’t look right. Please check it and try again.',
  invalid_code: 'That code isn’t correct. Please try again.',
  code_expired: 'That code has expired. Tap “Resend code” to get a new one.',
  too_many_requests: 'Too many attempts. Please wait a moment and try again.',
  quota_exceeded: 'We can’t send more codes right now. Please try again a little later.',
  captcha_failed: 'We couldn’t confirm you’re not a robot. Please try again.',
  network: 'You seem to be offline. Check your connection and try again.',
  not_configured: 'Phone sign-in isn’t set up yet. Please try again later.',
  unavailable: 'Phone sign-in is temporarily unavailable. Please try again shortly.',
  unknown: 'Something went wrong. Please try again.',
};
