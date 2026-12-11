import { getRuntimeConfig } from "./runtimeConfig";

export function isPublicDemoMode(): boolean {
  return getRuntimeConfig().publicDemo ?? import.meta.env.VITE_PUBLIC_DEMO === "true";
}
