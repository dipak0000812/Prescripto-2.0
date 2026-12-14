export type AppRoute =
  | "landing"
  | "care"
  | "providers"
  | "providerProfile"
  | "dashboard"
  | "track"
  | "provider"
  | "staff"
  | "admin"
  | "legal";

export type AuthIdentity = {
  roles: string[];
  permissions: string[];
};

const PORTAL_QUERY_MAP: Record<string, AppRoute> = {
  provider: "provider",
  staff: "staff",
  admin: "admin",
  dashboard: "dashboard",
  providers: "providers",
};

const PATH_ROUTE_MAP: Record<string, AppRoute> = {
  "/": "landing",
  "/index.html": "landing",
  "/care": "care",
  "/providers": "providers",
  "/dashboard": "dashboard",
  "/track": "track",
  "/provider": "provider",
  "/staff": "staff",
  "/admin": "admin",
  "/privacy": "legal",
  "/terms": "legal",
  "/contact": "legal",
};

export function parseProviderIdFromPath(pathname: string): string | null {
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
  const match = /^\/providers\/([^/]+)$/.exec(normalizedPath);
  return match ? decodeURIComponent(match[1]) : null;
}

export function parseRoute(pathname: string, search: string): AppRoute {
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
  if (parseProviderIdFromPath(normalizedPath)) {
    return "providerProfile";
  }
  if (normalizedPath in PATH_ROUTE_MAP && normalizedPath !== "/" && normalizedPath !== "/index.html") {
    return PATH_ROUTE_MAP[normalizedPath];
  }
  const params = new URLSearchParams(search);
  const portal = params.get("portal");
  if (portal && portal in PORTAL_QUERY_MAP) {
    return PORTAL_QUERY_MAP[portal];
  }
  if (params.get("workspace") === "care") {
    return "care";
  }
  return PATH_ROUTE_MAP[normalizedPath] ?? "landing";
}

export function routeToPath(
  route: Exclude<AppRoute, "legal">,
  trackingOrOptions?:
    | string
    | null
    | { trackingCode?: string | null; providerId?: string | null },
): string {
  if (route === "landing") {
    return "/";
  }
  if (route === "providerProfile") {
    const providerId =
      typeof trackingOrOptions === "object" && trackingOrOptions !== null
        ? trackingOrOptions.providerId
        : null;
    return providerId ? `/providers/${encodeURIComponent(providerId)}` : "/providers";
  }
  const trackingCode =
    typeof trackingOrOptions === "string"
      ? trackingOrOptions
      : typeof trackingOrOptions === "object" && trackingOrOptions !== null
        ? trackingOrOptions.trackingCode
        : null;
  if (route === "track" && trackingCode && trackingCode.trim()) {
    return `/track?code=${encodeURIComponent(trackingCode.trim().toUpperCase())}`;
  }
  return `/${route}`;
}

export function isPatientIdentity(auth: AuthIdentity): boolean {
  return (
    auth.roles.includes("patient") ||
    auth.permissions.includes("create:care_requests") ||
    auth.permissions.includes("read:own_care_requests")
  );
}

export function routeForAuthenticatedUser(auth: AuthIdentity): AppRoute | null {
  if (auth.permissions.includes("view:admin_dashboard") || auth.roles.includes("admin")) {
    return "admin";
  }
  if (auth.permissions.includes("read:operator") || auth.roles.includes("staff")) {
    return "staff";
  }
  if (auth.roles.includes("provider") || auth.roles.includes("provider_applicant")) {
    return "provider";
  }
  if (isPatientIdentity(auth)) {
    return "dashboard";
  }
  return null;
}

export function hasRouteAccess(route: AppRoute, auth: AuthIdentity): boolean {
  if (route === "admin") {
    return auth.permissions.includes("view:admin_dashboard") || auth.roles.includes("admin");
  }
  if (route === "staff") {
    return (
      auth.permissions.includes("read:operator") ||
      auth.roles.includes("staff") ||
      auth.roles.includes("admin")
    );
  }
  if (route === "provider") {
    return auth.roles.includes("provider") || auth.roles.includes("provider_applicant");
  }
  if (route === "dashboard") {
    return isPatientIdentity(auth);
  }
  return true;
}

export function resolvePostAuthRoute(
  currentRoute: AppRoute,
  auth: AuthIdentity,
  options?: { preserveSelectionRoute?: boolean },
): AppRoute {
  if (
    options?.preserveSelectionRoute &&
    (currentRoute === "care" || currentRoute === "providers" || currentRoute === "providerProfile") &&
    isPatientIdentity(auth)
  ) {
    return currentRoute;
  }
  if (
    currentRoute === "provider" ||
    currentRoute === "staff" ||
    currentRoute === "admin" ||
    currentRoute === "dashboard"
  ) {
    return currentRoute;
  }
  return routeForAuthenticatedUser(auth) ?? currentRoute;
}
