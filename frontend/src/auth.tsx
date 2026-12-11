import { useCallback, type ReactNode } from "react";
import { Auth0Provider, useAuth0 } from "@auth0/auth0-react";

import { AuthContext, localAuthSession } from "./authContext";
import { getRuntimeConfig } from "./runtimeConfig";

const runtimeConfig = getRuntimeConfig();
const domain = runtimeConfig.auth0Domain ?? import.meta.env.VITE_AUTH0_DOMAIN;
const clientId = runtimeConfig.auth0ClientId ?? import.meta.env.VITE_AUTH0_CLIENT_ID;
const audience = runtimeConfig.auth0Audience ?? import.meta.env.VITE_AUTH0_AUDIENCE;
const auth0Configured = Boolean(domain && clientId && audience);

function Auth0SessionBridge({ children }: { children: ReactNode }) {
  const {
    isLoading,
    isAuthenticated,
    user,
    getAccessTokenSilently,
    loginWithRedirect,
    logout: auth0Logout,
  } = useAuth0();
  const getAccessToken = useCallback(async () => {
    if (!isAuthenticated || !audience) {
      return null;
    }
    return (await getAccessTokenSilently({ authorizationParams: { audience } })) ?? null;
  }, [getAccessTokenSilently, isAuthenticated]);
  const login = useCallback(() => {
    void loginWithRedirect();
  }, [loginWithRedirect]);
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
      <AuthContext.Provider
        value={{
          configured: false,
          loading: false,
          authenticated: import.meta.env.DEV,
          userName: import.meta.env.DEV ? "Local development" : null,
          getAccessToken: localAuthSession.getAccessToken,
          login: localAuthSession.login,
          logout: localAuthSession.logout,
        }}
      >
        {children}
      </AuthContext.Provider>
    );
  }

  return (
    <Auth0Provider
      domain={domain!}
      clientId={clientId!}
      authorizationParams={{
        redirect_uri: window.location.origin,
        audience,
        scope: "openid profile email",
      }}
    >
      <Auth0SessionBridge>{children}</Auth0SessionBridge>
    </Auth0Provider>
  );
}
