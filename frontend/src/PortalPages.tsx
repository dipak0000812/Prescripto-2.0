import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  assignAdminReferral,
  deactivateProvider,
  getAdminDashboard,
  getAssignableReferralProviders,
  getAdminProviders,
  getAdminProviderApplications,
  getAdminReferrals,
  getAdminUsers,
  getFamilyCareRequests,
  getMyProviderApplications,
  getNotifications,
  getPatientProfile,
  getProviderReferrals,
  getStaffAccess,
  markNotificationRead,
  savePatientProfile,
  reviewProviderApplication,
  respondToProviderReferral,
  sendAdminReferral,
  submitProviderApplication,
  updateAdminReferral,
} from "./api";
import type {
  AdminDashboard,
  AdminUser,
  FamilyCareRequestItem,
  InAppNotification,
  PatientProfile,
  ProviderApplication,
  ProviderApplicationSubmission,
  ProviderListing,
  ProviderReferralItem,
  ReferralProviderOption,
  ReferralQueueItem,
} from "./api";
import { useAuthSession } from "./authContext";
import { isPublicDemoMode } from "./demoMode";
import NotificationBell from "./NotificationBell";
import "./PortalPages.css";

type PortalPageProps = { onBack: () => void };

const initialForm = {
  organization: "",
  contactName: "",
  email: "",
  phone: "",
  website: "",
  licenseNumber: "",
  licenseAuthority: "",
  providerType: "home_care",
  availability: "accepting_referrals",
  street: "",
  city: "",
  state: "",
  postalCode: "",
  radius: "15",
  careLevels: "",
  monthlyMin: "",
  monthlyMax: "",
  paymentOptions: "",
  languages: "",
  amenities: "",
  notes: "",
};

const supportOptions: Record<string, string> = {
  bathing: "Bathing assistance",
  dressing: "Dressing assistance",
  toileting: "Toileting assistance",
  mobility: "Mobility support",
  medication_management: "Medication management",
  memory_support: "Memory support",
  two_person_transfer: "Two-person transfer",
  overnight_supervision: "Overnight supervision",
};

const referralStatuses = [
  "pending_operator_review",
  "contacted_provider",
  "provider_assigned",
  "submitted_to_provider",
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
  provider_accepted: ["completed", "cancelled"],
  provider_declined: ["cancelled"],
};

function splitList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function PortalHeader({
  title,
  description,
  onBack,
  userName,
  onLogout,
}: {
  title: string;
  description: string;
  onBack: () => void;
  userName: string | null;
  onLogout: () => void;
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
      {userName ? (
        <div className="portal-account">
          <NotificationBell />
          <span>{userName}</span>
          <button type="button" onClick={onLogout}>Sign out</button>
        </div>
      ) : null}
    </header>
  );
}

