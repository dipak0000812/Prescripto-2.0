import { useCallback, useEffect, useState, type ReactNode } from "react";

import {
  assignAdminReferral,
  deactivateProvider,
  getAdminProviderApplications,
  getAdminProviders,
  getAdminReferrals,
  getAssignableReferralProviders,
  getStaffAccess,
  reviewProviderApplication,
  sendAdminReferral,
  updateAdminReferral,
} from "./api";
import type {
  ProviderApplication,
  ProviderListing,
  ReferralProviderOption,
  ReferralQueueItem,
} from "./api";
import { useAuthSession } from "./authContext";
import { isPublicDemoMode } from "./demoMode";
import NotificationBell from "./NotificationBell";
import type { LiveConnectionState } from "./useLiveEvents";
import "./PortalPages.css";

type PortalPageProps = { onBack: () => void };

const referralStatuses = [
  "pending_operator_review",
  "contacted_provider",
  "provider_assigned",
  "submitted_to_provider",
  "pending_provider_response",
  "provider_accepted",
  "provider_declined",
  "completed",
  "cancelled",
];

const nextReferralStatuses: Record<string, string[]> = {
  pending_operator_review: ["contacted_provider", "cancelled"],
  contacted_provider: ["cancelled"],
  provider_assigned: ["cancelled"],
  submitted_to_provider: ["cancelled"],
  pending_provider_response: ["cancelled"],
  provider_accepted: ["completed", "cancelled"],
  provider_declined: ["cancelled"],
};

export function LiveStatusBadge({
  status,
  lastUpdated,
}: {
  status: LiveConnectionState;
  lastUpdated: string | null;
}) {
  const label =
    status === "live"
      ? "Live"
      : status === "reconnecting"
        ? "Live (reconnecting)"
        : status === "connecting"
          ? "Connecting…"
          : "Polling";
  const formattedTime = lastUpdated
    ? new Date(lastUpdated).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    : null;

  return (
    <span className={`portal-live-pill portal-live-${status}`} role="status">
      <span className="portal-live-dot" aria-hidden="true" />
      <span>{label}</span>
      {formattedTime ? <small>Updated {formattedTime}</small> : null}
    </span>
  );
}

export function PortalHeader({
  title,
  description,
  onBack,
  userName,
  onLogout,
  actions,
}: {
  title: string;
  description: string;
  onBack: () => void;
  userName?: string | null;
  onLogout?: () => void;
  actions?: ReactNode;
}) {
  return (
    <header className="portal-header">
      <button type="button" className="portal-back" onClick={onBack}>
        ← Back to Home
      </button>
      <div>
        <p className="portal-kicker">ZENKAI · CARE NETWORK</p>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {actions ? (
        actions
      ) : userName && onLogout ? (
        <div className="portal-account">
          <NotificationBell />
          <span>{userName}</span>
          <button type="button" onClick={onLogout}>
            Sign out
          </button>
        </div>
      ) : null}
    </header>
  );
}

export function SignInPrompt({
  title,
  body,
  onLogin,
  onSignUp,
  configured,
  loading,
}: {
  title: string;
  body?: string;
  onLogin?: () => void;
  onSignUp?: () => void;
  configured?: boolean;
  loading?: boolean;
}) {
  const auth = useAuthSession();
  const effectiveConfigured = configured ?? auth.configured;
  const effectiveLoading = loading ?? auth.loading;
  const handleLogin = onLogin ?? (() => void auth.login());
  const handleSignUp =
    onSignUp ??
    (() => void auth.login({ role: "provider_applicant", screenHint: "signup" }));

  return (
    <section className="portal-card portal-signin">
      <h2>{title}</h2>
      <p>
        {effectiveConfigured
          ? body ?? "Sign in with your Zenkai account to continue."
          : "Authentication is not configured for this deployment."}
      </p>
      {effectiveLoading ? <p role="status">Checking your secure sign-in session…</p> : null}
      {!effectiveLoading && effectiveConfigured ? (
        <div className="portal-actions">
          <button type="button" className="portal-primary" onClick={handleLogin}>
            Log in
          </button>
          <button type="button" className="portal-secondary" onClick={handleSignUp}>
            Create provider account
          </button>
        </div>
      ) : null}
    </section>
  );
}

