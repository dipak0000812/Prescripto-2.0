import { getRuntimeConfig } from "./runtimeConfig";

export function isPublicDemoMode(): boolean {
  return (
    getRuntimeConfig().publicDemo ??
    (typeof import.meta.env !== "undefined" ? import.meta.env.VITE_PUBLIC_DEMO === "true" : false)
  );
}
