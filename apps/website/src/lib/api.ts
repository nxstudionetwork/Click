import { authApi, createClickClient } from '@click/api';

/**
 * The website talks to the Click. API for two things only:
 *  - identity (phone sign-in / sign-up), with the same session wiring as the apps: in-memory access token,
 *    httpOnly refresh cookie, so a website sign-in carries into the Click. web app;
 *  - its own public endpoints under /site (contact form).
 */
const client = createClickClient({ baseUrl: import.meta.env.VITE_API_BASE_URL ?? '/api/v1', clientId: 'website' });

export const { http, session, refreshSession } = client;

export interface EnquiryInput {
  topic: string; name: string; email: string; phone?: string; organization?: string; message: string;
  page?: string; consent: boolean; mayPublish?: boolean; website?: string;
}

export const api = {
  auth: authApi(http),
  site: {
    topics: () => http.request<{ topics: { value: string; label: string }[] }>('/site/enquiry-topics', { auth: false }),
    sendEnquiry: (body: EnquiryInput) => http.request<{ reference: string; received: boolean; confirmationSent?: boolean }>('/site/enquiries', { method: 'POST', body, auth: false }),
    voices: () => http.request<{ voices: { name: string; context: string; quote: string; rating: number | null }[] }>('/site/voices', { auth: false }),
  },
};