export function NoAccessPrompt({
  title,
  role,
  message,
  onBack,
  onLogin,
  onSignUp,
  signUpLabel,
}: {
  title: string;
  role?: "admin" | "provider" | "staff" | "patient";
  message?: string;
  onBack?: () => void;
  onLogin?: () => void;
  onSignUp?: () => void;
  signUpLabel?: string;
}) {
  const auth = useAuthSession();
  const handleLogin = onLogin ?? (() => void auth.login());
  const defaultMessage =
    role === "admin"
      ? "Your current account does not have administrator permissions for the Admin Console."
      : role === "provider"
        ? "Your current account does not have a provider role. Sign in with a provider account or create one below."
        : role === "patient"
          ? "Your current account does not have patient access for the personal care dashboard."
          : "Your current account does not have staff permissions for this workspace.";

  return (
    <section className="portal-card portal-signin">
      <h2>{title}</h2>
      <p>{message ?? defaultMessage}</p>
      <div className="portal-actions">
        <button type="button" className="portal-primary" onClick={handleLogin}>
          Sign in with an authorized account
        </button>
        {onSignUp ? (
          <button type="button" className="portal-secondary" onClick={onSignUp}>
            {signUpLabel ?? "Create provider account"}
          </button>
        ) : role === "provider" ? (
          <button
            type="button"
            className="portal-secondary"
            onClick={() =>
              void auth.login({ role: "provider_applicant", screenHint: "signup" })
            }
          >
            Create provider account
          </button>
        ) : role === "patient" ? (
          <button
            type="button"
            className="portal-secondary"
            onClick={() => void auth.login({ role: "patient", screenHint: "signup" })}
          >
            Register as patient
          </button>
        ) : null}
        {onBack ? (
          <button type="button" className="portal-secondary-button" onClick={onBack}>
            Back to Home
          </button>
        ) : null}
      </div>
    </section>
  );
}