function SignInPrompt({
  title,
  onLogin,
  onSignUp,
  configured,
  loading,
}: {
  title: string;
  onLogin: () => void;
  onSignUp?: () => void;
  configured: boolean;
  loading: boolean;
}) {
  return (
    <section className="portal-card portal-signin">
      <h2>{title}</h2>
      <p>
        {configured
          ? "Sign in with your Zenkai account to continue."
          : "Authentication is not configured for this deployment. Ask the administrator to finish identity setup."}
      </p>
      {loading ? <p role="status">Checking your secure sign-in session…</p> : null}
      {!loading && configured ? (
        <div className="portal-actions">
          <button type="button" className="portal-primary" onClick={onLogin}>
            Log in
          </button>
          {onSignUp ? (
            <button type="button" className="portal-secondary" onClick={onSignUp}>
              Create account
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function NoAccessPrompt({
  title,
  message,
  onLogin,
  onSignUp,
  signUpLabel,
}: {
  title: string;
  message: string;
  onLogin: () => void;
  onSignUp?: () => void;
  signUpLabel?: string;
}) {
  return (
    <section className="portal-card portal-signin">
      <h2>{title}</h2>
      <p>{message}</p>
      <div className="portal-actions">
        <button type="button" className="portal-primary" onClick={onLogin}>
          Sign in with an authorized account
        </button>
        {onSignUp ? (
          <button type="button" className="portal-secondary" onClick={onSignUp}>
            {signUpLabel ?? "Create account"}
          </button>
        ) : null}
      </div>
    </section>
  );
}

export function ProviderOnboardingPage({ onBack }: PortalPageProps) {
  const auth = useAuthSession();
  const demoMode = isPublicDemoMode();
  const [form, setForm] = useState(initialForm);
  const [supports, setSupports] = useState<Record<string, boolean>>(
    Object.fromEntries(Object.keys(supportOptions).map((key) => [key, false])),
  );
  const [applications, setApplications] = useState<ProviderApplication[]>([]);
  const [providerReferrals, setProviderReferrals] = useState<ProviderReferralItem[]>([]);
  const [providerNotifications, setProviderNotifications] = useState<InAppNotification[]>([]);
  const [unreadNotifications, setUnreadNotifications] = useState(0);
  const [showApplicationForm, setShowApplicationForm] = useState(false);
  const [providerReferralNotes, setProviderReferralNotes] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const hasPendingApplication = applications.some(
    (application) => application.status === "pending_review",
  );

  const loadProviderDashboard = useCallback(async () => {
    const [items, notificationsResult] = await Promise.all([
      getMyProviderApplications(auth.getAccessToken),
      getNotifications(auth.getAccessToken),
    ]);
    setApplications(items);
    setProviderNotifications(notificationsResult.items);
    setUnreadNotifications(notificationsResult.unread_count);
    const approved =
      auth.roles.includes("provider") ||
      items.some((application) => application.status === "approved");
    if (!demoMode && approved) {
      setProviderReferrals(await getProviderReferrals(auth.getAccessToken));
    } else {
      setProviderReferrals([]);
    }
  }, [auth.getAccessToken, auth.roles, demoMode]);

  useEffect(() => {
    if (
      !auth.authenticated ||
      auth.accountLoading ||
      (!auth.roles.includes("provider_applicant") && !auth.roles.includes("provider"))
    ) {
      return;
    }
    let active = true;
    void loadProviderDashboard().catch((cause: unknown) => {
      if (active) {
        setError(cause instanceof Error ? cause.message : "Unable to load provider account");
      }
    });
    return () => {
      active = false;
    };
  }, [auth.accountLoading, auth.authenticated, auth.roles, loadProviderDashboard]);

  function updateField(name: keyof typeof initialForm, value: string) {
    setForm((current) => ({ ...current, [name]: value }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setNotice(null);
    const application: ProviderApplicationSubmission = {
      organization_name: form.organization.trim(),
      contact_name: form.contactName.trim(),
      contact_email: form.email.trim(),
      contact_phone: form.phone.trim(),
      website: form.website.trim() || undefined,
      license_number: form.licenseNumber.trim(),
      license_authority: form.licenseAuthority.trim(),
      profile: {
        provider_type: form.providerType,
        address: {
          street: form.street.trim(),
          city: form.city.trim(),
          state: form.state.trim(),
          postal_code: form.postalCode.trim(),
        },
        service_area_km: Number(form.radius),
        care_levels: splitList(form.careLevels),
        supports,
        pricing: {
          monthly_min: Number(form.monthlyMin),
          monthly_max: Number(form.monthlyMax),
        },
        payment_options: splitList(form.paymentOptions),
        languages: splitList(form.languages),
        amenities: splitList(form.amenities),
        availability: { status: form.availability },
        notes: form.notes.trim() || undefined,
      },
    };

    try {
      await submitProviderApplication(application, auth.getAccessToken);
      await loadProviderDashboard();
      setShowApplicationForm(false);
      setNotice("Organization profile submitted. It is under verification review; incoming requests and notifications will appear on your dashboard.");
      setForm(initialForm);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to submit application");
    } finally {
      setLoading(false);
    }
  }

  async function signIn() {
    setError(null);
    try {
      await auth.login({ role: "provider_applicant" });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in");
    }
  }

  async function signUp() {
    setError(null);
    try {
      await auth.login({ role: "provider_applicant", screenHint: "signup" });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to start sign-up");
    }
  }

  async function refreshProviderInbox() {
    setLoading(true);
    setError(null);
    try {
      await loadProviderDashboard();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to refresh provider dashboard");
    } finally {
      setLoading(false);
    }
  }

  async function markProviderNotificationRead(notificationId: string) {
    try {
      const updated = await markNotificationRead(notificationId, auth.getAccessToken);
      setProviderNotifications((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setUnreadNotifications((current) => Math.max(0, current - 1));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update notification");
    }
  }

  async function respondToReferral(
    referral: ProviderReferralItem,
    status: "provider_accepted" | "provider_declined",
  ) {
    const response = providerReferralNotes[referral.referral_id]?.trim() ?? "";
    if (response.length < 10) {
      setError("Enter a response of at least 10 characters before submitting.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await respondToProviderReferral(
        referral.referral_id,
        status,
        response,
        auth.getAccessToken,
      );
      await refreshProviderInbox();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to respond to referral");
    } finally {
      setLoading(false);
    }
  }

  const isProviderUser =
    auth.roles.includes("provider_applicant") || auth.roles.includes("provider");
  const isApprovedProvider =
    auth.roles.includes("provider") ||
    applications.some((application) => application.status === "approved");
  const latestApplication = applications[0] ?? null;
  const shouldShowForm = applications.length === 0 || showApplicationForm;

  return (
    <div className="portal-shell">
      <PortalHeader
        title={auth.authenticated && isProviderUser ? "Provider dashboard" : "Join the care network"}
        description={
          auth.authenticated && isProviderUser
            ? "Manage your organization profile, track verification status, and respond to incoming referrals."
            : "Apply to become a listed care provider. Every application is reviewed before families can see or match with it."
        }
        onBack={onBack}
        userName={auth.userName}
        onLogout={auth.logout}
      />
      <main className="portal-content">
        {!auth.authenticated ? (
          <SignInPrompt
            title="Provider account"
            onLogin={() => void signIn()}
            onSignUp={() => void signUp()}
            configured={auth.configured}
            loading={auth.loading || auth.accountLoading}
          />
        ) : auth.accountLoading ? (
          <p role="status">Restoring your secure account…</p>
        ) : !isProviderUser ? (
          <NoAccessPrompt
            title="Provider access required"
            message={`You are signed in as ${auth.userName ?? "this account"} (${auth.roles.join(", ") || "no provider role"}). Sign in with a Care Provider account or create a new one with account type "Care provider organization".`}
            onLogin={() => void signIn()}
            onSignUp={() => void signUp()}
            signUpLabel="Create provider account"
          />
        ) : (
          <>
            {latestApplication || isApprovedProvider ? (
              <>
                <section className="portal-card">
                  <div className="portal-card-heading">
                    <div>
                      <p className="portal-kicker">USER CARE REQUESTS</p>
                      <h2>Incoming referral requests</h2>
                    </div>
                    <button
                      type="button"
                      className="portal-secondary"
                      onClick={() => void refreshProviderInbox()}
                      disabled={loading}
                    >
                      Refresh dashboard
                    </button>
                  </div>
                  {demoMode ? (
                    <p className="portal-notice">Demo listings are synthetic and cannot receive referrals.</p>
                  ) : !isApprovedProvider ? (
                    <p className="portal-notice">
                      {latestApplication?.status === "rejected"
                        ? "Your organization profile was not approved. Update and resubmit your organization details below to receive user requests."
                        : "Your organization profile is under verification review. Once approved by an administrator, care requests from users routed to your organization will appear here."}
                    </p>
                  ) : (
                    <>
                      <p className="portal-helper">
                        Family care requests routed to your verified organization profile appear here.
                      </p>
                      {providerReferrals.length === 0 ? (
                        <p className="portal-empty">No care requests have been sent to your organization yet.</p>
                      ) : null}
                      <div className="portal-application-list">
                        {providerReferrals.map((referral) => (
                          <article className="review-card" key={referral.referral_id}>
                            <div className="review-card-heading">
                              <div>
                                <h3>Referral {referral.referral_id}</h3>
                                <p>{referral.status.replaceAll("_", " ")} · {referral.care_summary.city || "Location not provided"}</p>
                              </div>
                              <span className="status-tag status-verified">{referral.status.replaceAll("_", " ")}</span>
                            </div>
                            <div className="referral-summary-grid">
                              <section>
                                <h4>Family contact</h4>
                                <p>{referral.family.name || "Not provided"} ({referral.family.relationship || "relationship not provided"})</p>
                                <p>{referral.family.phone || "No phone recorded"}</p>
                              </section>
                              <section>
                                <h4>Care summary</h4>
                                <p>Age {referral.care_summary.recipient_age ?? "not provided"} · PIN {referral.care_summary.postal_code || "not provided"}</p>
                                <p>{referral.care_summary.care_types.join(", ") || "Care type not specified"} · {referral.care_summary.urgency || "timing not specified"}</p>
                                <p>Budget ≤ ₹{referral.care_summary.monthly_budget_max?.toLocaleString("en-IN") ?? "not provided"} / month</p>
                                <p>Languages: {referral.care_summary.languages.join(", ") || "not specified"}</p>
                              </section>
                            </div>
                            {referral.response ? <p className="portal-helper">Your response: {referral.response}</p> : null}
                            {referral.status === "submitted_to_provider" ||
                            referral.status === "pending_provider_response" ? (
                              <>
                                <label className="review-note">
                                  Response or reason
                                  <textarea
                                    rows={2}
                                    value={providerReferralNotes[referral.referral_id] ?? ""}
                                    onChange={(event) => setProviderReferralNotes((current) => ({
                                      ...current,
                                      [referral.referral_id]: event.target.value,
                                    }))}
                                  />
                                </label>
                                <div className="review-actions">
                                  <button
                                    type="button"
                                    className="portal-primary"
                                    disabled={loading}
                                    onClick={() => void respondToReferral(referral, "provider_accepted")}
                                  >
                                    Accept referral
                                  </button>
                                  <button
                                    type="button"
                                    className="portal-danger"
                                    disabled={loading}
                                    onClick={() => void respondToReferral(referral, "provider_declined")}
                                  >
                                    Decline referral
                                  </button>
                                </div>
                              </>
                            ) : null}
                          </article>
                        ))}
                      </div>
                    </>
                  )}
                </section>

                <section className="portal-card">
                  <div className="portal-card-heading">
                    <div>
                      <p className="portal-kicker">ORGANIZATION NOTIFICATIONS</p>
                      <h2>Notifications ({unreadNotifications} unread)</h2>
                    </div>
                    <button
                      type="button"
                      className="portal-secondary"
                      onClick={() => void refreshProviderInbox()}
                      disabled={loading}
                    >
                      Refresh
                    </button>
                  </div>
                  {providerNotifications.length === 0 ? (
                    <p className="portal-empty">No organization notifications yet. Verification updates and incoming user request alerts will appear here.</p>
                  ) : (
                    <div className="portal-application-list">
                      {providerNotifications.map((item) => (
                        <article className="portal-application-row" key={item.id}>
                          <div>
                            <strong>{item.title}</strong>
                            <span>{new Date(item.created_at).toLocaleString()}</span>
                          </div>
                          {!item.read_at ? (
                            <button
                              type="button"
                              className="portal-secondary"
                              onClick={() => void markProviderNotificationRead(item.id)}
                            >
                              Mark read
                            </button>
                          ) : (
                            <span className="status-tag status-verified">Read</span>
                          )}
                          <p>{item.body}</p>
                        </article>
                      ))}
                    </div>
                  )}
                </section>

                {latestApplication ? (
                <section className="portal-card">
                  <div className="portal-card-heading">
                    <div>
                      <p className="portal-kicker">ORGANIZATION PROFILE</p>
                      <h2>{latestApplication.organization_name}</h2>
                    </div>
                    <span className={`status-tag status-${latestApplication.status}`}>
                      {latestApplication.status.replaceAll("_", " ")}
                    </span>
                  </div>
                  <dl className="review-details">
                    <div>
                      <dt>Contact person</dt>
                      <dd>{latestApplication.contact_name}</dd>
                    </div>
                    <div>
                      <dt>Contact email &amp; phone</dt>
                      <dd>{latestApplication.contact_email} · {latestApplication.contact_phone}</dd>
                    </div>
                    <div>
                      <dt>Registration / license</dt>
                      <dd>{latestApplication.license_number} ({latestApplication.license_authority})</dd>
                    </div>
                    <div>
                      <dt>Care category &amp; area</dt>
                      <dd>{latestApplication.profile.provider_type.replaceAll("_", " ")} · {latestApplication.profile.address.city}, {latestApplication.profile.address.state} {latestApplication.profile.address.postal_code}</dd>
                    </div>
                    <div>
                      <dt>Monthly pricing</dt>
                      <dd>₹{latestApplication.profile.pricing.monthly_min.toLocaleString("en-IN")} – ₹{latestApplication.profile.pricing.monthly_max.toLocaleString("en-IN")}</dd>
                    </div>
                    {latestApplication.review_notes ? (
                      <div>
                        <dt>Review notes</dt>
                        <dd>{latestApplication.review_notes}</dd>
                      </div>
                    ) : null}
                  </dl>
                  {!hasPendingApplication ? (
                    <div className="portal-actions">
                      <button
                        type="button"
                        className="portal-secondary"
                        onClick={() => setShowApplicationForm((current) => !current)}
                      >
                        {showApplicationForm ? "Hide profile form" : "Submit updated organization profile"}
                      </button>
                    </div>
                  ) : null}
                </section>
                ) : null}
              </>
            ) : null}

            {shouldShowForm ? (
            <section className="portal-card">
              <div className="portal-card-heading">
                <div>
                  <p className="portal-kicker">PROVIDER REGISTRATION</p>
                  <h2>Organization and care profile</h2>
                </div>
                <span className="portal-review-badge">Manual review required</span>
              </div>
              <p className="portal-helper">
                Complete your organization details, registration number, contact details, and care capabilities below. After submitting, your dashboard will show verification status, organization notifications, and incoming user care requests.
              </p>
              <form className="portal-form" onSubmit={(event) => void submit(event)}>
                <label>
                  Organization name
                  <input required minLength={2} maxLength={255} value={form.organization} onChange={(event) => updateField("organization", event.target.value)} />
                </label>
                <label>
                  Primary contact name
                  <input required minLength={2} maxLength={255} value={form.contactName} onChange={(event) => updateField("contactName", event.target.value)} />
                </label>
                <label>
                  Work email
                  <input required type="email" value={form.email} onChange={(event) => updateField("email", event.target.value)} />
                </label>
                <label>
                  Indian mobile number
                  <input required type="tel" inputMode="tel" placeholder="+91 98765 43210" value={form.phone} onChange={(event) => updateField("phone", event.target.value)} />
                </label>
                <label>
                  Website (optional)
                  <input type="url" placeholder="https://" value={form.website} onChange={(event) => updateField("website", event.target.value)} />
                </label>
                <label>
                  License / registration number
                  <input required value={form.licenseNumber} onChange={(event) => updateField("licenseNumber", event.target.value)} />
                </label>
                <label>
                  Issuing authority
                  <input required value={form.licenseAuthority} onChange={(event) => updateField("licenseAuthority", event.target.value)} />
                </label>
                <label>
                  Care category
                  <select value={form.providerType} onChange={(event) => updateField("providerType", event.target.value)}>
                    <option value="home_care">Home care / nursing</option>
                    <option value="skilled_nursing">Skilled nursing</option>
                    <option value="memory_care">Dementia and memory care</option>
                    <option value="assisted_living">Assisted senior living</option>
                    <option value="hospice">Palliative care</option>
                    <option value="respite">Respite care</option>
                  </select>
                </label>
                <label>
                  Current referral availability
                  <select value={form.availability} onChange={(event) => updateField("availability", event.target.value)}>
                    <option value="accepting_referrals">Accepting referrals</option>
                    <option value="limited_capacity">Limited capacity</option>
                    <option value="unavailable">Not accepting referrals</option>
                  </select>
                </label>
                <label>
                  Street / locality
                  <input value={form.street} onChange={(event) => updateField("street", event.target.value)} />
                </label>
                <label>
                  City
                  <input required value={form.city} onChange={(event) => updateField("city", event.target.value)} />
                </label>
                <label>
                  State
                  <input required value={form.state} onChange={(event) => updateField("state", event.target.value)} />
                </label>
                <label>
                  Six-digit PIN code
                  <input required inputMode="numeric" pattern="[1-9][0-9]{5}" maxLength={6} value={form.postalCode} onChange={(event) => updateField("postalCode", event.target.value)} />
                </label>
                <label>
                  Service radius (km)
                  <input required type="number" min="1" max="250" value={form.radius} onChange={(event) => updateField("radius", event.target.value)} />
                </label>
                <label>
                  Monthly minimum (₹)
                  <input required type="number" min="0" value={form.monthlyMin} onChange={(event) => updateField("monthlyMin", event.target.value)} />
                </label>
                <label>
                  Monthly maximum (₹)
                  <input required type="number" min="0" value={form.monthlyMax} onChange={(event) => updateField("monthlyMax", event.target.value)} />
                </label>
                <label>
                  Care specialties (comma separated)
                  <input placeholder="post-stroke recovery, dementia support" value={form.careLevels} onChange={(event) => updateField("careLevels", event.target.value)} />
                </label>
                <fieldset className="portal-supports portal-wide">
                  <legend>Capabilities your organization provides</legend>
                  {Object.entries(supportOptions).map(([key, label]) => (
                    <label key={key}>
                      <input
                        type="checkbox"
                        checked={supports[key] ?? false}
                        onChange={(event) => setSupports((current) => ({ ...current, [key]: event.target.checked }))}
                      />
                      {label}
                    </label>
                  ))}
                </fieldset>
                <label>
                  Languages supported (comma separated)
                  <input required placeholder="Marathi, Hindi, English" value={form.languages} onChange={(event) => updateField("languages", event.target.value)} />
                </label>
                <label>
                  Payment options (comma separated)
                  <input placeholder="monthly, insurance" value={form.paymentOptions} onChange={(event) => updateField("paymentOptions", event.target.value)} />
                </label>
                <label>
                  Amenities (comma separated)
                  <input placeholder="accessible bathroom, lift" value={form.amenities} onChange={(event) => updateField("amenities", event.target.value)} />
                </label>
                <label className="portal-wide">
                  Additional service details (no patient information)
                  <textarea rows={4} maxLength={2000} value={form.notes} onChange={(event) => updateField("notes", event.target.value)} />
                </label>
                <div className="portal-wide portal-form-actions">
                  <button className="portal-primary" disabled={loading || hasPendingApplication} type="submit">
                    {loading ? "Submitting…" : hasPendingApplication ? "Application under review" : "Submit for verification"}
                  </button>
                  <span>Your listing stays unpublished until manual approval.</span>
                </div>
              </form>
              {error ? <p className="portal-error" role="alert">{error}</p> : null}
              {notice ? <p className="portal-success" role="status">{notice}</p> : null}
            </section>
            ) : null}

            {applications.length > 1 ? (
              <section className="portal-card">
                <h2>Previous submissions</h2>
                <div className="portal-application-list">
                  {applications.map((application) => (
                    <article className="portal-application-row" key={application.id}>
                      <div>
                        <strong>{application.organization_name}</strong>
                        <span>Submitted {new Date(application.created_at).toLocaleDateString()}</span>
                      </div>
                      <span className={`status-tag status-${application.status}`}>{application.status.replaceAll("_", " ")}</span>
                      {application.review_notes ? <p>{application.review_notes}</p> : null}
                    </article>
                  ))}
                </div>
              </section>
            ) : null}
            {error && !shouldShowForm ? <p className="portal-error" role="alert">{error}</p> : null}
            {notice && !shouldShowForm ? <p className="portal-success" role="status">{notice}</p> : null}
            {auth.accountError ? <p className="portal-error" role="alert">{auth.accountError}</p> : null}
          </>
        )}
      </main>
    </div>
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

  const loadDashboard = useCallback(async (status = referralFilter) => {
    setLoading(true);
    setError(null);
    try {
      const access = await getStaffAccess(auth.getAccessToken);
      setPermissions(access.permissions);
      const canManageProviders = access.permissions.includes("manage:providers");
      const canManageReferrals = access.permissions.includes("manage:referrals");
      const [applicationRows, providerRows, referralRows, referralProviderRows] = await Promise.all([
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
      ]);
      setApplications(applicationRows);
      setProviders(providerRows);
      setReferrals(referralRows);
      setReferralProviders(referralProviderRows);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load staff dashboard");
    } finally {
      setLoading(false);
    }
  }, [auth.getAccessToken, referralFilter]);

  const canManageProviders = permissions.includes("manage:providers");
  const canManageReferrals = permissions.includes("manage:referrals");

  async function signIn() {
    setError(null);
    try {
      await auth.login();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in");
    }
  }

  useEffect(() => {
    if (auth.authenticated) {
      void loadDashboard();
    }
  }, [auth.authenticated, loadDashboard]);

  async function review(application: ProviderApplication, action: "approve" | "reject") {
    const notes = applicationNotes[application.id]?.trim() ?? "";
    if (notes.length < 20 && action === "approve") {
      setError(
        demoMode
          ? "Add a note of at least 20 characters stating this is a simulated demo approval."
          : "Record at least 20 characters describing how the license was checked.",
      );
      return;
    }
    if (notes.length < 10) {
      setError("Add a review note before updating this application.");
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
      await assignAdminReferral(
        referral.referral_id,
        providerId,
        notes,
        auth.getAccessToken,
      );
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
        title="Staff operations"
        description="Verify provider applications and coordinate consented family referrals."
        onBack={onBack}
        userName={auth.userName}
        onLogout={auth.logout}
      />
      <main className="portal-content">
        {!auth.authenticated ? (
          <SignInPrompt
            title="Staff sign-in required"
            onLogin={() => void signIn()}
            configured={auth.configured}
            loading={auth.loading}
          />
        ) : (
          <>
            <div className="portal-notice">
              {demoMode
                ? "Evaluation demo only: approval simulates the workflow. These listings remain labeled unverified, and referrals are not sent."
                : canManageProviders && canManageReferrals
                  ? "Provider review and consented referral coordination are separated by Auth0 permission. Review business credentials only; care history is available only in the referral queue after family consent and phone verification."
                  : canManageProviders
                    ? "Your provider-review permission allows business credential review and listing management. Referral details are restricted to referral coordinators."
                    : canManageReferrals
                      ? "Your referral-coordination permission allows access to family details only after consent and phone verification. Provider listing review is restricted to reviewers."
                      : "Your account has no assigned Zenkai staff permissions. Ask an Auth0 administrator to assign a staff role."}
            </div>
            {canManageProviders || canManageReferrals ? (
              <button
                type="button"
                className="portal-secondary"
                onClick={() => void loadDashboard()}
                disabled={loading}
              >
                Refresh dashboard
              </button>
            ) : null}
            {canManageProviders ? (
              <>
            <section className="portal-card">
              <div className="portal-card-heading">
                <div>
                  <p className="portal-kicker">PROVIDER DIRECTORY</p>
                  <h2>Applications awaiting review</h2>
                </div>
                <button type="button" className="portal-secondary" onClick={() => void loadDashboard()} disabled={loading}>
                  Refresh
                </button>
              </div>
              {applications.length === 0 ? <p className="portal-empty">No provider applications are awaiting review.</p> : null}
              <div className="portal-application-list">
                {applications.map((application) => (
                  <article className="review-card" key={application.id}>
                    <div className="review-card-heading">
                      <div>
                        <h3>{application.organization_name}</h3>
                        <p>{application.profile.provider_type.replaceAll("_", " ")} · {application.profile.address.city}, {application.profile.address.postal_code}</p>
                      </div>
                      <span className="status-tag status-pending_review">Pending review</span>
                    </div>
                    <dl className="review-details">
                      <div><dt>Contact</dt><dd>{application.contact_name} · {application.contact_phone} · {application.contact_email}</dd></div>
                      <div><dt>Registration</dt><dd>{application.license_number} · {application.license_authority}</dd></div>
                      <div><dt>Pricing / languages</dt><dd>₹{application.profile.pricing.monthly_min.toLocaleString("en-IN")}–₹{application.profile.pricing.monthly_max.toLocaleString("en-IN")} / month · {application.profile.languages.join(", ")}</dd></div>
                      {application.website ? <div><dt>Website</dt><dd><a href={application.website} target="_blank" rel="noreferrer">{application.website}</a></dd></div> : null}
                    </dl>
                    <label className="review-note">
                      {demoMode
                        ? "Demo review note (state that the submitted details were not independently verified)"
                        : "Review notes (include the source used to verify the registration)"}
                      <textarea
                        rows={3}
                        value={applicationNotes[application.id] ?? ""}
                        onChange={(event) => setApplicationNotes((current) => ({ ...current, [application.id]: event.target.value }))}
                      />
                    </label>
                    <div className="review-actions">
                      <button type="button" className="portal-primary" disabled={loading} onClick={() => void review(application, "approve")}>
                        {demoMode ? "Approve demo listing" : "Approve and publish"}
                      </button>
                      <button type="button" className="portal-danger" disabled={loading} onClick={() => void review(application, "reject")}>Reject</button>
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
              {providers.length === 0 ? <p className="portal-empty">No provider listings yet.</p> : null}
              <div className="portal-application-list">
                {providers.map((provider) => (
                  <article className="review-card" key={provider.id}>
                    <div className="review-card-heading">
                      <div>
                        <h3>{provider.name}</h3>
                        <p>{provider.provider_type.replaceAll("_", " ")} · {provider.city}, {provider.state} {provider.postal_code}</p>
                      </div>
                      <span className={`status-tag ${provider.verification_status === "verified" ? "status-verified" : "status-pending_review"}`}>
                        {provider.verification_status === "verified"
                          ? "Verified listing"
                          : provider.verification_status === "demo"
                            ? "Synthetic sample · not verified"
                            : "Unverified listing"}
                      </span>
                      <span className={`status-tag ${provider.is_active ? "status-verified" : "status-cancelled"}`}>
                        {provider.is_active ? "Active" : "Inactive"}
                      </span>
                    </div>
                    <p className="portal-helper">{provider.contact_phone} · {provider.contact_email}</p>
                    {provider.is_active ? (
                      <>
                        <label className="review-note">
                          Reason for taking this listing offline
                          <textarea
                            rows={2}
                            value={providerNotes[provider.id] ?? ""}
                            onChange={(event) => setProviderNotes((current) => ({ ...current, [provider.id]: event.target.value }))}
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
                  {referralStatuses.map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}
                </select>
              </div>
              {referrals.length === 0 ? <p className="portal-empty">No referrals in this status.</p> : null}
              <div className="portal-referral-list">
                {referrals.map((referral) => (
                  <article className="review-card referral-review-card" key={referral.referral_id}>
                    <div className="review-card-heading">
                      <div>
                        <h3>{referral.family.name || "Family"} → {referral.provider.name}</h3>
                        <p>{referral.status.replaceAll("_", " ")} · PIN {referral.care_summary.postal_code || "not provided"}</p>
                      </div>
                      <span className="status-tag status-verified">{referral.contact_verified ? "Contact verified" : "Unverified"}</span>
                    </div>
                    <div className="referral-summary-grid">
                      <section>
                        <h4>Family contact</h4>
                        <p>{referral.family.name || "Not provided"} ({referral.family.relationship || "relationship not provided"})</p>
                        <p>{referral.family.phone || "No phone recorded"}</p>
                      </section>
                      <section>
                        <h4>Provider contact</h4>
                        <p>{referral.provider.phone || "No listed phone"}</p>
                        <p>{referral.provider.email || "No listed email"}</p>
                      </section>
                      <section>
                        <h4>Care summary</h4>
                        <p>Age {referral.care_summary.recipient_age ?? "not provided"} · {referral.care_summary.city || "location not provided"}</p>
                        <p>{referral.care_summary.care_types.join(", ") || "Care type not specified"} · {referral.care_summary.urgency || "timing not specified"}</p>
                        <p>Budget ≤ ₹{referral.care_summary.monthly_budget_max?.toLocaleString("en-IN") ?? "not provided"} / month</p>
                        <p>Languages: {referral.care_summary.languages.join(", ") || "not specified"}</p>
                      </section>
                    </div>
                    <label className="review-note">
                      Operational note (do not enter unnecessary clinical details)
                      <textarea
                        rows={2}
                        value={referralNotes[referral.referral_id] ?? ""}
                        onChange={(event) => setReferralNotes((current) => ({ ...current, [referral.referral_id]: event.target.value }))}
                      />
                    </label>
                    {["pending_operator_review", "contacted_provider"].includes(referral.status) ? (
                      <div className="review-actions">
                        <select
                          aria-label={`Approved provider for ${referral.referral_id}`}
                          value={assignmentProviderIds[referral.referral_id] ?? ""}
                          onChange={(event) => setAssignmentProviderIds((current) => ({
                            ...current,
                            [referral.referral_id]: event.target.value,
                          }))}
                        >
                          <option value="">Choose approved provider</option>
                          {referralProviders.map((provider) => (
                            <option key={provider.id} value={provider.id}>
                              {provider.name} · {provider.city} · ₹{provider.monthly_min.toLocaleString("en-IN")}–₹{provider.monthly_max.toLocaleString("en-IN")} / month · {provider.availability.replaceAll("_", " ")}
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
                      <>
                        <p className="portal-helper">
                          Placing this in the provider&apos;s Zenkai inbox does not send an email or make a phone call.
                        </p>
                        <button
                          type="button"
                          className="portal-primary"
                          disabled={loading}
                          onClick={() => void sendReferral(referral)}
                        >
                          Send to provider inbox
                        </button>
                      </>
                    ) : null}
                    {(nextReferralStatuses[referral.status] ?? []).length > 0 ? (
                      <div className="review-actions">
                        <select
                          aria-label={`Next status for ${referral.referral_id}`}
                          value={nextStatuses[referral.referral_id] ?? ""}
                          onChange={(event) => setNextStatuses((current) => ({ ...current, [referral.referral_id]: event.target.value }))}
                        >
                          <option value="">Choose next status</option>
                          {(nextReferralStatuses[referral.status] ?? []).map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}
                        </select>
                        <button type="button" className="portal-primary" disabled={loading} onClick={() => void updateReferral(referral)}>Save status</button>
                      </div>
                    ) : null}
                  </article>
                ))}
              </div>
            </section>
            ) : null}
          </>
        )}
        {loading ? <p className="portal-loading" role="status">Loading…</p> : null}
        {error ? <p className="portal-error" role="alert">{error}</p> : null}
      </main>
    </div>
  );
}

const emptyPatientProfile: PatientProfile = {
  display_name: "",
  phone: null,
  relationship_to_recipient: null,
  city: null,
  state: null,
  postal_code: null,
};

export function PatientDashboardPage({ onBack }: PortalPageProps) {
  const auth = useAuthSession();
  const [profile, setProfile] = useState<PatientProfile>(emptyPatientProfile);
  const [hasProfile, setHasProfile] = useState(false);
  const [requests, setRequests] = useState<FamilyCareRequestItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [savedProfile, careRequests] = await Promise.all([
        getPatientProfile(auth.getAccessToken),
        getFamilyCareRequests(auth.getAccessToken),
      ]);
      setProfile(
        savedProfile ?? {
          ...emptyPatientProfile,
          display_name: auth.userName ?? "",
        },
      );
      setHasProfile(savedProfile !== null);
      setRequests(careRequests);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load your patient dashboard");
    } finally {
      setLoading(false);
    }
  }, [auth.getAccessToken, auth.userName]);

  useEffect(() => {
    if (
      !auth.authenticated ||
      auth.accountLoading ||
      !auth.roles.includes("patient")
    ) {
      return;
    }
    void refresh();
  }, [auth.accountLoading, auth.authenticated, auth.roles, refresh]);

  function updateProfile<K extends keyof PatientProfile>(
    key: K,
    value: PatientProfile[K],
  ) {
    setProfile((current) => ({ ...current, [key]: value }));
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await savePatientProfile(profile, auth.getAccessToken);
      setProfile(saved);
      setHasProfile(true);
      setNotice("Your patient profile was saved securely.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save your profile");
    } finally {
      setLoading(false);
    }
  }

  async function signIn(role: "patient", screenHint?: "signup") {
    setError(null);
    try {
      await auth.login({ role, screenHint, forcePrompt: auth.authenticated });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in");
    }
  }

  return (
    <div className="portal-shell">
      <PortalHeader
        title="Your care dashboard"
        description="Manage your contact profile and follow the status of your care requests."
        onBack={onBack}
        userName={auth.userName}
        onLogout={auth.logout}
      />
      <main className="portal-content">
        {!auth.authenticated ? (
          <SignInPrompt
            title="Patient account"
            onLogin={() => void signIn("patient")}
            onSignUp={() => void signIn("patient", "signup")}
            configured={auth.configured}
            loading={auth.loading}
          />
        ) : auth.accountLoading ? (
          <p role="status">Restoring your secure account…</p>
        ) : !auth.roles.includes("patient") ? (
          <NoAccessPrompt
            title="Patient access required"
            message="This account does not have a patient role. Sign in or create a patient account to manage your profile and care requests."
            onLogin={() => void signIn("patient")}
          />
        ) : (
          <>
            <section className="portal-card">
              <div className="portal-card-heading">
                <div>
                  <p className="portal-kicker">PATIENT PROFILE</p>
                  <h2>{hasProfile ? "Edit your profile" : "Complete your profile"}</h2>
                </div>
                <button type="button" className="portal-secondary" onClick={() => void refresh()} disabled={loading}>
                  Refresh
                </button>
              </div>
              <form className="portal-form" onSubmit={(event) => void saveProfile(event)}>
                <label>
                  Your name
                  <input
                    required
                    minLength={2}
                    maxLength={150}
                    value={profile.display_name}
                    onChange={(event) => updateProfile("display_name", event.target.value)}
                  />
                </label>
                <label>
                  Mobile phone
                  <input
                    type="tel"
                    placeholder="+91 98765 43210"
                    value={profile.phone ?? ""}
                    onChange={(event) => updateProfile("phone", event.target.value || null)}
                  />
                </label>
                <label>
                  Relationship to the care recipient
                  <input
                    placeholder="Daughter, Son, Spouse"
                    value={profile.relationship_to_recipient ?? ""}
                    onChange={(event) =>
                      updateProfile("relationship_to_recipient", event.target.value || null)
                    }
                  />
                </label>
                <label>
                  City
                  <input
                    placeholder="Pune"
                    value={profile.city ?? ""}
                    onChange={(event) => updateProfile("city", event.target.value || null)}
                  />
                </label>
                <label>
                  State
                  <input
                    placeholder="Maharashtra"
                    value={profile.state ?? ""}
                    onChange={(event) => updateProfile("state", event.target.value || null)}
                  />
                </label>
                <label>
                  PIN code
                  <input
                    inputMode="numeric"
                    maxLength={6}
                    placeholder="411038"
                    value={profile.postal_code ?? ""}
                    onChange={(event) =>
                      updateProfile("postal_code", event.target.value || null)
                    }
                  />
                </label>
                <button type="submit" className="portal-primary" disabled={loading}>
                  Save profile
                </button>
              </form>
              {notice ? <p className="portal-notice" role="status">{notice}</p> : null}
              {error ? <p className="portal-error" role="alert">{error}</p> : null}
            </section>

            <section className="portal-card">
              <div className="portal-card-heading">
                <div>
                  <p className="portal-kicker">CARE REQUESTS</p>
                  <h2>Your request history</h2>
                </div>
                <button type="button" className="portal-secondary" onClick={() => void refresh()} disabled={loading}>
                  Refresh requests
                </button>
              </div>
              {requests.length === 0 ? (
                <p className="portal-empty">No care requests are associated with your account yet.</p>
              ) : (
                <div className="portal-application-list">
                  {requests.map((request) => (
                    <article className="review-card" key={request.reference_id}>
                      <h3>{request.provider_name ?? "Selected provider"}</h3>
                      <p>
                        {request.status.replaceAll("_", " ")} · Reference {request.reference_id}
                      </p>
                      <time dateTime={request.updated_at}>
                        Updated {new Date(request.updated_at).toLocaleString()}
                      </time>
                    </article>
                  ))}
                </div>
              )}
            </section>
          </>
        )}
        {auth.accountError ? <p className="portal-error" role="alert">{auth.accountError}</p> : null}
        {loading ? <p className="portal-loading" role="status">Loading…</p> : null}
      </main>
    </div>
  );
}

const adminReferralStatuses = [
  "all",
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

function DailyChart({
  title,
  values,
}: {
  title: string;
  values: { day: string; count: number }[];
}) {
  const maximum = Math.max(1, ...values.map((item) => item.count));
  return (
    <section className="portal-card admin-chart">
      <h2>{title}</h2>
      <div className="admin-chart-bars" role="img" aria-label={title}>
        {values.map((item) => (
          <span
            key={item.day}
            title={`${item.day}: ${item.count}`}
            aria-label={`${item.day}: ${item.count}`}
            style={{ height: `${Math.max(3, (item.count / maximum) * 100)}%` }}
          />
        ))}
      </div>
      <div className="admin-chart-range">
        <span>{values[0]?.day}</span>
        <span>{values[values.length - 1]?.day}</span>
      </div>
    </section>
  );
}

export function AdminDashboardPage({ onBack }: PortalPageProps) {
  const auth = useAuthSession();
  const [days, setDays] = useState(30);
  const [referralFilter, setReferralFilter] = useState("all");
  const [dashboard, setDashboard] = useState<AdminDashboard | null>(null);
  const [applications, setApplications] = useState<ProviderApplication[]>([]);
  const [referrals, setReferrals] = useState<ReferralQueueItem[]>([]);
  const [patients, setPatients] = useState<AdminUser[]>([]);
  const [providers, setProviders] = useState<AdminUser[]>([]);
  const [listings, setListings] = useState<ProviderListing[]>([]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const results = await Promise.all([
        getAdminDashboard(auth.getAccessToken, days),
        Promise.all(
          ["pending_review", "approved", "rejected"].map((status) =>
            getAdminProviderApplications(auth.getAccessToken, status),
          ),
        ),
        getAdminReferrals(referralFilter, auth.getAccessToken),
        getAdminUsers("patient", auth.getAccessToken),
        getAdminUsers("provider", auth.getAccessToken),
        getAdminProviders(auth.getAccessToken),
      ]);
      setDashboard(results[0]);
      setApplications(results[1].flat());
      setReferrals(results[2]);
      setPatients(results[3]);
      setProviders(results[4]);
      setListings(results[5]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load admin dashboard");
    } finally {
      setLoading(false);
    }
  }, [auth.getAccessToken, days, referralFilter]);

  useEffect(() => {
    if (
      auth.authenticated &&
      !auth.accountLoading &&
      auth.permissions.includes("view:admin_dashboard")
    ) {
      void loadDashboard();
    }
  }, [auth.accountLoading, auth.authenticated, auth.permissions, loadDashboard]);

  async function review(application: ProviderApplication, action: "approve" | "reject") {
    const note = notes[application.id]?.trim() ?? "";
    if (note.length < (action === "approve" ? 20 : 10)) {
      setError(action === "approve"
        ? "Add at least 20 characters describing the credential verification."
        : "Add at least 10 characters explaining the rejection.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await reviewProviderApplication(application.id, action, note, auth.getAccessToken);
      await loadDashboard();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to review this application");
      setLoading(false);
    }
  }

  async function signIn() {
    setError(null);
    try {
      await auth.login({ forcePrompt: auth.authenticated });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in");
    }
  }

  return (
    <div className="portal-shell">
      <PortalHeader
        title="Admin dashboard"
        description="Review users, provider applications, referrals, and 30-day service analytics."
        onBack={onBack}
        userName={auth.userName}
        onLogout={auth.logout}
      />
      <main className="portal-content">
        {!auth.authenticated ? (
          <SignInPrompt
            title="Administrator sign-in"
            onLogin={() => void signIn()}
            configured={auth.configured}
            loading={auth.loading}
          />
        ) : auth.accountLoading ? (
          <p role="status">Restoring your secure account…</p>
        ) : !auth.permissions.includes("view:admin_dashboard") ? (
          <NoAccessPrompt
            title="Administrator access required"
            message="Admin permissions are assigned by an Auth0 administrator and checked by the backend. This account does not have dashboard access."
            onLogin={() => void signIn()}
          />
        ) : (
          <>
            <section className="portal-card">
              <div className="portal-card-heading">
                <div>
                  <p className="portal-kicker">OVERVIEW</p>
                  <h2>Platform activity</h2>
                </div>
                <label>
                  Analytics range
                  <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
                    <option value={7}>7 days</option>
                    <option value={30}>30 days</option>
                    <option value={90}>90 days</option>
                  </select>
                </label>
                <button type="button" className="portal-secondary" onClick={() => void loadDashboard()} disabled={loading}>
                  Refresh dashboard
                </button>
              </div>
              {dashboard ? (
                <div className="admin-stat-grid">
                  <article><span>Total users</span><strong>{dashboard.total_users}</strong></article>
                  <article><span>Patients</span><strong>{dashboard.patients}</strong></article>
                  <article><span>Approved providers</span><strong>{dashboard.providers}</strong></article>
                  <article><span>Provider acceptance</span><strong>{dashboard.acceptance_rate}%</strong></article>
                </div>
              ) : null}
            </section>
            {dashboard ? (
              <div className="admin-chart-grid">
                <DailyChart title="Signups per day" values={dashboard.signups_by_day} />
                <DailyChart title="Referrals per day" values={dashboard.referrals_by_day} />
              </div>
            ) : null}

            <section className="portal-card">
              <div className="portal-card-heading">
                <h2>Provider applications</h2>
                <span>
                  Pending {dashboard?.applications.pending_review ?? 0} · Approved {dashboard?.applications.approved ?? 0} · Rejected {dashboard?.applications.rejected ?? 0}
                </span>
              </div>
              {applications.length === 0 ? <p className="portal-empty">No applications have been submitted.</p> : null}
              <div className="portal-application-list">
                {applications.map((application) => (
                  <article className="review-card" key={application.id}>
                    <div className="review-card-heading">
                      <h3>{application.organization_name}</h3>
                      <span className={`status-tag status-${application.status}`}>
                        {application.status.replaceAll("_", " ")}
                      </span>
                    </div>
                    <p>{application.contact_name} · {application.contact_email} · {application.license_number}</p>
                    {application.status === "pending_review" ? (
                      <>
                        <label className="review-note">
                          Review decision notes
                          <textarea
                            rows={3}
                            value={notes[application.id] ?? ""}
                            onChange={(event) =>
                              setNotes((current) => ({ ...current, [application.id]: event.target.value }))
                            }
                          />
                        </label>
                        <div className="review-actions">
                          <button type="button" className="portal-primary" disabled={loading} onClick={() => void review(application, "approve")}>
                            Approve
                          </button>
                          <button type="button" className="portal-danger" disabled={loading} onClick={() => void review(application, "reject")}>
                            Reject
                          </button>
                        </div>
                      </>
                    ) : null}
                  </article>
                ))}
              </div>
            </section>

            <section className="portal-card">
              <div className="portal-card-heading">
                <h2>Referrals</h2>
                <label>
                  Status filter
                  <select value={referralFilter} onChange={(event) => setReferralFilter(event.target.value)}>
                    {adminReferralStatuses.map((status) => (
                      <option key={status} value={status}>{status.replaceAll("_", " ")}</option>
                    ))}
                  </select>
                </label>
              </div>
              {referrals.length === 0 ? <p className="portal-empty">No referrals match this filter.</p> : null}
              <div className="portal-application-list">
                {referrals.map((referral) => (
                  <article className="review-card" key={referral.referral_id}>
                    <h3>{referral.family.name || "Family"} → {referral.provider.name}</h3>
                    <p>{referral.status.replaceAll("_", " ")} · {referral.referral_id}</p>
                    <p>{referral.care_summary.city || "Location not provided"} · {referral.care_summary.care_types.join(", ")}</p>
                  </article>
                ))}
              </div>
            </section>

            <section className="portal-card">
              <h2>Patients</h2>
              {patients.length === 0 ? <p className="portal-empty">No patient accounts synced yet.</p> : null}
              {patients.map((patient) => (
                <p key={patient.subject}>{patient.name || patient.subject} · {patient.email || "No email"} · {new Date(patient.created_at).toLocaleDateString()}</p>
              ))}
            </section>

            <section className="portal-card">
              <h2>Approved provider accounts</h2>
              {providers.length === 0 ? <p className="portal-empty">No approved provider accounts yet.</p> : null}
              {providers.map((provider) => (
                <p key={provider.subject}>{provider.name || provider.subject} · {provider.email || "No email"}</p>
              ))}
              <h3>Provider listings</h3>
              {listings.map((provider) => (
                <p key={provider.id}>{provider.name} · {provider.city}, {provider.state} · {provider.verification_status}</p>
              ))}
            </section>
          </>
        )}
        {auth.accountError ? <p className="portal-error" role="alert">{auth.accountError}</p> : null}
        {loading ? <p className="portal-loading" role="status">Loading…</p> : null}
        {error ? <p className="portal-error" role="alert">{error}</p> : null}
      </main>
    </div>
  );
}
