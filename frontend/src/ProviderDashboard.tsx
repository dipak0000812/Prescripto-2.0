import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import {
  formatRequestStatusLabel,
  getMyProviderApplications,
  getNotifications,
  getProviderReferrals,
  getProviderRequests,
  markNotificationRead,
  markProviderRequestSeen,
  respondToProviderReferral,
  respondToProviderRequest,
  submitProviderApplication,
} from "./api";
import type {
  CareRequestDetail,
  InAppNotification,
  ProviderApplication,
  ProviderApplicationSubmission,
  ProviderReferralItem,
} from "./api";
import { useAuthSession } from "./authContext";
import { isPublicDemoMode } from "./demoMode";
import NotificationBell from "./NotificationBell";
import { LiveStatusBadge, NoAccessPrompt, PortalHeader, SignInPrompt } from "./PortalPages";
import RequestTimeline from "./RequestTimeline";
import { useLiveEvents, type LiveConnectionState } from "./useLiveEvents";
import "./PortalPages.css";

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

function splitList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export type ProviderDashboardViewProps = {
  onBack?: () => void;
  userName?: string | null;
  onLogout?: () => void;
  applications: ProviderApplication[];
  referrals: ProviderReferralItem[];
  notifications: InAppNotification[];
  unreadNotifications: number;
  referralNotes: Record<string, string>;
  onReferralNoteChange: (referralId: string, note: string) => void;
  onRespondReferral: (referralId: string, decision: "accept" | "reject") => void;
  onMarkRead: (notificationId: string) => void;
  onRefresh: () => void;
  respondingId: string | null;
  showForm: boolean;
  onToggleForm: () => void;
  formContent: ReactNode;
  loading: boolean;
  error: string | null;
  notice?: string | null;
  toast?: string | null;
  onDismissToast?: () => void;
  liveStatus: LiveConnectionState;
  lastUpdated: string | null;
  publicDemo: boolean;
  careRequests?: CareRequestDetail[];
  requestNotes?: Record<string, string>;
  onRequestNoteChange?: (requestId: string, note: string) => void;
  onMarkRequestSeen?: (requestId: string) => void;
  onRespondRequest?: (requestId: string, decision: "accept" | "reject") => void;
  respondingRequestId?: string | null;
  headerMeta?: ReactNode;
};