export function StaffPortalPage({ onBack }: PortalPageProps) {
  const auth = useAuthSession();
  const demoMode = isPublicDemoMode();
  const [applications, setApplications] = useState<ProviderApplication[]>([]);
  const [providers, setProviders] = useState<ProviderListing[]>([]);
  const [referrals, setReferrals] = useState<ReferralQueueItem[]>([]);
  const [referralProviders, setReferralProviders] = useState<ReferralProviderOption[]>([]);
  const [permissions, setPermissions] = useState<string[]>([]);
  const [applicationNotes, setApplicationNotes] = useState<Record<string, string>>({});
  const [providerNotes, setProviderNotes] = useState<Record<string, string>>({});
  const [referralNotes, setReferralNotes] = useState<Record<string, string>>({});
  const [assignmentProviderIds, setAssignmentProviderIds] = useState<Record<string, string>>({});
  const [referralFilter, setReferralFilter] = useState("pending_operator_review");
  const [nextStatuses, setNextStatuses] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(
    async (status = referralFilter) => {
      setLoading(true);
      setError(null);
      try {
        const access = await getStaffAccess(auth.getAccessToken);
        setPermissions(access.permissions);
        const canManageProviders = access.permissions.includes("manage:providers");
        const canManageReferrals = access.permissions.includes("manage:referrals");
        const [applicationRows, providerRows, referralRows, referralProviderRows] = await Promise.all(
          [
            canManageProviders
              ? getAdminProviderApplications(auth.getAccessToken)
              : Promise.resolve([]),
            canManageProviders ? getAdminProviders(auth.getAccessToken) : Promise.resolve([]),
            canManageReferrals
              ? getAdminReferrals(status, auth.getAccessToken)
              : Promise.resolve([]),
            canManageReferrals
              ? getAssignableReferralProviders(auth.getAccessToken)
              : Promise.resolve([]),
          ],
        );
        setApplications(applicationRows);
        setProviders(providerRows);
        setReferrals(referralRows);
        setReferralProviders(referralProviderRows);
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Unable to load staff dashboard");
      } finally {
        setLoading(false);
      }
    },
    [auth.getAccessToken, referralFilter],
  );

  const canManageProviders = permissions.includes("manage:providers");
  const canManageReferrals = permissions.includes("manage:referrals");

  useEffect(() => {
    if (auth.authenticated) {
      void loadDashboard();
    }
  }, [auth.authenticated, loadDashboard]);

  async function review(application: ProviderApplication, action: "approve" | "reject") {
    const notes = applicationNotes[application.id]?.trim() ?? "";
    if (action === "reject" && notes.length < 3) {
      setError("Enter a rejection reason before rejecting this application.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await reviewProviderApplication(application.id, action, notes, auth.getAccessToken);
      await loadDashboard();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to review application");
    } finally {
      setLoading(false);
    }
  }

  async function updateReferral(referral: ReferralQueueItem) {
    const status = nextStatuses[referral.referral_id];
    const notes = referralNotes[referral.referral_id]?.trim() ?? "";
    if (!status || notes.length < 10) {
      setError("Choose a next status and enter an operational note of at least 10 characters.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await updateAdminReferral(referral.referral_id, status, notes, auth.getAccessToken);
      setReferralFilter(status);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update referral");
    } finally {
      setLoading(false);
    }
  }

  async function assignReferral(referral: ReferralQueueItem) {
    const providerId = assignmentProviderIds[referral.referral_id];
    const notes = referralNotes[referral.referral_id]?.trim() ?? "";
    if (!providerId || notes.length < 10) {
      setError("Choose an approved provider and enter an assignment reason of at least 10 characters.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await assignAdminReferral(referral.referral_id, providerId, notes, auth.getAccessToken);
      setReferralFilter("provider_assigned");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to assign provider");
    } finally {
      setLoading(false);
    }
  }

  async function sendReferral(referral: ReferralQueueItem) {
    const notes = referralNotes[referral.referral_id]?.trim() ?? "";
    if (notes.length < 10) {
      setError("Enter an operational note of at least 10 characters before sending.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await sendAdminReferral(referral.referral_id, notes, auth.getAccessToken);
      setReferralFilter("submitted_to_provider");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to send referral");
    } finally {
      setLoading(false);
    }
  }

  async function suspendProvider(provider: ProviderListing) {
    const reason = providerNotes[provider.id]?.trim() ?? "";
    if (reason.length < 10) {
      setError("Record a reason of at least 10 characters before suspending a listing.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await deactivateProvider(provider.id, reason, auth.getAccessToken);
      await loadDashboard();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to suspend provider");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="portal-shell">
      <PortalHeader
        title="Staff Operations"
        description="Verify provider applications and coordinate consented care referrals."
        onBack={onBack}
        userName={auth.userName}
        onLogout={() => void auth.logout()}
      />
      <main className="portal-content">
        {demoMode ? (
          <div className="portal-demo-banner" role="status">
            <strong>Simulated data:</strong> Evaluation mode is active. Actions here simulate workflows against demo fixtures.
          </div>
        ) : null}

        {!auth.authenticated ? (
          <SignInPrompt
            title="Staff sign-in required"
            body="Sign in with a staff or administrator account to review care referrals."
            onLogin={() => void auth.login()}
            configured={auth.configured}
            loading={auth.loading}
          />
        ) : !loading && !canManageProviders && !canManageReferrals ? (
          <NoAccessPrompt title="Staff permissions required" role="staff" onBack={onBack} />
        ) : (
          <>
            {error ? (
              <div className="portal-error-banner" role="alert">
                <span>{error}</span>
                <button
                  type="button"
                  className="portal-secondary-button"
                  onClick={() => void loadDashboard()}
                >
                  Retry
                </button>
              </div>
            ) : null}

            {canManageProviders ? (
              <>
                <section className="portal-card">
                  <div className="portal-card-heading">
                    <div>
                      <p className="portal-kicker">PROVIDER DIRECTORY</p>
                      <h2>Applications awaiting review</h2>
                    </div>
                    <button
                      type="button"
                      className="portal-secondary"
                      onClick={() => void loadDashboard()}
                      disabled={loading}
                    >
                      Refresh
                    </button>
                  </div>
                  {applications.length === 0 ? (
                    <p className="portal-empty-state">No applications yet awaiting review.</p>
                  ) : null}
                  <div className="portal-application-list">
                    {applications.map((application) => (
                      <article className="review-card" key={application.id}>
                        <div className="review-card-heading">
                          <div>
                            <h3>{application.organization_name}</h3>
                            <p>
                              {(application.profile?.provider_type ?? "care").replaceAll("_", " ")} ·{" "}
                              {application.profile?.address?.city ?? "—"},{" "}
                              {application.profile?.address?.postal_code ?? "—"}
                            </p>
                          </div>
                          <span className="status-tag status-pending_review">Pending review</span>
                        </div>
                        <dl className="review-details">
                          <div>
                            <dt>Contact</dt>
                            <dd>
                              {application.contact_name} · {application.contact_phone} ·{" "}
                              {application.contact_email}
                            </dd>
                          </div>
                          <div>
                            <dt>Registration</dt>
                            <dd>
                              {application.license_number} · {application.license_authority}
                            </dd>
                          </div>
                          <div>
                            <dt>Pricing / languages</dt>
                            <dd>
                              ₹{(application.profile?.pricing?.monthly_min ?? 0).toLocaleString("en-IN")}–₹
                              {(application.profile?.pricing?.monthly_max ?? 0).toLocaleString("en-IN")} /
                              month · {(application.profile?.languages ?? []).join(", ")}
                            </dd>
                          </div>
                        </dl>
                        <label className="review-note">
                          Review notes / rejection reason
                          <textarea
                            rows={2}
                            value={applicationNotes[application.id] ?? ""}
                            onChange={(event) =>
                              setApplicationNotes((current) => ({
                                ...current,
                                [application.id]: event.target.value,
                              }))
                            }
                          />
                        </label>
                        <div className="review-actions">
                          <button
                            type="button"
                            className="portal-primary"
                            disabled={loading}
                            onClick={() => void review(application, "approve")}
                          >
                            Approve and publish
                          </button>
                          <button
                            type="button"
                            className="portal-danger"
                            disabled={loading}
                            onClick={() => void review(application, "reject")}
                          >
                            Reject
                          </button>
                        </div>
                      </article>
                    ))}
                  </div>
                </section>

                <section className="portal-card">
                  <div className="portal-card-heading">
                    <div>
                      <p className="portal-kicker">PROVIDER DIRECTORY</p>
                      <h2>Listings and verification status</h2>
                    </div>
                  </div>
                  {providers.length === 0 ? (
                    <p className="portal-empty-state">No provider listings yet.</p>
                  ) : null}
                  <div className="portal-application-list">
                    {providers.map((provider) => (
                      <article className="review-card" key={provider.id}>
                        <div className="review-card-heading">
                          <div>
                            <h3>{provider.name}</h3>
                            <p>
                              {provider.provider_type.replaceAll("_", " ")} · {provider.city},{" "}
                              {provider.state} {provider.postal_code}
                            </p>
                          </div>
                          <span
                            className={`status-tag ${provider.verification_status === "verified" ? "status-verified" : "status-pending_review"}`}
                          >
                            {provider.verification_status === "verified"
                              ? "Verified listing"
                              : "Unverified listing"}
                          </span>
                        </div>
                        <p className="portal-helper">
                          {provider.contact_phone} · {provider.contact_email}
                        </p>
                        {provider.is_active ? (
                          <>
                            <label className="review-note">
                              Reason for taking this listing offline
                              <textarea
                                rows={2}
                                value={providerNotes[provider.id] ?? ""}
                                onChange={(event) =>
                                  setProviderNotes((current) => ({
                                    ...current,
                                    [provider.id]: event.target.value,
                                  }))
                                }
                              />
                            </label>
                            <button
                              type="button"
                              className="portal-danger"
                              disabled={loading}
                              onClick={() => void suspendProvider(provider)}
                            >
                              Deactivate listing
                            </button>
                          </>
                        ) : null}
                      </article>
                    ))}
                  </div>
                </section>
              </>
            ) : null}

            {canManageReferrals ? (
              <section className="portal-card">
                <div className="portal-card-heading">
                  <div>
                    <p className="portal-kicker">STAFF-ASSISTED HANDOFF</p>
                    <h2>Referral queue</h2>
                  </div>
                  <select
                    aria-label="Referral status filter"
                    value={referralFilter}
                    onChange={(event) => setReferralFilter(event.target.value)}
                  >
                    {referralStatuses.map((status) => (
                      <option key={status} value={status}>
                        {status.replaceAll("_", " ")}
                      </option>
                    ))}
                  </select>
                </div>
                {referrals.length === 0 ? (
                  <p className="portal-empty-state">No referrals in this status.</p>
                ) : null}
                <div className="portal-referral-list">
                  {referrals.map((referral) => (
                    <article className="review-card referral-review-card" key={referral.referral_id}>
                      <div className="review-card-heading">
                        <div>
                          <h3>
                            {referral.family.name || "Care contact"} → {referral.provider.name}
                          </h3>
                          <p>
                            {referral.status.replaceAll("_", " ")} · PIN{" "}
                            {referral.care_summary.postal_code || "not provided"}
                          </p>
                        </div>
                        <span className="status-tag status-verified">
                          {referral.contact_verified ? "Contact verified" : "Submitted"}
                        </span>
                      </div>
                      <label className="review-note">
                        Operational note
                        <textarea
                          rows={2}
                          value={referralNotes[referral.referral_id] ?? ""}
                          onChange={(event) =>
                            setReferralNotes((current) => ({
                              ...current,
                              [referral.referral_id]: event.target.value,
                            }))
                          }
                        />
                      </label>
                      {["pending_operator_review", "contacted_provider"].includes(
                        referral.status,
                      ) ? (
                        <div className="review-actions">
                          <select
                            aria-label={`Approved provider for ${referral.referral_id}`}
                            value={assignmentProviderIds[referral.referral_id] ?? ""}
                            onChange={(event) =>
                              setAssignmentProviderIds((current) => ({
                                ...current,
                                [referral.referral_id]: event.target.value,
                              }))
                            }
                          >
                            <option value="">Choose approved provider</option>
                            {referralProviders.map((provider) => (
                              <option key={provider.id} value={provider.id}>
                                {provider.name} · {provider.city}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            className="portal-primary"
                            disabled={loading || referralProviders.length === 0}
                            onClick={() => void assignReferral(referral)}
                          >
                            Assign selected provider
                          </button>
                        </div>
                      ) : null}
                      {referral.status === "provider_assigned" ? (
                        <button
                          type="button"
                          className="portal-primary"
                          disabled={loading}
                          onClick={() => void sendReferral(referral)}
                        >
                          Send to provider inbox
                        </button>
                      ) : null}
                      {(nextReferralStatuses[referral.status] ?? []).length > 0 ? (
                        <div className="review-actions">
                          <select
                            aria-label={`Next status for ${referral.referral_id}`}
                            value={nextStatuses[referral.referral_id] ?? ""}
                            onChange={(event) =>
                              setNextStatuses((current) => ({
                                ...current,
                                [referral.referral_id]: event.target.value,
                              }))
                            }
                          >
                            <option value="">Choose next status</option>
                            {(nextReferralStatuses[referral.status] ?? []).map((status) => (
                              <option key={status} value={status}>
                                {status.replaceAll("_", " ")}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            className="portal-primary"
                            disabled={loading}
                            onClick={() => void updateReferral(referral)}
                          >
                            Save status
                          </button>
                        </div>
                      ) : null}
                    </article>
                  ))}
                </div>
              </section>
            ) : null}
          </>
        )}
        {loading ? (
          <p className="portal-loading" role="status">
            Loading…
          </p>
        ) : null}
      </main>
    </div>
  );
}

export default StaffPortalPage;
