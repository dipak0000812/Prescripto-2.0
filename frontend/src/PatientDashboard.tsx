import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  cancelWaitlistEntry,
  fetchPatientProfile,
  formatRequestStatusLabel,
  getMyCareRequests,
  getMyComplaints,
  getMyWaitlist,
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  raiseCareRequestComplaint,
  updatePatientProfile,
  withdrawCareRequest,
  type CareRequestDetail,
  type ComplaintDetail,
  type InAppNotification,
  type PatientProfileData,
  type WaitlistItem,
} from "./api";
import { useAuthSession } from "./authContext";
import { isPublicDemoMode } from "./demoMode";
import NotificationBell from "./NotificationBell";
import { LiveStatusBadge, NoAccessPrompt, PortalHeader, SignInPrompt } from "./PortalPages";
import RequestTimeline from "./RequestTimeline";
import { isPatientIdentity } from "./routing";
import { useLiveEvents, type LiveConnectionState } from "./useLiveEvents";
import "./PortalPages.css";

export type PatientProfileFormState = {
  patient_name: string;
  phone: string;
  city: string;
  state?: string;
  postal_code: string;
  care_recipient_age: string;
  relationship: string;
  medical_notes: string;
};

const emptyProfileForm: PatientProfileFormState = {
  patient_name: "",
  phone: "",
  city: "",
  state: "",
  postal_code: "",
  care_recipient_age: "",
  relationship: "",
  medical_notes: "",
};

function profileToForm(profile: PatientProfileData, fallbackName?: string | null): PatientProfileFormState {
  const name =
    typeof profile.display_name === "string" && profile.display_name.trim()
      ? profile.display_name
      : typeof profile.patient_name === "string" && profile.patient_name.trim()
        ? profile.patient_name
        : fallbackName ?? "";
  const rel =
    typeof profile.relationship_to_recipient === "string"
      ? profile.relationship_to_recipient
      : typeof profile.relationship === "string"
        ? profile.relationship
        : "";
  return {
    patient_name: name,
    phone: typeof profile.phone === "string" ? profile.phone : "",
    city: typeof profile.city === "string" ? profile.city : "",
    state: typeof profile.state === "string" ? profile.state : "",
    postal_code: typeof profile.postal_code === "string" ? profile.postal_code : "",
    care_recipient_age:
      profile.care_recipient_age !== undefined && profile.care_recipient_age !== null
        ? String(profile.care_recipient_age)
        : "",
    relationship: rel,
    medical_notes: typeof profile.medical_notes === "string" ? profile.medical_notes : "",
  };
}

export type PatientDashboardViewProps = {
  onBack: () => void;
  onBrowseProviders: () => void;
  onOpenProviderProfile: (providerId: string) => void;
  onTrackCode: (code: string) => void;
  userName?: string | null;
  onLogout?: () => void;
  liveStatus: LiveConnectionState;
  lastUpdated: string | null;
  loading: boolean;
  error: string | null;
  notice: string | null;
  toast?: string | null;
  onDismissToast?: () => void;
  publicDemo: boolean;
  requests: CareRequestDetail[];
  complaints: ComplaintDetail[];
  waitlists: WaitlistItem[];
  notifications: InAppNotification[];
  unreadNotifications: number;
  profileForm: PatientProfileFormState;
  onProfileChange: (field: keyof PatientProfileFormState, value: string) => void;
  onSaveProfile: (event: FormEvent<HTMLFormElement>) => void;
  savingProfile: boolean;
  onRefresh: () => void;
  onCopyCode: (code: string) => void;
  copiedCode: string | null;
  onWithdrawRequest: (requestId: string) => void;
  onOpenComplaintModal: (request: CareRequestDetail) => void;
  onCancelWaitlist: (waitlistId: string) => void;
  onMarkNotificationRead: (notificationId: string) => void;
  onMarkAllNotificationsRead: () => void;
  headerMeta?: React.ReactNode;
};

