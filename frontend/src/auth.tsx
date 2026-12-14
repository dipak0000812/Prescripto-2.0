import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";

import {
  COOKIE_AUTH_TOKEN,
  authLogin,
  authLogout,
  authPatientSignup,
  authSignup,
  fetchAuthMe,
  type AccountSummary,
} from "./api";
import {
  AuthContext,
  type AuthLoginOptions,
  type AuthSignupOptions,
} from "./authContext";
import "./AuthModal.css";

type AuthMode = "login" | "signup";
type SignupRole = "provider_applicant";
export type AuthRegistrationRole = "patient" | SignupRole;

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Unable to authenticate";
}

export function AuthModal({
  open,
  mode,
  defaultSignupRole = "provider_applicant",
  onModeChange,
  onClose,
  onSubmitLogin,
  onSubmitSignup,
}: {
  open: boolean;
  mode: AuthMode;
  defaultSignupRole?: AuthRegistrationRole;
  onModeChange: (mode: AuthMode) => void;
  onClose: () => void;
  onSubmitLogin: (email: string, password: string) => Promise<void>;
  onSubmitSignup: (
    email: string,
    password: string,
    fullName: string,
    role: AuthRegistrationRole,
  ) => Promise<void>;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [signupRole, setSignupRole] = useState<AuthRegistrationRole>(defaultSignupRole);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      if (mode === "signup") {
        await onSubmitSignup(email, password, fullName, signupRole);
      } else {
        await onSubmitLogin(email, password);
      }
      setEmail("");
      setFullName("");
      setPassword("");
    } catch (cause) {
      setPassword("");
      setError(errorMessage(cause));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="auth-modal-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="auth-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="zenkai-auth-title"
      >
        <div className="auth-modal-header">
          <div>
            <p className="auth-modal-kicker">ZENKAI PORTAL ACCESS</p>
            <h2 id="zenkai-auth-title">
              {mode === "signup"
                ? signupRole === "patient"
                  ? "Register as a patient"
                  : "Create provider account"
                : "Sign in to Zenkai"}
            </h2>
          </div>
          <button
            type="button"
            className="auth-modal-close"
            aria-label="Close sign in dialog"
            onClick={onClose}
          >
            ×
          </button>
        </div>

        <div className="auth-modal-tabs" role="tablist" aria-label="Account action">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            className={mode === "login" ? "active" : ""}
            onClick={() => {
              setEmail("");
              setFullName("");
              setPassword("");
              setError(null);
              onModeChange("login");
            }}
          >
            Log in
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "signup"}
            className={mode === "signup" ? "active" : ""}
            onClick={() => {
              setEmail("");
              setFullName("");
              setPassword("");
              setError(null);
              onModeChange("signup");
            }}
          >
            {signupRole === "patient" ? "Register as patient" : "Create provider account"}
          </button>
        </div>

        <form
          className="auth-modal-form"
          autoComplete="off"
          onSubmit={(event) => void handleSubmit(event)}
        >
          {mode === "signup" ? (
            <>
              <div className="auth-modal-tabs" role="group" aria-label="Account role">
                <button
                  type="button"
                  className={signupRole === "patient" ? "active" : ""}
                  onClick={() => {
                    setEmail("");
                    setFullName("");
                    setPassword("");
                    setError(null);
                    setSignupRole("patient");
                  }}
                >
                  Care Seeker (Patient)
                </button>
                <button
                  type="button"
                  className={signupRole === "provider_applicant" ? "active" : ""}
                  onClick={() => {
                    setEmail("");
                    setFullName("");
                    setPassword("");
                    setError(null);
                    setSignupRole("provider_applicant");
                  }}
                >
                  Care Provider Org
                </button>
              </div>
              <p className="auth-modal-subtitle">
                {signupRole === "patient"
                  ? "Register as a patient or family caregiver to book verified providers, track ZK requests, and raise escalations."
                  : "Public provider registration is for care-provider organizations joining the Zenkai network."}
              </p>
              <label>
                {signupRole === "patient"
                  ? "Full name"
                  : "Contact / organization representative name"}
                <input
                  type="text"
                  name="zenkai_full_name"
                  required
                  minLength={2}
                  maxLength={255}
                  autoComplete="off"
                  placeholder="Full name"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                />
              </label>
            </>
          ) : null}

          <label>
            Email address
            <input
              type="email"
              name="zenkai_login_email"
              required
              autoComplete="off"
              placeholder="name@example.org"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>

          <label>
            Password
            <input
              type="password"
              name="zenkai_login_password"
              required
              minLength={mode === "signup" ? 8 : 1}
              autoComplete="new-password"
              placeholder={mode === "signup" ? "Minimum 8 characters" : "Enter your password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>

          {error ? (
            <p className="auth-modal-error" role="alert">
              {error}
            </p>
          ) : null}

          <button type="submit" className="auth-modal-submit" disabled={submitting}>
            {submitting
              ? mode === "signup"
                ? "Creating account…"
                : "Signing in…"
              : mode === "signup"
                ? signupRole === "patient"
                  ? "Register as patient"
                  : "Create provider account"
                : "Log in"}
          </button>
        </form>
      </div>
    </div>
  );
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const tokenRef = useRef<string | null>(null);
  const authEpochRef = useRef(0);
  const logoutPromiseRef = useRef<Promise<void> | null>(null);
  const pendingAuthResolveRef = useRef<((authenticated: boolean) => void) | null>(null);
  const [account, setAccount] = useState<AccountSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [accountError, setAccountError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<AuthMode>("login");
  const [modalSignupRole, setModalSignupRole] = useState<AuthRegistrationRole>("provider_applicant");
  const [modalSessionKey, setModalSessionKey] = useState(0);

  const resolvePendingAuth = useCallback((authenticated = false) => {
    const resolver = pendingAuthResolveRef.current;
    pendingAuthResolveRef.current = null;
    resolver?.(authenticated);
  }, []);

  const restoreSession = useCallback(async () => {
    const startEpoch = authEpochRef.current;
    setLoading(true);
    setAccountError(null);
    try {
      const restored = await fetchAuthMe();
      if (authEpochRef.current !== startEpoch) {
        return;
      }
      if (restored) {
        tokenRef.current = tokenRef.current ?? COOKIE_AUTH_TOKEN;
        setAccount(restored);
      } else {
        tokenRef.current = null;
        setAccount(null);
      }
    } catch (error) {
      if (authEpochRef.current !== startEpoch) {
        return;
      }
      tokenRef.current = null;
      setAccount(null);
      setAccountError(errorMessage(error));
    } finally {
      if (authEpochRef.current === startEpoch) {
        setLoading(false);
      }
    }
  }, []);

  const refreshSession = useCallback(async () => {
    const startEpoch = authEpochRef.current;
    try {
      const restored = await fetchAuthMe(tokenRef.current);
      if (authEpochRef.current !== startEpoch) {
        return;
      }
      if (restored) {
        tokenRef.current = tokenRef.current ?? COOKIE_AUTH_TOKEN;
        setAccount(restored);
      }
    } catch {
      // Preserve active UI session until explicit 401 expiry.
    }
  }, []);

  useEffect(() => {
    void restoreSession();
  }, [restoreSession]);

  useEffect(() => {
    const handleExpiredSession = () => {
      if (tokenRef.current === null) {
        return;
      }
      const expiredEpoch = authEpochRef.current;
      void fetchAuthMe(tokenRef.current)
        .then((restored) => {
          if (authEpochRef.current !== expiredEpoch || restored !== null) {
            return;
          }
          tokenRef.current = null;
          setAccount(null);
          setModalMode("login");
          setModalSessionKey((value) => value + 1);
          setModalOpen(true);
        })
        .catch(() => {
          // Ignore network probe failures during offline/reconnect transitions.
        });
    };
    window.addEventListener("zenkai:auth-expired", handleExpiredSession);
    return () => window.removeEventListener("zenkai:auth-expired", handleExpiredSession);
  }, []);

  const getAccessToken = useCallback(async (): Promise<string | null> => {
    if (tokenRef.current) {
      return tokenRef.current;
    }
    const startEpoch = authEpochRef.current;
    const restored = await fetchAuthMe();
    if (authEpochRef.current !== startEpoch || !restored) {
      if (authEpochRef.current === startEpoch) {
        setAccount(null);
      }
      return null;
    }
    setAccount(restored);
    tokenRef.current = COOKIE_AUTH_TOKEN;
    return COOKIE_AUTH_TOKEN;
  }, []);

  const performLogin = useCallback(
    async (email: string, password: string) => {
      if (logoutPromiseRef.current) {
        await logoutPromiseRef.current;
      }
      authEpochRef.current += 1;
      const result = await authLogin({ email, password });
      tokenRef.current = result.access_token;
      setAccount(result.user);
      setAccountError(null);
      setLoading(false);
      setModalOpen(false);
      setModalSessionKey((value) => value + 1);
      resolvePendingAuth(true);
    },
    [resolvePendingAuth],
  );

  const performSignup = useCallback(
    async (
      email: string,
      password: string,
      fullName: string,
      role: AuthRegistrationRole,
    ) => {
      if (logoutPromiseRef.current) {
        await logoutPromiseRef.current;
      }
      authEpochRef.current += 1;
      const result =
        role === "patient"
          ? await authPatientSignup({
              email,
              password,
              full_name: fullName,
            })
          : await authSignup({
              email,
              password,
              full_name: fullName,
              role,
            });
      tokenRef.current = result.access_token;
      setAccount(result.user);
      setAccountError(null);
      setLoading(false);
      setModalOpen(false);
      setModalSessionKey((value) => value + 1);
      resolvePendingAuth(true);
    },
    [resolvePendingAuth],
  );

  const login = useCallback(
    async (options: AuthLoginOptions = {}): Promise<boolean> => {
      if (options.email && options.password) {
        await performLogin(options.email, options.password);
        return true;
      }
      setModalSignupRole(options.role ?? "provider_applicant");
      setModalMode(options.screenHint === "signup" ? "signup" : "login");
      setModalSessionKey((value) => value + 1);
      setModalOpen(true);
      return new Promise<boolean>((resolve) => {
        pendingAuthResolveRef.current = resolve;
      });
    },
    [performLogin],
  );

  const signup = useCallback(
    async (options?: AuthSignupOptions): Promise<boolean> => {
      if (options) {
        await performSignup(
          options.email,
          options.password,
          options.full_name,
          options.role,
        );
        return true;
      }
      setModalSignupRole("provider_applicant");
      setModalMode("signup");
      setModalSessionKey((value) => value + 1);
      setModalOpen(true);
      return new Promise<boolean>((resolve) => {
        pendingAuthResolveRef.current = resolve;
      });
    },
    [performSignup],
  );

  const logout = useCallback(() => {
    authEpochRef.current += 1;
    tokenRef.current = null;
    setAccount(null);
    setAccountError(null);
    setLoading(false);
    setModalOpen(false);
    setModalSessionKey((value) => value + 1);
    resolvePendingAuth(false);
    const request = authLogout().catch(() => {
      // Clear client session state even if network logout fails.
    });
    logoutPromiseRef.current = request;
    void request.finally(() => {
      if (logoutPromiseRef.current === request) {
        logoutPromiseRef.current = null;
      }
    });
  }, [resolvePendingAuth]);

  const closeModal = useCallback(() => {
    setModalOpen(false);
    setModalSessionKey((value) => value + 1);
    resolvePendingAuth(false);
  }, [resolvePendingAuth]);

  const authenticated = account !== null;
  const subject = account?.subject ?? null;
  const userName = account?.name ?? account?.email ?? null;
  const roles = useMemo(() => account?.roles ?? [], [account]);
  const permissions = useMemo(() => account?.permissions ?? [], [account]);

  const contextValue = useMemo(
    () => ({
      configured: true,
      loading,
      authenticated,
      subject,
      userName,
      roles,
      permissions,
      accountLoading: loading,
      accountError,
      getAccessToken,
      refreshSession,
      login,
      signup,
      logout,
    }),
    [
      loading,
      authenticated,
      subject,
      userName,
      roles,
      permissions,
      accountError,
      getAccessToken,
      refreshSession,
      login,
      signup,
      logout,
    ],
  );

  return (
    <AuthContext.Provider value={contextValue}>
      {children}
      {modalOpen ? (
        <AuthModal
          key={`${modalSessionKey}-${modalMode}`}
          open={modalOpen}
          mode={modalMode}
          defaultSignupRole={modalSignupRole}
          onModeChange={setModalMode}
          onClose={closeModal}
          onSubmitLogin={performLogin}
          onSubmitSignup={performSignup}
        />
      ) : null}
    </AuthContext.Provider>
  );
}
