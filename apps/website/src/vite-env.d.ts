/// <reference types="vite/client" />
interface ImportMetaEnv {
  /** Public URL of this website, used for canonical links, Open Graph and the sitemap. */
  readonly VITE_SITE_URL?: string;
  /** Where the Click customer app (web) runs. */
  readonly VITE_CUSTOMER_APP_URL?: string;
  /** Where the Click Partner app runs. */
  readonly VITE_PARTNER_APP_URL?: string;
  readonly VITE_OS_APP_URL?: string;
  /** Official phone number and hours shown on Contact and in the footer (empty = hidden). */
  readonly VITE_CONTACT_PHONE?: string;
  readonly VITE_CONTACT_HOURS?: string;
  readonly VITE_API_BASE_URL?: string;
}
interface ImportMeta { readonly env: ImportMetaEnv }