export function PatientDashboardView({
  onBack,
  onBrowseProviders,
  onOpenProviderProfile,
  onTrackCode,
  userName,
  onLogout,
  liveStatus,
  lastUpdated,
  loading,
  error,
  notice,
  toast,
  onDismissToast,
  publicDemo,
  requests,
  complaints,
  waitlists,
  notifications,
  unreadNotifications,
  profileForm,
  onProfileChange,
  onSaveProfile,
  savingProfile,
  onRefresh,
  onCopyCode,
  copiedCode,
  onWithdrawRequest,
  onOpenComplaintModal,
  onCancelWaitlist,
  onMarkNotificationRead,
  onMarkAllNotificationsRead,
  headerMeta,
}: PatientDashboardViewProps) {
  return (
    <div className="portal-shell">
      <PortalHeader
        title="My Care Dashboard"
        description="Track care requests live, manage your patient profile, monitor waitlist openings, and contact coordinators."
        onBack={onBack}
        actions={
          <div className="portal-header-actions">
            <LiveStatusBadge status={liveStatus} lastUpdated={lastUpdated} />
            {headerMeta}
            {userName ? (
              <span className="portal-user-pill">
                Signed in as <strong>{userName}</strong>
              </span>
            ) : null}
            <button type="button" className="portal-primary" onClick={onBrowseProviders}>
              Find Care Providers
            </button>
            <button
              type="button"
              className="portal-secondary-button"
              onClick={onRefresh}
              disabled={loading}
            >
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

      <main className="portal-main portal-content">
        {publicDemo ? (
          <div className="portal-demo-banner" role="status">
            <strong>Simulated data:</strong> Evaluation mode is active (`PUBLIC_DEMO_MODE=true`). Non-evaluation environments show live requests only.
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
              <h2>My Care Requests ({requests.length})</h2>
              <p className="portal-muted">
                Every request keeps a permanent ID and live coordinator timeline.
              </p>
            </div>
            <button type="button" className="portal-secondary-button" onClick={onBrowseProviders}>
              + New Care Request
            </button>
          </div>

          {loading && requests.length === 0 ? (
            <div className="portal-skeleton-list" aria-busy="true">
              <div className="portal-skeleton-row" />
              <div className="portal-skeleton-row" />
            </div>
          ) : requests.length === 0 ? (
            <p className="portal-empty-state">
              No care requests yet. Browse verified providers or run the care assistant to request support.
            </p>
          ) : (
            <div className="portal-application-list">
              {requests.map((req) => {
                const code = req.request_code ?? req.tracking_code ?? req.id;
                return (
                  <article className="portal-application-row portal-referral-card" key={req.id}>
                    <div className="portal-referral-head">
                      <div>
                        <div className="portal-actions">
                          <strong>{req.provider_name ?? req.provider_id}</strong>
                          <code>{code}</code>
                          <button
                            type="button"
                            className="portal-secondary-button"
                            onClick={() => onCopyCode(code)}
                          >
                            {copiedCode === code ? "Copied" : "Copy ID"}
                          </button>
                        </div>
                        <div className="portal-cell-sub">
                          Dates: {req.care_start_date ?? "Flexible"}
                          {req.care_end_date ? ` – ${req.care_end_date}` : ""} · Submitted{" "}
                          {new Date(req.submitted_at).toLocaleString()}
                        </div>
                      </div>
                      <span className={`status-tag status-${req.status}`}>
                        {formatRequestStatusLabel(req.status)}
                      </span>
                    </div>

                    {req.care_summary ? <p>{req.care_summary}</p> : null}
                    {req.availability_warning ? (
                      <p className="portal-review-note">{req.availability_warning}</p>
                    ) : null}
                    {req.admin_decision_reason ? (
                      <p className="portal-cell-sub">Coordinator note: {req.admin_decision_reason}</p>
                    ) : null}

                    <RequestTimeline currentStatus={req.status} events={req.events} />

                    <div className="portal-actions" style={{ marginTop: "10px" }}>
                      <button
                        type="button"
                        className="portal-secondary-button"
                        onClick={() => onOpenProviderProfile(req.provider_id)}
                      >
                        View provider profile
                      </button>
                      <button
                        type="button"
                        className="portal-secondary-button"
                        onClick={() => onTrackCode(code)}
                      >
                        Public tracking view
                      </button>
                      {req.can_withdraw ? (
                        <button
                          type="button"
                          className="portal-secondary-button"
                          onClick={() => onWithdrawRequest(req.id)}
                        >
                          Withdraw request
                        </button>
                      ) : null}
                      {req.can_complain ? (
                        <button
                          type="button"
                          className="portal-danger"
                          onClick={() => onOpenComplaintModal(req)}
                        >
                          Raise emergency complaint
                        </button>
                      ) : null}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>

        <section className="portal-two-col">
          <section className="portal-card">
            <h2>My Patient Profile</h2>
            <p className="portal-muted">
              Update your saved contact and elder-care preferences used for booking requests.
            </p>
            <form className="portal-form" onSubmit={onSaveProfile}>
              <label>
                Patient / contact name
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={150}
                  value={profileForm.patient_name}
                  onChange={(event) => onProfileChange("patient_name", event.target.value)}
                />
              </label>
              <label>
                Phone number (10-digit India mobile)
                <input
                  type="tel"
                  placeholder="+91 98220 01122"
                  value={profileForm.phone}
                  onChange={(event) => onProfileChange("phone", event.target.value)}
                />
              </label>
              <label>
                City
                <input
                  type="text"
                  value={profileForm.city}
                  onChange={(event) => onProfileChange("city", event.target.value)}
                />
              </label>
              <label>
                State
                <input
                  type="text"
                  value={profileForm.state ?? ""}
                  onChange={(event) => onProfileChange("state", event.target.value)}
                />
              </label>
              <label>
                Postal / PIN code (6 digits)
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  placeholder="411004"
                  value={profileForm.postal_code}
                  onChange={(event) => onProfileChange("postal_code", event.target.value)}
                />
              </label>
              <label>
                Care recipient age
                <input
                  type="number"
                  min={1}
                  max={120}
                  value={profileForm.care_recipient_age}
                  onChange={(event) => onProfileChange("care_recipient_age", event.target.value)}
                />
              </label>
              <label>
                Your relationship
                <input
                  type="text"
                  placeholder="Son, daughter, spouse…"
                  value={profileForm.relationship}
                  onChange={(event) => onProfileChange("relationship", event.target.value)}
                />
              </label>
              <label className="portal-wide">
                Care notes & medical context
                <textarea
                  rows={3}
                  value={profileForm.medical_notes}
                  onChange={(event) => onProfileChange("medical_notes", event.target.value)}
                />
              </label>
              <div className="portal-wide">
                <button type="submit" className="portal-primary" disabled={savingProfile}>
                  {savingProfile ? "Saving…" : "Save profile"}
                </button>
              </div>
            </form>
          </section>

          <section className="portal-card">
            <h2>Waitlist & Complaints</h2>
            <h3>Provider Waitlists ({waitlists.length})</h3>
            {waitlists.length === 0 ? (
              <p className="portal-empty-state">No waitlist entries.</p>
            ) : (
              <div className="portal-application-list" style={{ marginBottom: "18px" }}>
                {waitlists.map((wl) => (
                  <article className="portal-application-row" key={wl.id}>
                    <div>
                      <strong>{wl.provider_name ?? wl.provider_id}</strong>
                      <div className="portal-cell-sub">
                        {wl.care_start_date ?? "Flexible dates"}
                        {wl.care_end_date ? ` – ${wl.care_end_date}` : ""}
                      </div>
                    </div>
                    <div className="portal-actions">
                      <span
                        className={`status-tag ${wl.status === "notified" ? "status-accepted" : ""}`}
                      >
                        {wl.status === "notified" ? "Slot opened!" : wl.status}
                      </span>
                      <button
                        type="button"
                        className="portal-secondary-button"
                        onClick={() => onOpenProviderProfile(wl.provider_id)}
                      >
                        Open profile
                      </button>
                      {wl.status === "waiting" ? (
                        <button
                          type="button"
                          className="portal-secondary-button"
                          onClick={() => onCancelWaitlist(wl.id)}
                        >
                          Cancel
                        </button>
                      ) : null}
                    </div>
                  </article>
                ))}
              </div>
            )}

            <h3>Emergency Complaints ({complaints.length})</h3>
            {complaints.length === 0 ? (
              <p className="portal-empty-state">No complaints submitted.</p>
            ) : (
              <div className="portal-application-list">
                {complaints.map((c) => (
                  <article className="portal-application-row" key={c.id}>
                    <div>
                      <strong>{c.request_code ?? c.referral_id}</strong>
                      <p>{c.reason}</p>
                      {c.resolution_note ? (
                        <div className="portal-cell-sub">Resolution: {c.resolution_note}</div>
                      ) : null}
                      {c.reassigned_provider_name ? (
                        <div className="portal-cell-sub">
                          Reassigned to: {c.reassigned_provider_name}
                        </div>
                      ) : null}
                    </div>
                    <span className={`status-tag status-${c.status}`}>{c.status}</span>
                  </article>
                ))}
              </div>
            )}
          </section>
        </section>

        <section className="portal-card">
          <div className="portal-section-header">
            <h2>Notifications ({unreadNotifications} unread)</h2>
            {unreadNotifications > 0 ? (
              <button
                type="button"
                className="portal-secondary-button"
                onClick={onMarkAllNotificationsRead}
              >
                Mark all read
              </button>
            ) : null}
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
                    <div className="portal-cell-sub">
                      {new Date(item.created_at).toLocaleString()}
                    </div>
                  </div>
                  {!item.read_at ? (
                    <button
                      type="button"
                      className="portal-secondary-button"
                      onClick={() => onMarkNotificationRead(item.id)}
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

export function PatientDashboard({
  onBack,
  onBrowseProviders,
  onOpenProviderProfile,
  onTrackCode,
}: {
  onBack: () => void;
  onBrowseProviders: () => void;
  onOpenProviderProfile: (providerId: string) => void;
  onTrackCode: (code: string) => void;
}) {
  const auth = useAuthSession();
  const publicDemo = isPublicDemoMode();
  const hasPatientRole = isPatientIdentity({ roles: auth.roles, permissions: auth.permissions });
  const isAuthorized = auth.authenticated && hasPatientRole;

  const [requests, setRequests] = useState<CareRequestDetail[]>([]);
  const [complaints, setComplaints] = useState<ComplaintDetail[]>([]);
  const [waitlists, setWaitlists] = useState<WaitlistItem[]>([]);
  const [notifications, setNotifications] = useState<InAppNotification[]>([]);
  const [unreadNotifications, setUnreadNotifications] = useState(0);
  const [profileForm, setProfileForm] = useState<PatientProfileFormState>(emptyProfileForm);
  const [loading, setLoading] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [copiedCode, setCopiedCode] = useState<string | null>(null);
  const [complaintTarget, setComplaintTarget] = useState<CareRequestDetail | null>(null);
  const [complaintReason, setComplaintReason] = useState("");
  const [submittingComplaint, setSubmittingComplaint] = useState(false);

  const loadPatientData = useCallback(
    async (options: { silent?: boolean } = {}) => {
      const silent = options.silent ?? false;
      if (!silent) {
        setLoading(true);
        setError(null);
      }
      try {
        const [reqRows, complaintRows, waitlistRows, notifRes, profileData] = await Promise.all([
          getMyCareRequests(auth.getAccessToken),
          getMyComplaints(auth.getAccessToken),
          getMyWaitlist(auth.getAccessToken),
          getNotifications(auth.getAccessToken),
          fetchPatientProfile(auth.getAccessToken),
        ]);
        setRequests(reqRows);
        setComplaints(complaintRows);
        setWaitlists(waitlistRows);
        setNotifications(notifRes.items);
        setUnreadNotifications(notifRes.unread_count);
        if (!silent) {
          setProfileForm(profileToForm(profileData, auth.userName));
        } else {
          setError(null);
        }
      } catch (cause) {
        if (!silent) {
          setError(cause instanceof Error ? cause.message : "Unable to load patient dashboard");
        }
      } finally {
        if (!silent) {
          setLoading(false);
        }
      }
    },
    [auth.getAccessToken, auth.userName],
  );

  useEffect(() => {
    if (!isAuthorized) {
      return;
    }
    void loadPatientData();
  }, [isAuthorized, loadPatientData]);

  const { liveStatus, lastUpdated, markUpdated } = useLiveEvents({
    enabled: isAuthorized,
    getAccessToken: auth.getAccessToken,
    onPoll: () => loadPatientData({ silent: true }),
    onEvent: (event) => {
      if (event.type === "request_admin_decided") {
        setToast("An administrator updated one of your care requests.");
      } else if (event.type === "request_provider_responded") {
        setToast("A care provider responded to your care request.");
      } else if (event.type === "waitlist_opening") {
        setToast("A waitlisted care provider slot has opened!");
      } else if (event.type === "complaint_resolved" || event.type === "complaint_message") {
        setToast("You received an update on your emergency complaint.");
      }
      void loadPatientData({ silent: true });
    },
  });

  async function handleSaveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSavingProfile(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await updatePatientProfile(profileForm, auth.getAccessToken);
      setProfileForm(profileToForm(saved, auth.userName));
      setNotice("Patient profile saved.");
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save patient profile");
    } finally {
      setSavingProfile(false);
    }
  }

  async function handleCopyCode(code: string) {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        await navigator.clipboard.writeText(code);
      }
      setCopiedCode(code);
      window.setTimeout(() => setCopiedCode((curr) => (curr === code ? null : curr)), 2000);
    } catch {
      setCopiedCode(code);
    }
  }

  async function handleWithdraw(requestId: string) {
    setError(null);
    try {
      await withdrawCareRequest(requestId, auth.getAccessToken);
      setNotice("Care request withdrawn.");
      await loadPatientData();
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to withdraw care request");
    }
  }

  async function handleSubmitComplaint(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!complaintTarget) {
      return;
    }
    setSubmittingComplaint(true);
    setError(null);
    try {
      await raiseCareRequestComplaint(
        complaintTarget.id,
        complaintReason.trim(),
        auth.getAccessToken,
      );
      setComplaintTarget(null);
      setComplaintReason("");
      setNotice("Emergency complaint escalated to Zenkai administrators.");
      await loadPatientData();
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to submit emergency complaint");
    } finally {
      setSubmittingComplaint(false);
    }
  }

  async function handleCancelWaitlist(waitlistId: string) {
    setError(null);
    try {
      await cancelWaitlistEntry(waitlistId, auth.getAccessToken);
      await loadPatientData();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to cancel waitlist entry");
    }
  }

  async function handleMarkRead(notificationId: string) {
    try {
      await markNotificationRead(notificationId, auth.getAccessToken);
      await loadPatientData({ silent: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to mark notification read");
    }
  }

  async function handleMarkAllRead() {
    try {
      await markAllNotificationsRead(auth.getAccessToken);
      await loadPatientData({ silent: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to mark notifications read");
    }
  }

  if (auth.accountLoading || !auth.authenticated) {
    return (
      <div className="portal-shell">
        <PortalHeader
          title="My Care Dashboard"
          description="Sign in to track care requests and manage your profile."
          onBack={onBack}
        />
        <main className="portal-main">
          {auth.accountLoading ? (
            <section className="portal-card">
              <p>Loading your session…</p>
            </section>
          ) : (
            <SignInPrompt
              title="Sign in to access My Care Dashboard"
              body="Sign in or register as a patient to view your requests, timeline, and notifications."
              onSignUp={() => void auth.login({ role: "patient", screenHint: "signup" })}
            />
          )}
        </main>
      </div>
    );
  }

  if (!hasPatientRole) {
    return (
      <div className="portal-shell">
        <PortalHeader
          title="My Care Dashboard"
          description="Patient access required."
          onBack={onBack}
        />
        <main className="portal-main">
          <NoAccessPrompt title="Patient role required" role="patient" onBack={onBack} />
        </main>
      </div>
    );
  }

  return (
    <>
      <PatientDashboardView
        onBack={onBack}
        onBrowseProviders={onBrowseProviders}
        onOpenProviderProfile={onOpenProviderProfile}
        onTrackCode={onTrackCode}
        userName={auth.userName ?? "Patient"}
        onLogout={() => void auth.logout()}
        liveStatus={liveStatus}
        lastUpdated={lastUpdated}
        loading={loading}
        error={error}
        notice={notice}
        toast={toast}
        onDismissToast={() => setToast(null)}
        publicDemo={publicDemo}
        requests={requests}
        complaints={complaints}
        waitlists={waitlists}
        notifications={notifications}
        unreadNotifications={unreadNotifications}
        profileForm={profileForm}
        onProfileChange={(field, value) =>
          setProfileForm((curr) => ({ ...curr, [field]: value }))
        }
        onSaveProfile={(ev) => void handleSaveProfile(ev)}
        savingProfile={savingProfile}
        onRefresh={() => {
          void loadPatientData();
          markUpdated();
        }}
        onCopyCode={(code) => void handleCopyCode(code)}
        copiedCode={copiedCode}
        onWithdrawRequest={(id) => void handleWithdraw(id)}
        onOpenComplaintModal={(req) => {
          setComplaintTarget(req);
          setComplaintReason("");
        }}
        onCancelWaitlist={(id) => void handleCancelWaitlist(id)}
        onMarkNotificationRead={(id) => void handleMarkRead(id)}
        onMarkAllNotificationsRead={() => void handleMarkAllRead()}
        headerMeta={<NotificationBell />}
      />

      {complaintTarget ? (
        <div
          className="portal-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Raise emergency complaint"
        >
          <form className="portal-modal-card" onSubmit={(ev) => void handleSubmitComplaint(ev)}>
            <h3>
              Raise emergency complaint (
              <code>{complaintTarget.request_code ?? complaintTarget.tracking_code}</code>)
            </h3>
            <p className="portal-muted">
              Escalating alerts Zenkai administrators immediately so they can reassign or contact the provider.
            </p>
            <label>
              Reason for complaint
              <textarea
                rows={3}
                required
                minLength={5}
                maxLength={2000}
                placeholder="Explain the delay or urgency…"
                value={complaintReason}
                onChange={(event) => setComplaintReason(event.target.value)}
              />
            </label>
            <div className="portal-modal-actions">
              <button
                type="button"
                className="portal-secondary-button"
                disabled={submittingComplaint}
                onClick={() => setComplaintTarget(null)}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="portal-danger"
                disabled={submittingComplaint || complaintReason.trim().length < 5}
              >
                {submittingComplaint ? "Submitting…" : "Escalate complaint"}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </>
  );
}

export default PatientDashboard;
