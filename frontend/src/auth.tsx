import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Auth0Provider, useAuth0 } from "@auth0/auth0-react";

import { syncAccount, type AccountSummary } from "./api";
import { AuthContext, unconfiguredAuthSession, type AuthLoginOptions } from "./authContext";
import { getRuntimeConfig } from "./runtimeConfig";

const runtimeConfig = getRuntimeConfig();
const domain = runtimeConfig.auth0Domain ?? import.meta.env.VITE_AUTH0_DOMAIN;
const clientId = runtimeConfig.auth0ClientId ?? import.meta.env.VITE_AUTH0_CLIENT_ID;
const audience = runtimeConfig.auth0Audience ?? import.meta.env.VITE_AUTH0_AUDIENCE;
const auth0Configured = Boolean(domain && clientId && audience);
const apiScopes = [
  "create:care_requests",
  "read:own_care_requests",
  "withdraw:own_care_requests",
  "submit:provider_application",
  "read:provider_referrals",
  "respond:provider_referrals",
  "read:operator",
  "manage:providers",
  "manage:referrals",
  "view:admin_dashboard",
  "read:notifications",
].join(" ");

function currentReturnTo(): string {
  return `${window.location.pathname}${window.location.search}${window.location.hash}`;
}

function onRedirectCallback(appState?: { returnTo?: string }) {
  const requested = appState?.returnTo ?? "/";
  const target = new URL(requested, window.location.origin);
  const returnTo =
    target.origin === window.location.origin
      ? `${target.pathname}${target.search}${target.hash}`
      : "/";
  window.location.replace(returnTo);
}

function isInteractiveAuthError(error: unknown): boolean {
  if (typeof error !== "object" || error === null || !("error" in error)) {
    return false;
  }
  const code = error.error;
  return (
    typeof code === "string" &&
    ["login_required", "consent_required", "missing_refresh_token"].includes(code)
  );
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Unable to restore your account";
}

function AuthContent({ children }: { children: ReactNode }) {
  const {
    isLoading,
    isAuthenticated,
    user,
    getAccessTokenSilently,
    loginWithRedirect,
    logout: auth0Logout,
  } = useAuth0();
  const [account, setAccount] = useState<AccountSummary | null>(null);
  const [accountLoading, setAccountLoading] = useState(false);
  const [accountError, setAccountError] = useState<string | null>(null);

  const getAccessToken = useCallback(async () => {
    if (!isAuthenticated) {
      throw new Error("Sign in is required to request an access token");
    }
    if (!audience) {
      throw new Error("Auth0 API audience is not configured");
    }
    try {
      const token = await getAccessTokenSilently({
        authorizationParams: { audience, scope: apiScopes },
      });
      if (!token) {
        throw new Error("Auth0 did not return an access token");
      }
      return token;
    } catch (error) {
      if (isInteractiveAuthError(error)) {
        await loginWithRedirect({ appState: { returnTo: currentReturnTo() } });
      }
      throw error;
    }
  }, [getAccessTokenSilently, isAuthenticated, loginWithRedirect]);

  const login = useCallback(
    async (options: AuthLoginOptions = {}) => {
      const requestedReturnTo = options.returnTo ?? currentReturnTo();
      const target = new URL(requestedReturnTo, window.location.origin);
      const returnTo =
        target.origin === window.location.origin
          ? `${target.pathname}${target.search}${target.hash}`
          : currentReturnTo();
      await loginWithRedirect({
        appState: { returnTo },
        authorizationParams: {
          ...(options.role ? { zenkai_signup_role: options.role } : {}),
          ...(options.screenHint ? { screen_hint: options.screenHint } : {}),
          ...(options.forcePrompt ? { prompt: "login" } : {}),
        },
      });
    },
    [loginWithRedirect],
  );

  const logout = useCallback(() => {
    void auth0Logout({
      logoutParams: { returnTo: window.location.origin },
    });
  }, [auth0Logout]);

  useEffect(() => {
    if (!isAuthenticated) {
      setAccount(null);
      setAccountError(null);
      setAccountLoading(false);
      return;
    }

    let active = true;
    setAccountLoading(true);
    setAccountError(null);
    void (async () => {
      try {
        const token = await getAccessToken();
        const synced = await syncAccount(async () => token, {
          email: user?.email,
          name: user?.name,
        });
        if (active) {
          setAccount(synced);
        }
      } catch (error) {
        if (active) {
          setAccount(null);
          setAccountError(errorMessage(error));
        }
      } finally {
        if (active) {
          setAccountLoading(false);
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [getAccessToken, isAuthenticated, user?.email, user?.name, user?.sub]);

  useEffect(() => {
    const handleExpiredSession = () => {
      void loginWithRedirect({ appState: { returnTo: currentReturnTo() } });
    };
    window.addEventListener("zenkai:auth-expired", handleExpiredSession);
    return () => window.removeEventListener("zenkai:auth-expired", handleExpiredSession);
  }, [loginWithRedirect]);

  return (
    <AuthContext.Provider
      value={{
        configured: auth0Configured,
        loading: isLoading,
        authenticated: isAuthenticated,
        userName: user?.name ?? user?.email ?? null,
        roles: account?.roles ?? [],
        permissions: account?.permissions ?? [],
        accountLoading,
        accountError,
        getAccessToken,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function AuthProvider({ children }: { children: ReactNode }) {
  if (!auth0Configured) {
    return (
      <AuthContext.Provider value={unconfiguredAuthSession}>
        {children}
      </AuthContext.Provider>
    );
  }

  return (
    <Auth0Provider
      domain={domain!}
      clientId={clientId!}
      cacheLocation="localstorage"
      useRefreshTokens
      onRedirectCallback={onRedirectCallback}
      authorizationParams={{
        redirect_uri: window.location.origin,
        audience,
        scope: "openid profile email",
      }}
    >
      <AuthContent>{children}</AuthContent>
    </Auth0Provider>
  );
}
