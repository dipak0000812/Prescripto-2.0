export type AppRoute =
  | "landing"
  | "care"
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
};

const PATH_ROUTE_MAP: Record<string, AppRoute> = {
  "/": "landing",
  "/index.html": "landing",
  "/care": "care",
  "/track": "track",
  "/provider": "provider",
  "/staff": "staff",
  "/admin": "admin",
  "/privacy": "legal",
  "/terms": "legal",
  "/contact": "legal",
};

export function parseRoute(pathname: string, search: string): AppRoute {
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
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

export function routeToPath(route: Exclude<AppRoute, "legal">, trackingCode?: string | null): string {
  if (route === "landing") {
    return "/";
  }
  if (route === "track" && trackingCode && trackingCode.trim()) {
    return `/track?code=${encodeURIComponent(trackingCode.trim().toUpperCase())}`;
  }
  return `/${route}`;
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
  return true;
}

export function resolvePostAuthRoute(currentRoute: AppRoute, auth: AuthIdentity): AppRoute {
  if (currentRoute === "provider" || currentRoute === "staff" || currentRoute === "admin") {
    return currentRoute;
  }
  return routeForAuthenticatedUser(auth) ?? currentRoute;
}