export function ProviderDashboardView({
  onBack,
  userName,
  onLogout,
  applications,
  referrals,
  notifications,
  unreadNotifications,
  referralNotes,
  onReferralNoteChange,
  onRespondReferral,
  onMarkRead,
  onRefresh,
  respondingId,
  showForm,
  onToggleForm,
  formContent,
  loading,
  error,
  notice,
  toast,
  onDismissToast,
  liveStatus,
  lastUpdated,
  publicDemo,
  careRequests = [],
  requestNotes = {},
  onRequestNoteChange,
  onMarkRequestSeen,
  onRespondRequest,
  respondingRequestId,
  headerMeta,
}: ProviderDashboardViewProps) {
  const latestApplication = applications[0] ?? null;
  const approved = latestApplication?.status === "approved";
  const pending = latestApplication?.status === "pending_review";
  const rejected = latestApplication?.status === "rejected";

  const activeCareRequests = careRequests.filter(
    (item) =>
      item.status === "sent_to_provider" ||
      item.status === "seen_by_provider" ||
      item.status === "approved_by_admin",
  );
  const historyCareRequests = careRequests.filter(
    (item) =>
      item.status !== "sent_to_provider" &&
      item.status !== "seen_by_provider" &&
      item.status !== "approved_by_admin",
  );

  const activeReferrals = referrals.filter((item) => item.status === "pending_provider_response");
  const historyReferrals = referrals.filter((item) => item.status !== "pending_provider_response");

  return (
    <div className="portal-shell">
      <PortalHeader
        title="Provider Dashboard"
        description="Manage your organization verification profile and respond to consented family care referrals."
        onBack={onBack ?? (() => {})}
        actions={
          <div className="portal-header-actions">
            <LiveStatusBadge status={liveStatus} lastUpdated={lastUpdated} />
            {headerMeta}
            {userName ? (
              <span className="portal-user-pill">
                Signed in as <strong>{userName}</strong>
              </span>
            ) : null}
            <button type="button" className="portal-secondary-button" onClick={onRefresh} disabled={loading}>
              {loading ? "Refreshing…" : "Refresh"}
            </button>
            {onLogout ? (
              <button type="button" className="portal-secondary-button" onClick={onLogout}>
                Sign out
              </button>
            ) : null}
          </div>
        }
      />

      <main className="portal-main">
        {publicDemo ? (
          <div className="portal-demo-banner" role="status">
            <strong>Simulated data:</strong> Evaluation mode is active (`PUBLIC_DEMO_MODE=true`). Non-evaluation environments show live provider records only.
          </div>
        ) : null}

        {toast ? (
          <div className="portal-toast-banner" role="status">
            <span>{toast}</span>
            {onDismissToast ? (
              <button type="button" className="portal-secondary-button" onClick={onDismissToast}>
                Dismiss
              </button>
            ) : null}
          </div>
        ) : null}

        {notice ? (
          <p className="portal-success" role="status">
            {notice}
          </p>
        ) : null}

        {error ? (
          <div className="portal-error-banner" role="alert">
            <span>{error}</span>
            <button type="button" className="portal-secondary-button" onClick={onRefresh}>
              Retry
            </button>
          </div>
        ) : null}

        <section className="portal-card">
          <div className="portal-section-header">
            <div>
              <h2>Verification Status</h2>
              <p className="portal-muted">
                Live status updates automatically as soon as an administrator reviews your organization.
              </p>
            </div>
            {latestApplication && !pending ? (
              <button type="button" className="portal-secondary-button" onClick={onToggleForm}>
                {showForm ? "Hide organization form" : rejected ? "Submit revised application" : "Submit updated details"}
              </button>
            ) : null}
          </div>

          {loading && applications.length === 0 ? (
            <div className="portal-skeleton-card" aria-busy="true" />
          ) : !latestApplication ? (
            <div className="portal-status-summary">
              <p className="portal-empty-state">
                No provider application submitted yet. Complete your organization profile below to request verification.
              </p>
            </div>
          ) : (
            <div className="portal-application-list">
              <article className="portal-application-row">
                <div>
                  <strong>{latestApplication.organization_name}</strong>
                  <span>
                    License {latestApplication.license_number} ({latestApplication.license_authority}) · Submitted{" "}
                    {new Date(latestApplication.created_at).toLocaleDateString()}
                  </span>
                  {latestApplication.reviewed_at ? (
                    <span className="portal-cell-sub">
                      Reviewed {new Date(latestApplication.reviewed_at).toLocaleString()}
                    </span>
                  ) : null}
                </div>
                <span className={`status-tag status-${latestApplication.status}`}>
                  {latestApplication.status === "pending_review"
                    ? "Pending review"
                    : latestApplication.status === "approved"
                      ? "Approved"
                      : "Rejected"}
                </span>
                {latestApplication.rejection_reason || latestApplication.review_notes ? (
                  <p className="portal-review-note">
                    {latestApplication.rejection_reason ?? latestApplication.review_notes}
                  </p>
                ) : pending ? (
                  <p className="portal-muted">
                    Your application is in the administrator review queue. This page updates live once reviewed.
                  </p>
                ) : null}
              </article>
            </div>
          )}
        </section>

        {showForm ? (
          <section className="portal-card">
            <h2>Organization Profile & Registration</h2>
            <p className="portal-muted">
              Enter your care agency details, regulatory registration, service area, and monthly fee bands.
            </p>
            {formContent}
          </section>
        ) : null}

        {approved ? (
          <section className="portal-card">
            <div className="portal-section-header">
              <div>
                <h2>Care Requests Queue ({activeCareRequests.length})</h2>
                <p className="portal-muted">
                  Administrator-approved care requests assigned to your agency. Mark seen or respond cleanly.
                </p>
              </div>
            </div>

            {activeCareRequests.length === 0 ? (
              <p className="portal-empty-state">No approved care requests awaiting response right now.</p>
            ) : (
              <div className="portal-application-list">
                {activeCareRequests.map((req) => {
                  const isResponding = respondingRequestId === req.id;
                  const code = req.request_code ?? req.tracking_code ?? req.id.slice(0, 8);
                  return (
                    <article className="portal-application-row portal-referral-card" key={req.id}>
                      <div className="portal-referral-head">
                        <div>
                          <strong>
                            {req.patient_name ?? "Patient"} · <code>{code}</code>
                          </strong>
                          <span>
                            Dates: {req.care_start_date ?? "Flexible"}
                            {req.care_end_date ? ` – ${req.care_end_date}` : ""}
                          </span>
                        </div>
                        <span className={`status-tag status-${req.status}`}>
                          {formatRequestStatusLabel(req.status)}
                        </span>
                      </div>
                      <p className="portal-cell-sub">
                        Contact: {req.patient_phone ?? "—"}
                        {req.patient_email ? ` · ${req.patient_email}` : ""} · Submitted{" "}
                        {new Date(req.submitted_at).toLocaleString()}
                      </p>
                      {req.care_summary ? <p>{req.care_summary}</p> : null}
                      <RequestTimeline currentStatus={req.status} events={req.events} />
                      {onRequestNoteChange ? (
                        <label>
                          Response note (optional)
                          <textarea
                            rows={2}
                            placeholder="Share shift confirmation, coordinator window, or reason if declining…"
                            value={requestNotes[req.id] ?? ""}
                            onChange={(event) => onRequestNoteChange(req.id, event.target.value)}
                          />
                        </label>
                      ) : null}
                      <div className="portal-table-actions">
                        {(req.status === "sent_to_provider" ||
                          req.status === "approved_by_admin" ||
                          req.status === "submitted_to_provider") &&
                        onMarkRequestSeen ? (
                          <button
                            type="button"
                            className="portal-secondary-button"
                            disabled={isResponding}
                            onClick={() => onMarkRequestSeen(req.id)}
                          >
                            Mark seen
                          </button>
                        ) : null}
                        {onRespondRequest ? (
                          <>
                            <button
                              type="button"
                              className="portal-primary"
                              disabled={isResponding}
                              onClick={() => onRespondRequest(req.id, "accept")}
                            >
                              {isResponding ? "Saving…" : "Accept request"}
                            </button>
                            <button
                              type="button"
                              className="portal-danger"
                              disabled={isResponding}
                              onClick={() => onRespondRequest(req.id, "reject")}
                            >
                              {isResponding ? "Saving…" : "Decline request"}
                            </button>
                          </>
                        ) : null}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}

            {historyCareRequests.length > 0 ? (
              <div className="portal-history-block">
                <h3>Care Request Response History ({historyCareRequests.length})</h3>
                <div className="portal-application-list">
                  {historyCareRequests.map((req) => (
                    <article className="portal-application-row" key={req.id}>
                      <div>
                        <strong>
                          {req.patient_name ?? "Patient"} ·{" "}
                          <code>{req.request_code ?? req.tracking_code ?? req.id.slice(0, 8)}</code>
                        </strong>
                        <span>
                          {req.care_start_date ?? "—"} · Updated{" "}
                          {new Date(req.updated_at).toLocaleString()}
                        </span>
                      </div>
                      <span className={`status-tag status-${req.status}`}>
                        {formatRequestStatusLabel(req.status)}
                      </span>
                    </article>
                  ))}
                </div>
              </div>
            ) : null}
          </section>
        ) : null}

        {approved ? (
          <section className="portal-card">
            <div className="portal-section-header">
              <div>
                <h2>Incoming Referrals ({activeReferrals.length})</h2>
                <p className="portal-muted">Respond to consented family requests matched to your agency.</p>
              </div>
            </div>

            {activeReferrals.length === 0 ? (
              <p className="portal-empty-state">No pending referrals awaiting your response right now.</p>
            ) : (
              <div className="portal-application-list">
                {activeReferrals.map((referral) => {
                  const isResponding = respondingId === referral.referral_id;
                  return (
                    <article className="portal-application-row portal-referral-card" key={referral.referral_id}>
                      <div className="portal-referral-head">
                        <div>
                          <strong>
                            {referral.family.name ?? "Care request"} ·{" "}
                            <code>{referral.tracking_code ?? referral.referral_id.slice(0, 8)}</code>
                          </strong>
                          <span>
                            {referral.care_summary.city ?? "Location verified"} (
                            {referral.care_summary.postal_code ?? "—"}) ·{" "}
                            {referral.care_summary.care_types.join(", ") || "Elder care"}
                          </span>
                        </div>
                        <span className={`status-tag status-${referral.status}`}>
                          {referral.status.replaceAll("_", " ")}
                        </span>
                      </div>
                      <p className="portal-cell-sub">
                        Contact: {referral.family.phone ?? "—"}
                        {referral.family.email ? ` · ${referral.family.email}` : ""} · Submitted{" "}
                        {new Date(referral.submitted_at).toLocaleString()}
                      </p>
                      <label>
                        Response note to family / care team
                        <textarea
                          rows={2}
                          placeholder="Share intake availability, call window, or reason if declining…"
                          value={referralNotes[referral.referral_id] ?? ""}
                          onChange={(event) =>
                            onReferralNoteChange(referral.referral_id, event.target.value)
                          }
                        />
                      </label>
                      <div className="portal-table-actions">
                        <button
                          type="button"
                          className="portal-primary"
                          disabled={isResponding}
                          onClick={() => onRespondReferral(referral.referral_id, "accept")}
                        >
                          {isResponding ? "Saving…" : "Accept referral"}
                        </button>
                        <button
                          type="button"
                          className="portal-danger"
                          disabled={isResponding}
                          onClick={() => onRespondReferral(referral.referral_id, "reject")}
                        >
                          {isResponding ? "Saving…" : "Reject referral"}
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}

            {historyReferrals.length > 0 ? (
              <div className="portal-history-block">
                <h3>Referral Response History ({historyReferrals.length})</h3>
                <div className="portal-application-list">
                  {historyReferrals.map((referral) => (
                    <article className="portal-application-row" key={referral.referral_id}>
                      <div>
                        <strong>
                          {referral.family.name ?? "Care request"} ·{" "}
                          <code>{referral.tracking_code ?? referral.referral_id.slice(0, 8)}</code>
                        </strong>
                        <span>
                          {referral.care_summary.city ?? "—"} · Responded{" "}
                          {referral.responded_at
                            ? new Date(referral.responded_at).toLocaleString()
                            : new Date(referral.updated_at).toLocaleString()}
                        </span>
                      </div>
                      <span className={`status-tag status-${referral.status}`}>
                        {referral.status.replaceAll("_", " ")}
                      </span>
                      {referral.response ? <p>{referral.response}</p> : null}
                    </article>
                  ))}
                </div>
              </div>
            ) : null}
          </section>
        ) : null}

        <section className="portal-card">
          <div className="portal-section-header">
            <h2>Notifications ({unreadNotifications} unread)</h2>
          </div>
          {notifications.length === 0 ? (
            <p className="portal-empty-state">No notifications yet.</p>
          ) : (
            <div className="portal-application-list">
              {notifications.map((item) => (
                <article
                  key={item.id}
                  className={`portal-application-row ${item.read_at ? "read" : "unread"}`}
                >
                  <div>
                    <strong>{item.title}</strong>
                    <span>{item.body}</span>
                    <span className="portal-cell-sub">{new Date(item.created_at).toLocaleString()}</span>
                  </div>
                  {!item.read_at ? (
                    <button
                      type="button"
                      className="portal-secondary-button"
                      onClick={() => onMarkRead(item.id)}
                    >
                      Mark read
                    </button>
                  ) : (
                    <span className="status-tag">Read</span>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

export function ProviderDashboardPage({ onBack }: { onBack: () => void }) {
  const auth = useAuthSession();
  const publicDemo = isPublicDemoMode();
  const hasProviderRole = auth.roles.includes("provider_applicant") || auth.roles.includes("provider");
  const isAuthorized = auth.authenticated && hasProviderRole;

  const [form, setForm] = useState(initialForm);
  const [supports, setSupports] = useState<Record<string, boolean>>(
    Object.fromEntries(Object.keys(supportOptions).map((key) => [key, false])),
  );
  const [applications, setApplications] = useState<ProviderApplication[]>([]);
  const [referrals, setReferrals] = useState<ProviderReferralItem[]>([]);
  const [careRequests, setCareRequests] = useState<CareRequestDetail[]>([]);
  const [notifications, setNotifications] = useState<InAppNotification[]>([]);
  const [unreadNotifications, setUnreadNotifications] = useState(0);
  const [referralNotes, setReferralNotes] = useState<Record<string, string>>({});
  const [requestNotes, setRequestNotes] = useState<Record<string, string>>({});
  const [showFormOverride, setShowFormOverride] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [respondingId, setRespondingId] = useState<string | null>(null);
  const [respondingRequestId, setRespondingRequestId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const hasApprovedRoleRef = useRef(auth.roles.includes("provider"));
  hasApprovedRoleRef.current = auth.roles.includes("provider");

  const loadProviderData = useCallback(
    async (options: { silent?: boolean } = {}) => {
      const silent = options.silent ?? false;
      if (!silent) {
        setLoading(true);
        setError(null);
      }
      try {
        const [items, notifResult] = await Promise.all([
          getMyProviderApplications(auth.getAccessToken),
          getNotifications(auth.getAccessToken),
        ]);
        setApplications(items);
        setNotifications(notifResult.items);
        setUnreadNotifications(notifResult.unread_count);
        const isApproved =
          hasApprovedRoleRef.current || items.some((app) => app.status === "approved");
        if (isApproved) {
          const [refList, reqList] = await Promise.all([
            getProviderReferrals(auth.getAccessToken),
            getProviderRequests(auth.getAccessToken),
          ]);
          setReferrals(refList);
          setCareRequests(reqList);
        } else {
          setReferrals([]);
          setCareRequests([]);
        }
        if (silent) {
          setError(null);
        }
      } catch (cause) {
        if (!silent) {
          setError(cause instanceof Error ? cause.message : "Unable to load provider dashboard");
        }
      } finally {
        if (!silent) {
          setLoading(false);
        }
      }
    },
    [auth.getAccessToken],
  );

  useEffect(() => {
    if (!isAuthorized) {
      return;
    }
    void loadProviderData();
  }, [isAuthorized, loadProviderData]);

  const { liveStatus, lastUpdated, markUpdated } = useLiveEvents({
    enabled: isAuthorized,
    getAccessToken: auth.getAccessToken,
    onPoll: () => loadProviderData({ silent: true }),
    onEvent: (event) => {
      if (event.type === "application_decided") {
        const appId = typeof event.data.application_id === "string" ? event.data.application_id : null;
        const rawStatus = typeof event.data.status === "string" ? event.data.status : null;
        const providerId = typeof event.data.provider_id === "string" ? event.data.provider_id : null;
        const reviewedAt =
          typeof event.data.reviewed_at === "string"
            ? event.data.reviewed_at
            : new Date().toISOString();
        const rejectionReason =
          typeof event.data.rejection_reason === "string" ? event.data.rejection_reason : null;
        const reviewNotes =
          typeof event.data.review_notes === "string" ? event.data.review_notes : rejectionReason;
        if (rawStatus) {
          setApplications((current) =>
            current.map((item) =>
              item.id === appId || (!appId && item.status === "pending_review")
                ? {
                    ...item,
                    status: rawStatus,
                    provider_id: providerId ?? item.provider_id,
                    reviewed_at: reviewedAt,
                    rejection_reason:
                      rawStatus === "rejected"
                        ? (rejectionReason ?? item.rejection_reason)
                        : null,
                    review_notes: reviewNotes ?? item.review_notes,
                  }
                : item,
            ),
          );
          if (rawStatus === "approved") {
            hasApprovedRoleRef.current = true;
          }
        }
        const nextStatus = String(rawStatus ?? "updated").replaceAll("_", " ");
        setToast(`Your organization verification was updated: ${nextStatus}.`);
        void auth.refreshSession();
      } else if (event.type === "new_referral" || event.type === "referral_created") {
        setToast("A new care referral was assigned to your agency.");
      } else if (event.type === "request_admin_decided") {
        setToast("An administrator sent a verified care request to your queue.");
      } else if (event.type === "request_withdrawn") {
        setToast("A family withdrew a pending care request.");
      }
      void loadProviderData({ silent: true });
    },
  });

  function updateField(name: keyof typeof initialForm, value: string) {
    setForm((current) => ({ ...current, [name]: value }));
  }

  async function handleSubmitApplication(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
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
      setShowFormOverride(false);
      setNotice("Application submitted. Status is Pending review.");
      await loadProviderData();
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to submit provider application");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRespondReferral(referralId: string, decision: "accept" | "reject") {
    const note = (referralNotes[referralId] ?? "").trim();
    const previous = referrals;
    setRespondingId(referralId);
    setError(null);
    setReferrals((current) =>
      current.map((item) =>
        item.referral_id === referralId
          ? {
              ...item,
              status: decision === "accept" ? "provider_accepted" : "provider_declined",
              response: note || item.response,
            }
          : item,
      ),
    );
    try {
      await respondToProviderReferral(referralId, decision, note, auth.getAccessToken);
      setToast(decision === "accept" ? "Referral accepted." : "Referral declined.");
      await loadProviderData();
      markUpdated();
    } catch (cause) {
      setReferrals(previous);
      setError(cause instanceof Error ? cause.message : "Unable to update referral");
    } finally {
      setRespondingId(null);
    }
  }

  async function handleMarkRequestSeen(requestId: string) {
    setRespondingRequestId(requestId);
    setError(null);
    try {
      await markProviderRequestSeen(requestId, auth.getAccessToken);
      await loadProviderData({ silent: true });
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to mark request seen");
    } finally {
      setRespondingRequestId(null);
    }
  }

  async function handleRespondRequest(requestId: string, decision: "accept" | "reject") {
    const note = (requestNotes[requestId] ?? "").trim();
    const previous = careRequests;
    setRespondingRequestId(requestId);
    setError(null);
    setCareRequests((curr) =>
      curr.map((item) =>
        item.id === requestId
          ? {
              ...item,
              status: decision === "accept" ? "accepted_by_provider" : "rejected_by_provider",
            }
          : item,
      ),
    );
    try {
      await respondToProviderRequest(requestId, decision, note, auth.getAccessToken);
      setToast(
        decision === "accept" ? "Care request accepted." : "Care request declined.",
      );
      await loadProviderData();
      markUpdated();
    } catch (cause) {
      setCareRequests(previous);
      setError(cause instanceof Error ? cause.message : "Unable to respond to care request");
    } finally {
      setRespondingRequestId(null);
    }
  }

  async function handleMarkRead(notificationId: string) {
    try {
      await markNotificationRead(notificationId, auth.getAccessToken);
      await loadProviderData();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to mark notification read");
    }
  }

  if (auth.accountLoading || !auth.authenticated) {
    return (
      <div className="portal-shell">
        <PortalHeader title="Provider Dashboard" description="Organization onboarding and referral responses." onBack={onBack} />
        <main className="portal-main">
          {auth.accountLoading ? (
            <section className="portal-card">
              <p>Loading provider account…</p>
            </section>
          ) : (
            <SignInPrompt
              title="Sign in to access your Provider Dashboard"
              body="Sign in with your provider account or create a new provider account to register your organization."
            />
          )}
        </main>
      </div>
    );
  }

  if (!hasProviderRole) {
    return (
      <div className="portal-shell">
        <PortalHeader title="Provider Dashboard" description="Provider access required." onBack={onBack} />
        <main className="portal-main">
          <NoAccessPrompt title="Provider role required" role="provider" onBack={onBack} />
        </main>
      </div>
    );
  }

  const shouldShowForm = showFormOverride ?? applications.length === 0;
  const hasPendingApplication = applications.some((item) => item.status === "pending_review");

  const formElement = (
    <form className="portal-grid-form" onSubmit={(event) => void handleSubmitApplication(event)}>
      <label>
        Organization legal or DBA name
        <input
          required
          minLength={2}
          maxLength={255}
          value={form.organization}
          onChange={(event) => updateField("organization", event.target.value)}
        />
      </label>
      <label>
        Primary contact name
        <input
          required
          minLength={2}
          maxLength={255}
          value={form.contactName}
          onChange={(event) => updateField("contactName", event.target.value)}
        />
      </label>
      <label>
        Work email
        <input
          required
          type="email"
          value={form.email}
          onChange={(event) => updateField("email", event.target.value)}
        />
      </label>
      <label>
        Indian mobile number
        <input
          required
          type="tel"
          inputMode="tel"
          placeholder="+91 98765 43210"
          value={form.phone}
          onChange={(event) => updateField("phone", event.target.value)}
        />
      </label>
      <label>
        Website (optional)
        <input
          type="url"
          placeholder="https://"
          value={form.website}
          onChange={(event) => updateField("website", event.target.value)}
        />
      </label>
      <label>
        License / registration number
        <input
          required
          value={form.licenseNumber}
          onChange={(event) => updateField("licenseNumber", event.target.value)}
        />
      </label>
      <label>
        Issuing authority
        <input
          required
          value={form.licenseAuthority}
          onChange={(event) => updateField("licenseAuthority", event.target.value)}
        />
      </label>
      <label>
        Care category
        <select
          value={form.providerType}
          onChange={(event) => updateField("providerType", event.target.value)}
        >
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
        <select
          value={form.availability}
          onChange={(event) => updateField("availability", event.target.value)}
        >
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
        <input
          required
          inputMode="numeric"
          pattern="[1-9][0-9]{5}"
          maxLength={6}
          value={form.postalCode}
          onChange={(event) => updateField("postalCode", event.target.value)}
        />
      </label>
      <label>
        Service radius (km)
        <input
          required
          type="number"
          min="1"
          max="250"
          value={form.radius}
          onChange={(event) => updateField("radius", event.target.value)}
        />
      </label>
      <label>
        Monthly minimum (₹)
        <input
          required
          type="number"
          min="0"
          value={form.monthlyMin}
          onChange={(event) => updateField("monthlyMin", event.target.value)}
        />
      </label>
      <label>
        Monthly maximum (₹)
        <input
          required
          type="number"
          min="0"
          value={form.monthlyMax}
          onChange={(event) => updateField("monthlyMax", event.target.value)}
        />
      </label>
      <label>
        Care specialties (comma separated)
        <input
          placeholder="post-stroke recovery, dementia support"
          value={form.careLevels}
          onChange={(event) => updateField("careLevels", event.target.value)}
        />
      </label>
      <fieldset className="portal-supports portal-wide">
        <legend>Capabilities your organization provides</legend>
        {Object.entries(supportOptions).map(([key, label]) => (
          <label key={key}>
            <input
              type="checkbox"
              checked={supports[key] ?? false}
              onChange={(event) =>
                setSupports((current) => ({ ...current, [key]: event.target.checked }))
              }
            />
            {label}
          </label>
        ))}
      </fieldset>
      <label>
        Languages supported (comma separated)
        <input
          required
          placeholder="Marathi, Hindi, English"
          value={form.languages}
          onChange={(event) => updateField("languages", event.target.value)}
        />
      </label>
      <label>
        Payment options (comma separated)
        <input
          placeholder="monthly, insurance"
          value={form.paymentOptions}
          onChange={(event) => updateField("paymentOptions", event.target.value)}
        />
      </label>
      <label>
        Amenities (comma separated)
        <input
          placeholder="accessible bathroom, lift"
          value={form.amenities}
          onChange={(event) => updateField("amenities", event.target.value)}
        />
      </label>
      <label className="portal-wide">
        Additional service details (no patient information)
        <textarea
          rows={4}
          maxLength={2000}
          value={form.notes}
          onChange={(event) => updateField("notes", event.target.value)}
        />
      </label>
      <div className="portal-wide portal-form-actions">
        <button className="portal-primary" disabled={submitting || hasPendingApplication} type="submit">
          {submitting
            ? "Submitting…"
            : hasPendingApplication
              ? "Application under review"
              : "Submit for verification"}
        </button>
        <span>Your listing stays unpublished until an administrator approves it.</span>
      </div>
    </form>
  );

  return (
    <ProviderDashboardView
      onBack={onBack}
      userName={auth.userName ?? "Provider"}
      onLogout={() => void auth.logout()}
      applications={applications}
      referrals={referrals}
      notifications={notifications}
      unreadNotifications={unreadNotifications}
      referralNotes={referralNotes}
      onReferralNoteChange={(referralId, note) =>
        setReferralNotes((current) => ({ ...current, [referralId]: note }))
      }
      onRespondReferral={(referralId, decision) => void handleRespondReferral(referralId, decision)}
      onMarkRead={(notificationId) => void handleMarkRead(notificationId)}
      onRefresh={() => {
        void loadProviderData();
        markUpdated();
      }}
      respondingId={respondingId}
      showForm={shouldShowForm}
      onToggleForm={() => {
        const nextOpen = !(showFormOverride ?? shouldShowForm);
        if (nextOpen && applications[0] && !form.organization) {
          const latest = applications[0];
          setForm({
            organization: latest.organization_name ?? "",
            contactName: latest.contact_name ?? "",
            email: latest.contact_email ?? "",
            phone: latest.contact_phone ?? "",
            website: latest.website ?? "",
            licenseNumber: latest.license_number ?? "",
            licenseAuthority: latest.license_authority ?? "",
            providerType: latest.profile?.provider_type ?? "home_care",
            availability: latest.profile?.availability?.status ?? "accepting_referrals",
            street: latest.profile?.address?.street ?? "",
            city: latest.profile?.address?.city ?? "",
            state: latest.profile?.address?.state ?? "",
            postalCode: latest.profile?.address?.postal_code ?? "",
            radius: String(latest.profile?.service_area_km ?? 15),
            careLevels: (latest.profile?.care_levels ?? []).join(", "),
            monthlyMin: String(latest.profile?.pricing?.monthly_min ?? ""),
            monthlyMax: String(latest.profile?.pricing?.monthly_max ?? ""),
            paymentOptions: (latest.profile?.payment_options ?? []).join(", "),
            languages: (latest.profile?.languages ?? []).join(", "),
            amenities: (latest.profile?.amenities ?? []).join(", "),
            notes: latest.profile?.notes ?? "",
          });
          if (latest.profile?.supports) {
            setSupports((curr) => ({ ...curr, ...latest.profile.supports }));
          }
        }
        setShowFormOverride(nextOpen);
      }}
      formContent={formElement}
      loading={loading}
      error={error}
      notice={notice}
      toast={toast}
      onDismissToast={() => setToast(null)}
      liveStatus={liveStatus}
      lastUpdated={lastUpdated}
      publicDemo={publicDemo}
      careRequests={careRequests}
      requestNotes={requestNotes}
      onRequestNoteChange={(requestId, note) =>
        setRequestNotes((curr) => ({ ...curr, [requestId]: note }))
      }
      onMarkRequestSeen={(requestId) => void handleMarkRequestSeen(requestId)}
      onRespondRequest={(requestId, decision) => void handleRespondRequest(requestId, decision)}
      respondingRequestId={respondingRequestId}
      headerMeta={<NotificationBell />}
    />
  );
}

export default ProviderDashboardPage;
