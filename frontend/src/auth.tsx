import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";

import {
  COOKIE_AUTH_TOKEN,
  authLogin,
  authLogout,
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
type SignupRole = "patient" | "provider_applicant";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Unable to authenticate";
}

function AuthModal({
  open,
  mode,
  role,
  onModeChange,
  onRoleChange,
  onClose,
  onSubmitLogin,
  onSubmitSignup,
}: {
  open: boolean;
  mode: AuthMode;
  role: SignupRole;
  onModeChange: (mode: AuthMode) => void;
  onRoleChange: (role: SignupRole) => void;
  onClose: () => void;
  onSubmitLogin: (email: string, password: string) => Promise<void>;
  onSubmitSignup: (
    email: string,
    password: string,
    fullName: string,
    role: SignupRole,
  ) => Promise<void>;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      setPassword("");
      setError(null);
      setSubmitting(false);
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
        await onSubmitSignup(email, password, fullName, role);
      } else {
        await onSubmitLogin(email, password);
      }
      setPassword("");
    } catch (cause) {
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
            <p className="auth-modal-kicker">ZENKAI ACCOUNT</p>
            <h2 id="zenkai-auth-title">
              {mode === "signup" ? "Create your account" : "Sign in to Zenkai"}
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
              setError(null);
              onModeChange("signup");
            }}
          >
            Create account
          </button>
        </div>

        <form className="auth-modal-form" onSubmit={(event) => void handleSubmit(event)}>
          {mode === "signup" ? (
            <>
              <label>
                Full name
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={255}
                  placeholder="Asha Patil"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                />
              </label>
              <div className="auth-role-picker">
                <span>I am signing up as</span>
                <div className="auth-role-options" role="radiogroup" aria-label="Account type">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={role === "patient"}
                    className={`auth-role-option${role === "patient" ? " active" : ""}`}
                    onClick={() => onRoleChange("patient")}
                  >
                    <strong>Patient / Family</strong>
                    <span>Looking for elder care</span>
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={role === "provider_applicant"}
                    className={`auth-role-option${role === "provider_applicant" ? " active" : ""}`}
                    onClick={() => onRoleChange("provider_applicant")}
                  >
                    <strong>Care Provider</strong>
                    <span>Register care organization</span>
                  </button>
                </div>
              </div>
            </>
          ) : null}

          <label>
            Email address
            <input
              type="email"
              required
              autoComplete="email"
              placeholder="name@example.in"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>

          <label>
            Password
            <input
              type="password"
              required
              minLength={mode === "signup" ? 8 : 1}
              autoComplete={mode === "signup" ? "new-password" : "current-password"}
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
                ? "Create account"
                : "Log in"}
          </button>
        </form>

        <p className="auth-modal-note">
          Sessions use HTTP-only cookies. Staff and admin accounts must be provisioned by an
          administrator.
        </p>
      </div>
    </div>
  );
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const tokenRef = useRef<string | null>(null);
  const pendingAuthResolveRef = useRef<(() => void) | null>(null);
  const [account, setAccount] = useState<AccountSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [accountError, setAccountError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<AuthMode>("login");
  const [modalRole, setModalRole] = useState<SignupRole>("patient");

  const resolvePendingAuth = useCallback(() => {
    const resolver = pendingAuthResolveRef.current;
    pendingAuthResolveRef.current = null;
    resolver?.();
  }, []);

  const restoreSession = useCallback(async () => {
    setLoading(true);
    setAccountError(null);
    try {
      const restored = await fetchAuthMe();
      if (restored) {
        tokenRef.current = tokenRef.current ?? COOKIE_AUTH_TOKEN;
        setAccount(restored);
      } else {
        tokenRef.current = null;
        setAccount(null);
      }
    } catch (error) {
      tokenRef.current = null;
      setAccount(null);
      setAccountError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void restoreSession();
  }, [restoreSession]);

  useEffect(() => {
    const handleExpiredSession = () => {
      tokenRef.current = null;
      setAccount(null);
      setModalMode("login");
      setModalOpen(true);
    };
    window.addEventListener("zenkai:auth-expired", handleExpiredSession);
    return () => window.removeEventListener("zenkai:auth-expired", handleExpiredSession);
  }, []);

  const getAccessToken = useCallback(async (): Promise<string | null> => {
    if (tokenRef.current) {
      return tokenRef.current;
    }
    const restored = await fetchAuthMe();
    if (!restored) {
      setAccount(null);
      return null;
    }
    setAccount(restored);
    tokenRef.current = COOKIE_AUTH_TOKEN;
    return COOKIE_AUTH_TOKEN;
  }, []);

  const performLogin = useCallback(
    async (email: string, password: string) => {
      const result = await authLogin({ email, password });
      tokenRef.current = result.access_token;
      setAccount(result.user);
      setAccountError(null);
      setModalOpen(false);
      resolvePendingAuth();
    },
    [resolvePendingAuth],
  );

  const performSignup = useCallback(
    async (email: string, password: string, fullName: string, role: SignupRole) => {
      const result = await authSignup({
        email,
        password,
        full_name: fullName,
        role,
      });
      tokenRef.current = result.access_token;
      setAccount(result.user);
      setAccountError(null);
      setModalOpen(false);
      resolvePendingAuth();
    },
    [resolvePendingAuth],
  );

  const login = useCallback(
    async (options: AuthLoginOptions = {}) => {
      if (options.email && options.password) {
        await performLogin(options.email, options.password);
        return;
      }
      setModalMode(options.screenHint === "signup" ? "signup" : "login");
      setModalRole(options.role ?? "patient");
      setModalOpen(true);
      await new Promise<void>((resolve) => {
        pendingAuthResolveRef.current = resolve;
      });
    },
    [performLogin],
  );

  const signup = useCallback(
    async (options?: AuthSignupOptions) => {
      if (options) {
        await performSignup(
          options.email,
          options.password,
          options.full_name,
          options.role,
        );
        return;
      }
      setModalMode("signup");
      setModalRole("patient");
      setModalOpen(true);
      await new Promise<void>((resolve) => {
        pendingAuthResolveRef.current = resolve;
      });
    },
    [performSignup],
  );

  const logout = useCallback(() => {
    void authLogout().finally(() => {
      tokenRef.current = null;
      setAccount(null);
      setAccountError(null);
    });
  }, []);

  const closeModal = useCallback(() => {
    setModalOpen(false);
    resolvePendingAuth();
  }, [resolvePendingAuth]);

  const authenticated = account !== null;

  return (
    <AuthContext.Provider
      value={{
        configured: true,
        loading,
        authenticated,
        userName: account?.name ?? account?.email ?? null,
        roles: account?.roles ?? [],
        permissions: account?.permissions ?? [],
        accountLoading: loading,
        accountError,
        getAccessToken,
        login,
        signup,
        logout,
      }}
    >
      {children}
      <AuthModal
        open={modalOpen}
        mode={modalMode}
        role={modalRole}
        onModeChange={setModalMode}
        onRoleChange={setModalRole}
        onClose={closeModal}
        onSubmitLogin={performLogin}
        onSubmitSignup={performSignup}
      />
    </AuthContext.Provider>
  );
}
