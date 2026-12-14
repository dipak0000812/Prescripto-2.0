export type ZenkaiRuntimeConfig = {
  apiBaseUrl?: string;
  auth0Domain?: string;
  auth0ClientId?: string;
  auth0Audience?: string;
  contactPhone?: string;
  supportEmail?: string;
  publicDemo?: boolean;
};

declare global {
  interface Window {
    __ZENKAI_CONFIG__?: ZenkaiRuntimeConfig;
  }
}

export function getRuntimeConfig(): ZenkaiRuntimeConfig {
  return typeof window === "undefined" ? {} : (window.__ZENKAI_CONFIG__ ?? {});
}
