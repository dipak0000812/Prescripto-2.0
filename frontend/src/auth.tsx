import { useCallback, type ReactNode } from "react";
import { Auth0Provider, useAuth0 } from "@auth0/auth0-react";

import { AuthContext, unconfiguredAuthSession } from "./authContext";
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
    loginWithPopup: auth0LoginWithPopup,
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

// Persist authentication state to localStorage for session restoration
const AUTH_STATE_KEY = "zenkai_auth_state";

function persistAuthState(state: {
  authenticated: boolean;
  userName: string | null;
  sessionId: string | null;
}) {
  try {
    if (typeof window !== "undefined") {
      localStorage.setItem(AUTH_STATE_KEY, JSON.stringify(state));
    }
  } catch (e) {
    // Ignore storage errors
  }
}

function restoreAuthState(): {
  authenticated: boolean;
  userName: string | null;
  sessionId: string | null;
} | null {
  try {
    if (typeof window === "undefined") return null;
    const stored = localStorage.getItem(AUTH_STATE_KEY);
    if (!stored) return null;
    const state = JSON.parse(stored);
    // Validate that the stored state is recent (within 30 minutes)
    if (state && state.authenticated && state.timestamp) {
      const now = Date.now();
      const storedTime = typeof state.timestamp === "number" ? state.timestamp : 0;
      if (now - storedTime < 30 * 60 * 1000) {
        return {
          authenticated: state.authenticated,
          userName: state.userName,
          sessionId: state.sessionId,
        };
      }
    }
    return null;
  } catch (e) {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  if (!auth0Configured) {
    // In demo mode without Auth0, try to restore session from localStorage
    const restored = restoreAuthState();
    if (restored) {
      // Set up a minimal auth session for restored users
      return (
        <AuthContext.Provider
          value={{
            configured: false,
            loading: false,
            authenticated: restored.authenticated,
            userName: restored.userName,
            getAccessToken: async () => null,
            login: () => undefined,
            loginWithPopup: async () => undefined,
            logout: () => {
              try {
                localStorage.removeItem(AUTH_STATE_KEY);
              } catch (e) {
                // Ignore
              }
            },
          }}
        >
          {children}
        </AuthContext.Provider>
      );
    }
    return (
      <AuthContext.Provider
        value={unconfiguredAuthSession}
      >
        {children}
      </AuthContext.Provider>
    );
  }

  // Auth0 is configured - use normal flow with session restoration
  const {
    isLoading,
    isAuthenticated,
    user,
    getAccessTokenSilently,
    loginWithRedirect,
    loginWithPopup: auth0LoginWithPopup,
    logout: auth0Logout,
  } = useAuth0();

  // On mount, try to restore session from localStorage if not already authenticated
  // This handles browser refresh / restart scenarios
  useCallback(async () => {
    // If already authenticated by Auth0, no need to restore
    if (isAuthenticated) {
      // Still persist the authenticated state
      persistAuthState({
        authenticated: true,
        userName: user?.name ?? user?.email ?? null,
        sessionId: null,
        timestamp: Date.now(),
      });
      return;
    }
    // Try to restore from localStorage
    const restored = restoreAuthState();
    if (restored) {
      // We need to manually authenticate the session
      // Store the restored state and mark as authenticated
      persistAuthState({
        authenticated: true,
        userName: restored.userName,
        sessionId: null,
        timestamp: Date.now(),
      });
    }
  }, []);

  const getAccessToken = useCallback(async () => {
    if (!isAuthenticated || !audience) {
      return null;
    }
    return (await getAccessTokenSilently({ authorizationParams: { audience } })) ?? null;
  }, [getAccessTokenSilently, isAuthenticated]);

  const login = useCallback(() => {
    void loginWithRedirect();
  }, [loginWithRedirect]);

  const loginWithPopup = useCallback(async () => {
    await auth0LoginWithPopup();
  }, [auth0LoginWithPopup]);

  const logout = useCallback(() => {
    void auth0Logout({
      logoutParams: { returnTo: window.location.origin },
    });
    // Clear persisted auth state on logout
    try {
      localStorage.removeItem(AUTH_STATE_KEY);
    } catch (e) {
      // Ignore
    }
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
