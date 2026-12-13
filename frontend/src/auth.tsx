import { useCallback, type ReactNode } from "react";
import { Auth0Provider, useAuth0 } from "@auth0/auth0-react";

import { AuthContext, unconfiguredAuthSession } from "./authContext";
import { getRuntimeConfig } from "./runtimeConfig";

const runtimeConfig = getRuntimeConfig();
const domain = runtimeConfig.auth0Domain ?? import.meta.env.VITE_AUTH0_DOMAIN;
const clientId = runtimeConfig.auth0ClientId ?? import.meta.env.VITE_AUTH0_CLIENT_ID;
const audience = runtimeConfig.auth0Audience ?? import.meta.env.VITE_AUTH0_AUDIENCE;
const auth0Configured = Boolean(domain && clientId && audience);

function AuthContent({ children }: { children: ReactNode }) {
  const {
    isLoading,
    isAuthenticated,
    user,
    getAccessTokenSilently,
    loginWithRedirect,
    loginWithPopup: auth0LoginWithPopup,
    logout: auth0Logout,
  } = useAuth0();

  const getAccessToken = useCallback(async () => {
    if (!isAuthenticated) {
      throw new Error("Sign in is required to request an access token");
    }
    if (!audience) {
      throw new Error("Auth0 API audience is not configured");
    }
    const token = await getAccessTokenSilently({ authorizationParams: { audience } });
    if (!token) {
      throw new Error("Auth0 did not return an access token");
    }
    return token;
  }, [getAccessTokenSilently, isAuthenticated]);

  const login = useCallback(() => {
    void loginWithRedirect({
      appState: {
        returnTo: `${window.location.pathname}${window.location.search}${window.location.hash}`,
      },
    });
  }, [loginWithRedirect]);

  const loginWithPopup = useCallback(async () => {
    await auth0LoginWithPopup();
  }, [auth0LoginWithPopup]);

  const logout = useCallback(() => {
    void auth0Logout({
      logoutParams: { returnTo: window.location.origin },
    });
  }, [auth0Logout]);

  return (
    <AuthContext.Provider
      value={{
        configured: auth0Configured,
        loading: isLoading,
        authenticated: isAuthenticated,
        userName: user?.name ?? user?.email ?? null,
        getAccessToken,
        login,
        loginWithPopup,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function AuthProvider({ children }: { children: ReactNode }) {
  if (!auth0Configured) {
    // Keep public browsing available without inventing an authenticated identity.
    return (
      <AuthContext.Provider
        value={unconfiguredAuthSession}
      >
        {children}
      </AuthContext.Provider>
    );
  }

  // Auth0 is configured - use normal flow with Auth0 SDK session management
  return (
    <Auth0Provider
      domain={domain!}
      clientId={clientId!}
      cacheLocation="memory"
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