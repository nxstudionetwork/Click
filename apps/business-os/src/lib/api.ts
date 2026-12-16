import { ApiError, createClickClient, osApi, osHomeApi, osModuleApi, peopleApi } from '@click/api';

/**
 * Business OS has its own session (separate cookie `click_os_refresh`, refreshed at /os/auth/refresh) so being signed
 * in to the customer or partner app never signs anyone in here, and vice versa.
 */
const client = createClickClient({
  baseUrl: import.meta.env.VITE_API_BASE_URL ?? '/api/v1',
  clientId: 'business-os',
  refresh: (http) => osApi(http).auth.refresh(),
});

export const { http, session, refreshSession, restoreSession } = client;
export const api = osApi(http);
export const home = osHomeApi(http);
export const people = peopleApi(http);
export const access = osModuleApi(http, '/os/access');
export const finance = osModuleApi(http, '/os/finance');
export const procurement = osModuleApi(http, '/os/procurement');
export const inventory = osModuleApi(http, '/os/inventory');
export const supplyChain = osModuleApi(http, '/os/supply-chain');
export const partnersOs = osModuleApi(http, '/os/partners');
export const sales = osModuleApi(http, '/os/sales');
export const crm = osModuleApi(http, '/os/crm');
export const buddyOs = osModuleApi(http, '/os/buddy');
export const locationsApi = osModuleApi(http, '/os/locations');
export const opsApi = osModuleApi(http, '/os/operations');
export const mktApi = osModuleApi(http, '/os/marketing');
export const prjApi = osModuleApi(http, '/os/projects');
export const legalApi = osModuleApi(http, '/os/legal');
export const riskApi = osModuleApi(http, '/os/risk');
export const assuranceApi = osModuleApi(http, '/os/assurance');
export const biApi = osModuleApi(http, '/os/analytics');
export const aiApi = osModuleApi(http, '/os/ai');
export const knowledgeApi = osModuleApi(http, '/os/knowledge');
export const commsApi = osModuleApi(http, '/os/comms');
export const sysadminApi = osModuleApi(http, '/os/sysadmin');
export const integrationsApi = osModuleApi(http, '/os/integrations');

export function apiMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return 'Something went wrong. Please try again.';
}

export function errorCode(err: unknown): string | null {
  return err instanceof ApiError ? err.code : null;
}

export function fieldErrors(err: unknown): Record<string, string> {
  return err instanceof ApiError ? err.fieldErrors() : {};
}
