import { Suspense, lazy, useCallback, useEffect, useState, type FormEvent } from "react";

import {
  approveAdminRequest,
  contactComplaintUser,
  deactivateProvider,
  formatRequestStatusLabel,
  getAdminAnalytics,
  getAdminComplaintsPage,
  getAdminDashboard,
  getAdminProviderApplicationDetail,
  getAdminProviderApplicationsPage,
  getAdminProviders,
  getAdminReferralsPage,
  getAdminRequestsPage,
  getAdminUsersPage,
  markAdminRequestSeen,
  reassignAdminComplaint,
  reassignAdminRequest,
  rejectAdminRequest,
  resolveAdminComplaint,
  reviewProviderApplication,
} from "./api";
import type {
  AdminAnalytics,
  AdminDashboard as AdminDashboardData,
  AdminUser,
  CareRequestDetail,
  ComplaintDetail,
  PaginatedResponse,
  ProviderApplication,
  ProviderListing,
  ReferralQueueItem,
} from "./api";
import type { AnalyticsStatusFilter } from "./AdminCharts";
import { useAuthSession } from "./authContext";
import { isPublicDemoMode } from "./demoMode";
import NotificationBell from "./NotificationBell";
import { LiveStatusBadge, NoAccessPrompt, PortalHeader, SignInPrompt } from "./PortalPages";
import RequestTimeline from "./RequestTimeline";
import { useLiveEvents, type LiveConnectionState } from "./useLiveEvents";
import "./PortalPages.css";

const LazyAdminCharts = lazy(() => import("./AdminCharts"));

export type AdminReviewModalState = {
  application: ProviderApplication;
  decision: "approve" | "reject";
  notes: string;
  modalError?: string | null;
  submitting?: boolean;
} | null;

export type AdminDashboardViewProps = {
  onBack: () => void;
  userName?: string | null;
  onLogout?: () => void;
  days: number;
  onDaysChange: (days: number) => void;
  analyticsStatusFilter: AnalyticsStatusFilter;
  onAnalyticsStatusFilterChange: (value: AnalyticsStatusFilter) => void;
  appStatusFilter: string;
  onAppStatusFilterChange: (value: string) => void;
  appSearch: string;
  onAppSearchChange: (value: string) => void;
  appPage: number;
  onAppPageChange: (page: number) => void;
  referralStatusFilter: string;
  onReferralStatusFilterChange: (value: string) => void;
  referralProviderFilter: string;
  onReferralProviderFilterChange: (value: string) => void;
  referralPage: number;
  onReferralPageChange: (page: number) => void;
  userRoleFilter: string;
  onUserRoleFilterChange: (value: string) => void;
  userPage: number;
  onUserPageChange: (page: number) => void;
  onRefresh: () => void;
  onOpenDetail: (application: ProviderApplication) => void;
  onStartReview: (application: ProviderApplication, decision: "approve" | "reject") => void;
  onDeactivateProvider?: (providerId: string) => void;
  liveStatus: LiveConnectionState;
  lastUpdated: string | null;
  savingApplicationId: string | null;
  loading: boolean;
  error: string | null;
  notice?: string | null;
  publicDemo: boolean;
  dashboard: AdminDashboardData | null;
  analytics: AdminAnalytics | null;
  applicationsPage: PaginatedResponse<ProviderApplication>;
  referralsPage: PaginatedResponse<ReferralQueueItem>;
  usersPage: PaginatedResponse<AdminUser>;
  listings: ProviderListing[];
  requestsPage?: PaginatedResponse<CareRequestDetail>;
  requestStatusFilter?: string;
  onRequestStatusFilterChange?: (value: string) => void;
  requestSearch?: string;
  onRequestSearchChange?: (value: string) => void;
  requestOverdueOnly?: boolean;
  onRequestOverdueOnlyChange?: (value: boolean) => void;
  requestPage?: number;
  onRequestPageChange?: (page: number) => void;
  onOpenRequestDetail?: (request: CareRequestDetail) => void;
  onMarkRequestSeen?: (requestId: string) => void;
  onApproveRequest?: (requestId: string) => void;
  onStartRejectRequest?: (request: CareRequestDetail) => void;
  onStartReassignRequest?: (request: CareRequestDetail) => void;
  savingRequestId?: string | null;
  complaintsPage?: PaginatedResponse<ComplaintDetail>;
  complaintStatusFilter?: string;
  onComplaintStatusFilterChange?: (value: string) => void;
  complaintSearch?: string;
  onComplaintSearchChange?: (value: string) => void;
  complaintPage?: number;
  onComplaintPageChange?: (page: number) => void;
  onStartComplaintAction?: (
    complaint: ComplaintDetail,
    action: "reassign" | "contact" | "resolve",
  ) => void;
  headerMeta?: React.ReactNode;
};

function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return "—";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString();
}

export function AdminDashboardView({
  onBack,
  userName,
  onLogout,
  days,
  onDaysChange,
  analyticsStatusFilter,
  onAnalyticsStatusFilterChange,
  appStatusFilter,
  onAppStatusFilterChange,
  appSearch,
  onAppSearchChange,
  appPage,
  onAppPageChange,
  referralStatusFilter,
  onReferralStatusFilterChange,
  referralProviderFilter,
  onReferralProviderFilterChange,
  referralPage,
  onReferralPageChange,
  userRoleFilter,
  onUserRoleFilterChange,
  userPage,
  onUserPageChange,
  onRefresh,
  onOpenDetail,
  onStartReview,
  onDeactivateProvider,
  liveStatus,
  lastUpdated,
  savingApplicationId,
  loading,
  error,
  notice,
  publicDemo,
  dashboard,
  analytics,
  applicationsPage,
  referralsPage,
  usersPage,
  listings,
  requestsPage,
  requestStatusFilter = "all",
  onRequestStatusFilterChange,
  requestSearch = "",
  onRequestSearchChange,
  requestOverdueOnly = false,
  onRequestOverdueOnlyChange,
  requestPage = 1,
  onRequestPageChange,
  onOpenRequestDetail,
  onMarkRequestSeen,
  onApproveRequest,
  onStartRejectRequest,
  onStartReassignRequest,
  savingRequestId,
  complaintsPage,
  complaintStatusFilter = "all",
  onComplaintStatusFilterChange,
  complaintSearch = "",
  onComplaintSearchChange,
  complaintPage = 1,
  onComplaintPageChange,
  onStartComplaintAction,
  headerMeta,
}: AdminDashboardViewProps) {
  const safeRequestsPage = requestsPage ?? emptyPage<CareRequestDetail>();
  const safeComplaintsPage = complaintsPage ?? emptyPage<ComplaintDetail>();
  const totalReferrals = dashboard
    ? Object.values(dashboard.referrals).reduce((sum, count) => sum + count, 0)
    : 0;

  return (
    <div className="portal-shell">
      <PortalHeader
        title="Admin Console"
        description="Live verification governance, referral tracking, and operational analytics backed by PostgreSQL."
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
            <strong>Simulated data:</strong> Evaluation mode is active (`PUBLIC_DEMO_MODE=true`). Non-evaluation environments disable all demo fixtures automatically.
          </div>
        ) : null}

        {notice ? (
          <div className="portal-toast-banner" role="status">
            {notice}
          </div>
        ) : null}

        {error ? (
          <div className="portal-error-banner" role="alert">
            <span>{error}</span>
            <button type="button" className="portal-secondary-button" onClick={onRefresh}>
              Retry
            </button>
          </div>
        ) : null}

        {loading && !dashboard ? (
          <section className="admin-stat-grid" aria-busy="true">
            <div className="portal-skeleton-card" />
            <div className="portal-skeleton-card" />
            <div className="portal-skeleton-card" />
            <div className="portal-skeleton-card" />
          </section>
        ) : dashboard ? (
          <section className="admin-stat-grid">
            <article className="admin-stat-card">
              <span>Verified Providers</span>
              <strong>{dashboard.provider_counts?.verified ?? dashboard.providers}</strong>
              <small>
                {dashboard.provider_counts?.active ?? dashboard.providers} active · +{dashboard.new_providers_7d} in 7d · +{dashboard.new_providers_30d} in 30d
              </small>
            </article>
            <article className="admin-stat-card">
              <span>Pending Applications</span>
              <strong>{dashboard.applications.pending_review ?? 0}</strong>
              <small>
                {dashboard.applications.approved ?? 0} approved · {dashboard.applications.rejected ?? 0} rejected
              </small>
            </article>
            <article className="admin-stat-card">
              <span>Total Referrals</span>
              <strong>{totalReferrals}</strong>
              <small>
                {(dashboard.referrals.submitted ?? 0) +
                  (dashboard.referrals.sent_to_provider ?? 0) +
                  (dashboard.referrals.seen_by_provider ?? 0) +
                  (dashboard.referrals.pending_provider_response ?? 0)}{" "}
                pending · +{dashboard.new_referrals_7d} in 7d · +{dashboard.new_referrals_30d} in 30d
              </small>
            </article>
            <article className="admin-stat-card">
              <span>Acceptance Rate</span>
              <strong>{dashboard.acceptance_rate.toFixed(1)}%</strong>
              <small>
                {(dashboard.referrals.accepted_by_provider ?? 0) +
                  (dashboard.referrals.provider_accepted ?? 0) +
                  (dashboard.referrals.accepted ?? 0)}{" "}
                accepted of decided referrals
              </small>
            </article>
            <article className="admin-stat-card">
              <span>Open Complaints</span>
              <strong>{dashboard.open_complaints ?? 0}</strong>
              <small>{dashboard.overdue_requests ?? 0} overdue flagged requests</small>
            </article>
          </section>
        ) : (
          <section className="portal-card">
            <p className="portal-muted">No dashboard summary loaded yet.</p>
          </section>
        )}

        <section className="portal-card">
          <div className="portal-section-header">
            <div>
              <h2>Trends & Analytics</h2>
              <p className="portal-muted">Continuous UTC daily activity across signups, onboarding, and referrals.</p>
            </div>
            <div className="portal-filter-row">
              <div className="portal-segmented" role="group" aria-label="Analytics window">
                {[7, 30, 90].map((windowDays) => (
                  <button
                    key={windowDays}
                    type="button"
                    className={days === windowDays ? "active" : ""}
                    onClick={() => onDaysChange(windowDays)}
                  >
                    {windowDays}d
                  </button>
                ))}
              </div>
              <label className="portal-inline-label">
                Referrals view
                <select
                  value={analyticsStatusFilter}
                  onChange={(event) =>
                    onAnalyticsStatusFilterChange(event.target.value as AnalyticsStatusFilter)
                  }
                >
                  <option value="all">All created</option>
                  <option value="accepted">Accepted only</option>
                  <option value="rejected">Rejected only</option>
                </select>
              </label>
            </div>
          </div>

          <Suspense fallback={<div className="portal-skeleton-card" />}>
            <LazyAdminCharts
              analytics={analytics}
              days={days}
              statusFilter={analyticsStatusFilter}
              loading={loading}
            />
          </Suspense>
        </section>

        <section className="portal-card">
          <div className="portal-section-header">
            <div>
              <h2>Provider Applications ({applicationsPage.total})</h2>
              <p className="portal-muted">Verify registration numbers and approve organizations before listing.</p>
            </div>
            <div className="portal-filter-row">
              <input
                type="search"
                className="portal-search-input"
                placeholder="Search org, city, license…"
                value={appSearch}
                onChange={(event) => onAppSearchChange(event.target.value)}
                aria-label="Search provider applications"
              />
              <select
                value={appStatusFilter}
                onChange={(event) => onAppStatusFilterChange(event.target.value)}
                aria-label="Filter application status"
              >
                <option value="pending_review">Pending review</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
                <option value="all">All statuses</option>
              </select>
            </div>
          </div>

          {loading && applicationsPage.items.length === 0 ? (
            <div className="portal-skeleton-list" aria-busy="true">
              <div className="portal-skeleton-row" />
              <div className="portal-skeleton-row" />
            </div>
          ) : applicationsPage.items.length === 0 ? (
            <p className="portal-empty-state">No applications yet matching the current filter.</p>
          ) : (
            <div className="portal-table-wrap">
              <table className="portal-table">
                <thead>
                  <tr>
                    <th>Organization</th>
                    <th>Registration</th>
                    <th>Location & Care</th>
                    <th>Status</th>
                    <th>Submitted</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {applicationsPage.items.map((application) => {
                    const isSaving = savingApplicationId === application.id;
                    const decided = application.status !== "pending_review";
                    return (
                      <tr key={application.id}>
                        <td>
                          <strong>{application.organization_name}</strong>
                          <div className="portal-cell-sub">
                            {application.contact_name} · {application.contact_email}
                          </div>
                        </td>
                        <td>
                          <span>{application.license_number}</span>
                          <div className="portal-cell-sub">{application.license_authority}</div>
                        </td>
                        <td>
                          <span>
                            {application.profile?.address?.city ?? "—"}, {application.profile?.address?.state ?? "—"}
                          </span>
                          <div className="portal-cell-sub">
                            {(application.profile?.provider_type ?? "care").replaceAll("_", " ")} · ₹
                            {(application.profile?.pricing?.monthly_min ?? 0).toLocaleString()}–₹
                            {(application.profile?.pricing?.monthly_max ?? 0).toLocaleString()}
                          </div>
                        </td>
                        <td>
                          <span className={`status-tag status-${application.status}`}>
                            {application.status.replaceAll("_", " ")}
                          </span>
                          {application.rejection_reason ? (
                            <div className="portal-cell-sub">Reason: {application.rejection_reason}</div>
                          ) : null}
                        </td>
                        <td>{formatDateTime(application.created_at)}</td>
                        <td>
                          <div className="portal-table-actions">
                            <button
                              type="button"
                              className="portal-secondary-button"
                              onClick={() => onOpenDetail(application)}
                            >
                              Details
                            </button>
                            {!decided ? (
                              <>
                                <button
                                  type="button"
                                  className="portal-primary"
                                  disabled={isSaving}
                                  onClick={() => onStartReview(application, "approve")}
                                >
                                  {isSaving ? "Saving…" : "Approve"}
                                </button>
                                <button
                                  type="button"
                                  className="portal-danger"
                                  disabled={isSaving}
                                  onClick={() => onStartReview(application, "reject")}
                                >
                                  {isSaving ? "Saving…" : "Reject"}
                                </button>
                              </>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="portal-pagination">
            <span>
              Page {applicationsPage.page} of {applicationsPage.total_pages}
            </span>
            <div>
              <button
                type="button"
                className="portal-secondary-button"
                disabled={appPage <= 1 || loading}
                onClick={() => onAppPageChange(appPage - 1)}
              >
                Previous
              </button>
              <button
                type="button"
                className="portal-secondary-button"
                disabled={appPage >= applicationsPage.total_pages || loading}
                onClick={() => onAppPageChange(appPage + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </section>

        <section className="portal-card">
          <div className="portal-section-header">
            <div>
              <h2>Care Requests Queue ({safeRequestsPage.total})</h2>
              <p className="portal-muted">
                Review incoming patient care requests first, verify availability, and approve, reject, or reassign providers.
              </p>
            </div>
            <div className="portal-filter-row">
              {onRequestSearchChange ? (
                <input
                  type="search"
                  className="portal-search-input"
                  placeholder="Search ZK ID, patient, summary…"
                  value={requestSearch}
                  onChange={(event) => onRequestSearchChange(event.target.value)}
                  aria-label="Search care requests"
                />
              ) : null}
              {onRequestStatusFilterChange ? (
                <select
                  value={requestStatusFilter}
                  onChange={(event) => onRequestStatusFilterChange(event.target.value)}
                  aria-label="Filter care requests by status"
                >
                  <option value="all">All statuses</option>
                  <option value="submitted">Submitted</option>
                  <option value="seen_by_admin">Seen by admin</option>
                  <option value="approved_by_admin">Approved by admin</option>
                  <option value="sent_to_provider">Sent to provider</option>
                  <option value="seen_by_provider">Seen by provider</option>
                  <option value="accepted_by_provider">Accepted by provider</option>
                  <option value="rejected_by_provider">Rejected by provider</option>
                  <option value="rejected_by_admin">Rejected by admin</option>
                  <option value="provider_unavailable">Provider unavailable</option>
                  <option value="complaint_raised">Complaint raised</option>
                  <option value="withdrawn">Withdrawn</option>
                </select>
              ) : null}
              {onRequestOverdueOnlyChange ? (
                <label className="portal-inline-label">
                  <input
                    type="checkbox"
                    checked={requestOverdueOnly}
                    onChange={(event) => onRequestOverdueOnlyChange(event.target.checked)}
                  />
                  Overdue only
                </label>
              ) : null}
            </div>
          </div>

          {safeRequestsPage.items.length === 0 ? (
            <p className="portal-empty-state">No care requests yet matching this filter.</p>
          ) : (
            <div className="portal-table-wrap">
              <table className="portal-table">
                <thead>
                  <tr>
                    <th>Request ID</th>
                    <th>Patient & Dates</th>
                    <th>Provider</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {safeRequestsPage.items.map((req) => {
                    const code = req.request_code ?? req.tracking_code ?? req.id.slice(0, 8);
                    const isBusy = savingRequestId === req.id;
                    const canApproveOrReject =
                      req.status === "submitted" ||
                      req.status === "seen_by_admin" ||
                      req.status === "pending_operator_review";
                    return (
                      <tr key={req.id}>
                        <td>
                          <code>{code}</code>
                          {req.flagged_overdue_at ? (
                            <div className="portal-cell-sub">Overdue alert</div>
                          ) : null}
                        </td>
                        <td>
                          <strong>{req.patient_name ?? "Patient"}</strong>
                          <div className="portal-cell-sub">
                            {req.care_start_date ?? "Flexible"}
                            {req.care_end_date ? ` – ${req.care_end_date}` : ""}
                          </div>
                        </td>
                        <td>{req.provider_name ?? req.provider_id}</td>
                        <td>
                          <span className={`status-tag status-${req.status}`}>
                            {formatRequestStatusLabel(req.status)}
                          </span>
                        </td>
                        <td>
                          <div className="portal-table-actions">
                            {onOpenRequestDetail ? (
                              <button
                                type="button"
                                className="portal-secondary-button"
                                onClick={() => onOpenRequestDetail(req)}
                              >
                                Timeline
                              </button>
                            ) : null}
                            {req.status === "submitted" && onMarkRequestSeen ? (
                              <button
                                type="button"
                                className="portal-secondary-button"
                                disabled={isBusy}
                                onClick={() => onMarkRequestSeen(req.id)}
                              >
                                Seen
                              </button>
                            ) : null}
                            {canApproveOrReject && onApproveRequest ? (
                              <button
                                type="button"
                                className="portal-primary"
                                disabled={isBusy}
                                onClick={() => onApproveRequest(req.id)}
                              >
                                {isBusy ? "Saving…" : "Approve"}
                              </button>
                            ) : null}
                            {canApproveOrReject && onStartRejectRequest ? (
                              <button
                                type="button"
                                className="portal-danger"
                                disabled={isBusy}
                                onClick={() => onStartRejectRequest(req)}
                              >
                                Reject
                              </button>
                            ) : null}
                            {onStartReassignRequest &&
                            req.status !== "accepted_by_provider" &&
                            req.status !== "withdrawn" &&
                            req.status !== "completed" &&
                            req.status !== "cancelled" ? (
                              <button
                                type="button"
                                className="portal-secondary-button"
                                disabled={isBusy}
                                onClick={() => onStartReassignRequest(req)}
                              >
                                Reassign
                              </button>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {onRequestPageChange ? (
            <div className="portal-pagination">
              <span>
                Page {safeRequestsPage.page} of {safeRequestsPage.total_pages}
              </span>
              <div>
                <button
                  type="button"
                  className="portal-secondary-button"
                  disabled={requestPage <= 1 || loading}
                  onClick={() => onRequestPageChange(requestPage - 1)}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="portal-secondary-button"
                  disabled={requestPage >= safeRequestsPage.total_pages || loading}
                  onClick={() => onRequestPageChange(requestPage + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          ) : null}
        </section>

        <section className="portal-card">
          <div className="portal-section-header">
            <div>
              <h2>Emergency Complaints ({safeComplaintsPage.total})</h2>
              <p className="portal-muted">
                Manage escalated complaints (over 72h overdue): reassign providers, message families, or close with resolution notes.
              </p>
            </div>
            <div className="portal-filter-row">
              {onComplaintSearchChange ? (
                <input
                  type="search"
                  className="portal-search-input"
                  placeholder="Search ZK ID, patient, reason…"
                  value={complaintSearch}
                  onChange={(event) => onComplaintSearchChange(event.target.value)}
                  aria-label="Search complaints"
                />
              ) : null}
              {onComplaintStatusFilterChange ? (
                <select
                  value={complaintStatusFilter}
                  onChange={(event) => onComplaintStatusFilterChange(event.target.value)}
                  aria-label="Filter complaints by status"
                >
                  <option value="all">All statuses</option>
                  <option value="open">Open</option>
                  <option value="resolved">Resolved</option>
                  <option value="closed">Closed</option>
                </select>
              ) : null}
            </div>
          </div>

          {safeComplaintsPage.items.length === 0 ? (
            <p className="portal-empty-state">No complaints yet matching this filter.</p>
          ) : (
            <div className="portal-table-wrap">
              <table className="portal-table">
                <thead>
                  <tr>
                    <th>Request ID</th>
                    <th>Patient & Reason</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {safeComplaintsPage.items.map((complaint) => (
                    <tr key={complaint.id}>
                      <td>
                        <code>{complaint.request_code ?? complaint.referral_id.slice(0, 8)}</code>
                        <div className="portal-cell-sub">{complaint.provider_name ?? "Provider"}</div>
                      </td>
                      <td>
                        <strong>{complaint.patient_name ?? "Patient"}</strong>
                        <div className="portal-cell-sub">{complaint.reason}</div>
                        {complaint.resolution_note ? (
                          <div className="portal-cell-sub">Note: {complaint.resolution_note}</div>
                        ) : null}
                      </td>
                      <td>
                        <span className={`status-tag status-${complaint.status}`}>
                          {complaint.status}
                        </span>
                      </td>
                      <td>
                        {onStartComplaintAction ? (
                          <div className="portal-table-actions">
                            <button
                              type="button"
                              className="portal-secondary-button"
                              onClick={() => onStartComplaintAction(complaint, "contact")}
                            >
                              Contact user
                            </button>
                            {complaint.status === "open" ? (
                              <>
                                <button
                                  type="button"
                                  className="portal-secondary-button"
                                  onClick={() => onStartComplaintAction(complaint, "reassign")}
                                >
                                  Reassign
                                </button>
                                <button
                                  type="button"
                                  className="portal-primary"
                                  onClick={() => onStartComplaintAction(complaint, "resolve")}
                                >
                                  Resolve
                                </button>
                              </>
                            ) : null}
                          </div>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {onComplaintPageChange ? (
            <div className="portal-pagination">
              <span>
                Page {safeComplaintsPage.page} of {safeComplaintsPage.total_pages}
              </span>
              <div>
                <button
                  type="button"
                  className="portal-secondary-button"
                  disabled={complaintPage <= 1 || loading}
                  onClick={() => onComplaintPageChange(complaintPage - 1)}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="portal-secondary-button"
                  disabled={complaintPage >= safeComplaintsPage.total_pages || loading}
                  onClick={() => onComplaintPageChange(complaintPage + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          ) : null}
        </section>

        <section className="portal-card">
          <div className="portal-section-header">
            <div>
              <h2>Referral Queue ({referralsPage.total})</h2>
              <p className="portal-muted">Track patient referrals, tracking codes, and provider response times.</p>
            </div>
            <div className="portal-filter-row">
              <select
                value={referralStatusFilter}
                onChange={(event) => onReferralStatusFilterChange(event.target.value)}
                aria-label="Filter referrals by status"
              >
                <option value="all">All statuses</option>
                <option value="pending_provider_response">Pending provider</option>
                <option value="provider_accepted">Accepted</option>
                <option value="provider_declined">Declined</option>
                <option value="pending_operator_review">Pending operator</option>
                <option value="cancelled">Cancelled</option>
              </select>
              <select
                value={referralProviderFilter}
                onChange={(event) => onReferralProviderFilterChange(event.target.value)}
                aria-label="Filter referrals by provider"
              >
                <option value="">All providers</option>
                {listings.map((provider) => (
                  <option key={provider.id} value={provider.id}>
                    {provider.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {referralsPage.items.length === 0 ? (
            <p className="portal-empty-state">No referrals found for this filter.</p>
          ) : (
            <div className="portal-table-wrap">
              <table className="portal-table">
                <thead>
                  <tr>
                    <th>Tracking Code</th>
                    <th>Provider</th>
                    <th>Location & Needs</th>
                    <th>Status</th>
                    <th>Submitted / Responded</th>
                  </tr>
                </thead>
                <tbody>
                  {referralsPage.items.map((referral) => (
                    <tr key={referral.referral_id}>
                      <td>
                        <code>{referral.tracking_code ?? referral.referral_id.slice(0, 8)}</code>
                      </td>
                      <td>
                        <strong>{referral.provider.name}</strong>
                        <div className="portal-cell-sub">{referral.provider.type.replaceAll("_", " ")}</div>
                      </td>
                      <td>
                        <span>
                          {referral.care_summary.city ?? "—"} ({referral.care_summary.postal_code ?? "—"})
                        </span>
                        <div className="portal-cell-sub">
                          {referral.care_summary.care_types.join(", ") || "General elder care"}
                        </div>
                      </td>
                      <td>
                        <span className={`status-tag status-${referral.status}`}>
                          {referral.status.replaceAll("_", " ")}
                        </span>
                      </td>
                      <td>
                        <div>{formatDateTime(referral.submitted_at)}</div>
                        {referral.responded_at ? (
                          <div className="portal-cell-sub">Responded: {formatDateTime(referral.responded_at)}</div>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="portal-pagination">
            <span>
              Page {referralsPage.page} of {referralsPage.total_pages}
            </span>
            <div>
              <button
                type="button"
                className="portal-secondary-button"
                disabled={referralPage <= 1 || loading}
                onClick={() => onReferralPageChange(referralPage - 1)}
              >
                Previous
              </button>
              <button
                type="button"
                className="portal-secondary-button"
                disabled={referralPage >= referralsPage.total_pages || loading}
                onClick={() => onReferralPageChange(referralPage + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </section>

        <section className="portal-two-col">
          <section className="portal-card">
            <div className="portal-section-header">
              <h2>Users ({usersPage.total})</h2>
              <select
                value={userRoleFilter}
                onChange={(event) => onUserRoleFilterChange(event.target.value)}
                aria-label="Filter users by role"
              >
                <option value="all">All roles</option>
                <option value="patient">Patients</option>
                <option value="provider_applicant">Provider applicants</option>
                <option value="provider">Approved providers</option>
                <option value="staff">Staff</option>
                <option value="admin">Admins</option>
              </select>
            </div>
            {usersPage.items.length === 0 ? (
              <p className="portal-empty-state">No users found for this role.</p>
            ) : (
              <div className="portal-table-wrap">
                <table className="portal-table">
                  <thead>
                    <tr>
                      <th>Name / Email</th>
                      <th>Role</th>
                      <th>Joined</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usersPage.items.map((account) => (
                      <tr key={account.subject}>
                        <td>
                          <strong>{account.name ?? "Account"}</strong>
                          <div className="portal-cell-sub">{account.email ?? account.subject}</div>
                        </td>
                        <td>
                          <span className="status-tag">{account.role}</span>
                        </td>
                        <td>{formatDateTime(account.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="portal-pagination">
              <span>
                Page {usersPage.page} of {usersPage.total_pages}
              </span>
              <div>
                <button
                  type="button"
                  className="portal-secondary-button"
                  disabled={userPage <= 1 || loading}
                  onClick={() => onUserPageChange(userPage - 1)}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="portal-secondary-button"
                  disabled={userPage >= usersPage.total_pages || loading}
                  onClick={() => onUserPageChange(userPage + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          </section>

          <section className="portal-card">
            <div className="portal-section-header">
              <h2>Verified Provider Listings ({listings.length})</h2>
            </div>
            {listings.length === 0 ? (
              <p className="portal-empty-state">No provider listings yet.</p>
            ) : (
              <div className="portal-listing-stack">
                {listings.map((provider) => (
                  <article className="portal-listing-row" key={provider.id}>
                    <div>
                      <strong>{provider.name}</strong>
                      <div className="portal-cell-sub">
                        {provider.city}, {provider.state} {provider.postal_code} ·{" "}
                        {provider.provider_type.replaceAll("_", " ")}
                      </div>
                    </div>
                    <div className="portal-table-actions">
                      <span className={`status-tag status-${provider.verification_status}`}>
                        {provider.is_active ? "Active" : "Inactive"}
                      </span>
                      {provider.is_active && onDeactivateProvider ? (
                        <button
                          type="button"
                          className="portal-danger"
                          onClick={() => onDeactivateProvider(provider.id)}
                        >
                          Deactivate
                        </button>
                      ) : null}
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        </section>
      </main>
    </div>
  );
}

const emptyPage = <T,>(): PaginatedResponse<T> => ({
  items: [],
  total: 0,
  page: 1,
  page_size: 20,
  total_pages: 1,
});

export function AdminDashboardPage({ onBack }: { onBack: () => void }) {
  const auth = useAuthSession();
  const publicDemo = isPublicDemoMode();
  const hasAdminRole =
    auth.roles.includes("admin") || auth.permissions.includes("view:admin_dashboard");
  const isAuthorized = auth.authenticated && hasAdminRole;

  const [days, setDays] = useState(30);
  const [analyticsStatusFilter, setAnalyticsStatusFilter] = useState<AnalyticsStatusFilter>("all");
  const [appStatusFilter, setAppStatusFilter] = useState("pending_review");
  const [appSearch, setAppSearch] = useState("");
  const [appPage, setAppPage] = useState(1);
  const [referralStatusFilter, setReferralStatusFilter] = useState("all");
  const [referralProviderFilter, setReferralProviderFilter] = useState("");
  const [referralPage, setReferralPage] = useState(1);
  const [userRoleFilter, setUserRoleFilter] = useState("all");
  const [userPage, setUserPage] = useState(1);
  const [requestStatusFilter, setRequestStatusFilter] = useState("all");
  const [requestSearch, setRequestSearch] = useState("");
  const [requestOverdueOnly, setRequestOverdueOnly] = useState(false);
  const [requestPage, setRequestPage] = useState(1);
  const [complaintStatusFilter, setComplaintStatusFilter] = useState("all");
  const [complaintSearch, setComplaintSearch] = useState("");
  const [complaintPage, setComplaintPage] = useState(1);

  const [dashboard, setDashboard] = useState<AdminDashboardData | null>(null);
  const [analytics, setAnalytics] = useState<AdminAnalytics | null>(null);
  const [applicationsPage, setApplicationsPage] = useState<PaginatedResponse<ProviderApplication>>(emptyPage);
  const [requestsPage, setRequestsPage] = useState<PaginatedResponse<CareRequestDetail>>(emptyPage);
  const [complaintsPage, setComplaintsPage] = useState<PaginatedResponse<ComplaintDetail>>(emptyPage);
  const [referralsPage, setReferralsPage] = useState<PaginatedResponse<ReferralQueueItem>>(emptyPage);
  const [usersPage, setUsersPage] = useState<PaginatedResponse<AdminUser>>(emptyPage);
  const [listings, setListings] = useState<ProviderListing[]>([]);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [savingApplicationId, setSavingApplicationId] = useState<string | null>(null);
  const [savingRequestId, setSavingRequestId] = useState<string | null>(null);
  const [reviewModal, setReviewModal] = useState<AdminReviewModalState>(null);
  const [detailApplication, setDetailApplication] = useState<ProviderApplication | null>(null);
  const [detailRequest, setDetailRequest] = useState<CareRequestDetail | null>(null);
  const [requestActionModal, setRequestActionModal] = useState<{
    request: CareRequestDetail;
    action: "reject" | "reassign";
    providerId: string;
    text: string;
    modalError: string | null;
    submitting: boolean;
  } | null>(null);
  const [complaintActionModal, setComplaintActionModal] = useState<{
    complaint: ComplaintDetail;
    action: "reassign" | "contact" | "resolve";
    providerId: string;
    text: string;
    resolveAfterReassign: boolean;
    modalError: string | null;
    submitting: boolean;
  } | null>(null);

  const loadAll = useCallback(async (options: { silent?: boolean } = {}) => {
    const silent = options.silent ?? false;
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    try {
      const [
        summary,
        series,
        appsResult,
        reqsResult,
        complaintsResult,
        refsResult,
        usersResult,
        providersResult,
      ] = await Promise.all([
        getAdminDashboard(auth.getAccessToken, days),
        getAdminAnalytics(auth.getAccessToken, days),
        getAdminProviderApplicationsPage(auth.getAccessToken, {
          status: appStatusFilter,
          q: appSearch,
          page: appPage,
        }),
        getAdminRequestsPage(auth.getAccessToken, {
          status: requestStatusFilter,
          q: requestSearch,
          overdue: requestOverdueOnly ? true : null,
          page: requestPage,
        }),
        getAdminComplaintsPage(auth.getAccessToken, {
          status: complaintStatusFilter,
          q: complaintSearch,
          page: complaintPage,
        }),
        getAdminReferralsPage(auth.getAccessToken, {
          status: referralStatusFilter,
          provider_id: referralProviderFilter,
          page: referralPage,
        }),
        getAdminUsersPage(auth.getAccessToken, {
          role: userRoleFilter,
          page: userPage,
        }),
        getAdminProviders(auth.getAccessToken),
      ]);
      setDashboard(summary);
      setAnalytics(series);
      setApplicationsPage(appsResult);
      setRequestsPage(reqsResult);
      setComplaintsPage(complaintsResult);
      setReferralsPage(refsResult);
      setUsersPage(usersResult);
      setListings(providersResult);
      if (silent) {
        setError(null);
      }
    } catch (cause) {
      if (!silent) {
        setError(cause instanceof Error ? cause.message : "Unable to load admin console");
      }
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  }, [
    appPage,
    appSearch,
    appStatusFilter,
    auth.getAccessToken,
    complaintPage,
    complaintSearch,
    complaintStatusFilter,
    days,
    referralPage,
    referralProviderFilter,
    referralStatusFilter,
    requestOverdueOnly,
    requestPage,
    requestSearch,
    requestStatusFilter,
    userPage,
    userRoleFilter,
  ]);

  useEffect(() => {
    if (!isAuthorized) {
      return;
    }
    void loadAll();
  }, [isAuthorized, loadAll]);

  const { liveStatus, lastUpdated, markUpdated } = useLiveEvents({
    enabled: isAuthorized,
    getAccessToken: auth.getAccessToken,
    onPoll: () => loadAll({ silent: true }),
    onEvent: (event) => {
      if (event.type === "application_submitted") {
        setNotice("New provider application received.");
      } else if (event.type === "application_decided") {
        setNotice("Provider application updated.");
      } else if (event.type === "request_created") {
        setNotice("New care request arrived in admin queue.");
      } else if (event.type === "complaint_raised" || event.type === "request_overdue") {
        setNotice("Urgent escalation / overdue alert received.");
      } else if (
        event.type === "request_provider_responded" ||
        event.type === "referral_created" ||
        event.type === "referral_responded"
      ) {
        setNotice("Care request queue updated.");
      }
      void loadAll({ silent: true });
    },
  });

  async function handleRefresh() {
    await loadAll();
    markUpdated();
  }

  async function handleOpenDetail(application: ProviderApplication) {
    setDetailApplication(application);
    try {
      const fresh = await getAdminProviderApplicationDetail(application.id, auth.getAccessToken);
      setDetailApplication(fresh);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load application detail");
    }
  }

  async function handleConfirmReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!reviewModal) {
      return;
    }
    const { application, decision, notes } = reviewModal;
    const trimmedNotes = notes.trim();
    if (decision === "reject" && trimmedNotes.length < 3) {
      setReviewModal((current) =>
        current
          ? { ...current, modalError: "A rejection reason of at least 3 characters is required." }
          : null,
      );
      return;
    }

    setSavingApplicationId(application.id);
    setError(null);
    setReviewModal((current) =>
      current ? { ...current, submitting: true, modalError: null } : null,
    );

    try {
      const updated = await reviewProviderApplication(
        application.id,
        decision,
        trimmedNotes,
        auth.getAccessToken,
      );
      setReviewModal(null);
      setApplicationsPage((current) => {
        const nextItems =
          appStatusFilter === "pending_review"
            ? current.items.filter((item) => item.id !== application.id)
            : current.items.map((item) => (item.id === application.id ? updated : item));
        return {
          ...current,
          items: nextItems,
          total:
            appStatusFilter === "pending_review"
              ? Math.max(0, current.total - 1)
              : current.total,
        };
      });
      setDashboard((current) => {
        if (!current) {
          return current;
        }
        const pendingCount = Math.max(0, (current.applications.pending_review ?? 0) - 1);
        const approvedCount =
          (current.applications.approved ?? 0) + (decision === "approve" ? 1 : 0);
        const rejectedCount =
          (current.applications.rejected ?? 0) + (decision === "reject" ? 1 : 0);
        return {
          ...current,
          providers: decision === "approve" ? current.providers + 1 : current.providers,
          applications: {
            ...current.applications,
            pending_review: pendingCount,
            approved: approvedCount,
            rejected: rejectedCount,
          },
        };
      });
      setNotice(
        decision === "approve"
          ? `Approved ${application.organization_name} and notified applicant.`
          : `Rejected ${application.organization_name}.`,
      );
      await loadAll({ silent: true });
      markUpdated();
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "Unable to save decision";
      setReviewModal((current) =>
        current ? { ...current, submitting: false, modalError: message } : null,
      );
    } finally {
      setSavingApplicationId(null);
    }
  }

  async function handleDeactivateProvider(providerId: string) {
    setError(null);
    try {
      await deactivateProvider(providerId, "Deactivated by administrator", auth.getAccessToken);
      setNotice("Provider listing deactivated.");
      await loadAll();
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to deactivate provider");
    }
  }

  async function handleMarkRequestSeen(requestId: string) {
    setSavingRequestId(requestId);
    setError(null);
    try {
      await markAdminRequestSeen(requestId, auth.getAccessToken);
      await loadAll({ silent: true });
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to mark request seen");
    } finally {
      setSavingRequestId(null);
    }
  }

  async function handleApproveRequest(requestId: string) {
    setSavingRequestId(requestId);
    setError(null);
    try {
      await approveAdminRequest(requestId, "Approved by administrator.", auth.getAccessToken);
      setNotice("Care request approved and forwarded to provider.");
      await loadAll({ silent: true });
      markUpdated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to approve care request");
    } finally {
      setSavingRequestId(null);
    }
  }

  async function handleSubmitRequestAction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!requestActionModal) {
      return;
    }
    const { request, action, providerId, text } = requestActionModal;
    const trimmed = text.trim();
    if (action === "reject" && trimmed.length < 3) {
      setRequestActionModal((curr) =>
        curr ? { ...curr, modalError: "Rejection reason must be at least 3 characters." } : null,
      );
      return;
    }
    if (action === "reassign" && !providerId) {
      setRequestActionModal((curr) =>
        curr ? { ...curr, modalError: "Select a verified provider to reassign." } : null,
      );
      return;
    }
    setRequestActionModal((curr) => (curr ? { ...curr, submitting: true, modalError: null } : null));
    try {
      if (action === "reject") {
        await rejectAdminRequest(request.id, trimmed, auth.getAccessToken);
        setNotice(`Rejected request ${request.request_code ?? request.id}.`);
      } else {
        await reassignAdminRequest(request.id, providerId, trimmed, auth.getAccessToken);
        setNotice(`Reassigned request ${request.request_code ?? request.id}.`);
      }
      setRequestActionModal(null);
      await loadAll({ silent: true });
      markUpdated();
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Unable to update request";
      setRequestActionModal((curr) => (curr ? { ...curr, submitting: false, modalError: msg } : null));
    }
  }

  async function handleSubmitComplaintAction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!complaintActionModal) {
      return;
    }
    const { complaint, action, providerId, text, resolveAfterReassign } = complaintActionModal;
    const trimmed = text.trim();
    if ((action === "contact" || action === "resolve") && trimmed.length < 3) {
      setComplaintActionModal((curr) =>
        curr ? { ...curr, modalError: "Please enter at least 3 characters." } : null,
      );
      return;
    }
    if (action === "reassign" && !providerId) {
      setComplaintActionModal((curr) =>
        curr ? { ...curr, modalError: "Select a verified provider." } : null,
      );
      return;
    }
    setComplaintActionModal((curr) => (curr ? { ...curr, submitting: true, modalError: null } : null));
    try {
      if (action === "contact") {
        await contactComplaintUser(complaint.id, trimmed, auth.getAccessToken);
        setNotice("Coordinator message sent to patient.");
      } else if (action === "resolve") {
        await resolveAdminComplaint(complaint.id, trimmed, "resolved", auth.getAccessToken);
        setNotice("Complaint marked resolved.");
      } else {
        await reassignAdminComplaint(
          complaint.id,
          providerId,
          trimmed,
          resolveAfterReassign,
          auth.getAccessToken,
        );
        setNotice("Complaint request reassigned.");
      }
      setComplaintActionModal(null);
      await loadAll({ silent: true });
      markUpdated();
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Unable to perform complaint action";
      setComplaintActionModal((curr) => (curr ? { ...curr, submitting: false, modalError: msg } : null));
    }
  }

  if (auth.accountLoading || !auth.authenticated) {
    return (
      <div className="portal-shell">
        <PortalHeader title="Admin Console" description="Sign in with an administrator account." onBack={onBack} />
        <main className="portal-main">
          {auth.accountLoading ? (
            <section className="portal-card">
              <p>Loading administrator session…</p>
            </section>
          ) : (
            <SignInPrompt
              title="Sign in to view the admin console"
              body="Sign in with your administrator credentials to manage provider applications and live referral analytics."
            />
          )}
        </main>
      </div>
    );
  }

  if (!hasAdminRole) {
    return (
      <div className="portal-shell">
        <PortalHeader title="Admin Console" description="Administrator access required." onBack={onBack} />
        <main className="portal-main">
          <NoAccessPrompt title="Administrator access required" role="admin" onBack={onBack} />
        </main>
      </div>
    );
  }

  return (
    <>
      <AdminDashboardView
        onBack={onBack}
        userName={auth.userName ?? "Admin"}
        onLogout={() => void auth.logout()}
        days={days}
        onDaysChange={setDays}
        analyticsStatusFilter={analyticsStatusFilter}
        onAnalyticsStatusFilterChange={setAnalyticsStatusFilter}
        appStatusFilter={appStatusFilter}
        onAppStatusFilterChange={(value) => {
          setAppStatusFilter(value);
          setAppPage(1);
        }}
        appSearch={appSearch}
        onAppSearchChange={(value) => {
          setAppSearch(value);
          setAppPage(1);
        }}
        appPage={appPage}
        onAppPageChange={setAppPage}
        referralStatusFilter={referralStatusFilter}
        onReferralStatusFilterChange={(value) => {
          setReferralStatusFilter(value);
          setReferralPage(1);
        }}
        referralProviderFilter={referralProviderFilter}
        onReferralProviderFilterChange={(value) => {
          setReferralProviderFilter(value);
          setReferralPage(1);
        }}
        referralPage={referralPage}
        onReferralPageChange={setReferralPage}
        userRoleFilter={userRoleFilter}
        onUserRoleFilterChange={(value) => {
          setUserRoleFilter(value);
          setUserPage(1);
        }}
        userPage={userPage}
        onUserPageChange={setUserPage}
        onRefresh={() => void handleRefresh()}
        onOpenDetail={(application) => void handleOpenDetail(application)}
        onStartReview={(application, decision) =>
          setReviewModal({
            application,
            decision,
            notes: "",
            modalError: null,
            submitting: false,
          })
        }
        onDeactivateProvider={(providerId) => void handleDeactivateProvider(providerId)}
        liveStatus={liveStatus}
        lastUpdated={lastUpdated}
        savingApplicationId={savingApplicationId}
        loading={loading}
        error={error}
        notice={notice}
        publicDemo={publicDemo}
        dashboard={dashboard}
        analytics={analytics}
        applicationsPage={applicationsPage}
        referralsPage={referralsPage}
        usersPage={usersPage}
        listings={listings}
        requestsPage={requestsPage}
        requestStatusFilter={requestStatusFilter}
        onRequestStatusFilterChange={(value) => {
          setRequestStatusFilter(value);
          setRequestPage(1);
        }}
        requestSearch={requestSearch}
        onRequestSearchChange={(value) => {
          setRequestSearch(value);
          setRequestPage(1);
        }}
        requestOverdueOnly={requestOverdueOnly}
        onRequestOverdueOnlyChange={(value) => {
          setRequestOverdueOnly(value);
          setRequestPage(1);
        }}
        requestPage={requestPage}
        onRequestPageChange={setRequestPage}
        onOpenRequestDetail={(req) => setDetailRequest(req)}
        onMarkRequestSeen={(id) => void handleMarkRequestSeen(id)}
        onApproveRequest={(id) => void handleApproveRequest(id)}
        onStartRejectRequest={(req) =>
          setRequestActionModal({
            request: req,
            action: "reject",
            providerId: req.provider_id,
            text: "",
            modalError: null,
            submitting: false,
          })
        }
        onStartReassignRequest={(req) => {
          const activeVerified = listings.filter((item) => item.is_active && item.verification_status === "verified");
          setRequestActionModal({
            request: req,
            action: "reassign",
            providerId: activeVerified.find((p) => p.id !== req.provider_id)?.id ?? activeVerified[0]?.id ?? "",
            text: "",
            modalError: null,
            submitting: false,
          });
        }}
        savingRequestId={savingRequestId}
        complaintsPage={complaintsPage}
        complaintStatusFilter={complaintStatusFilter}
        onComplaintStatusFilterChange={(value) => {
          setComplaintStatusFilter(value);
          setComplaintPage(1);
        }}
        complaintSearch={complaintSearch}
        onComplaintSearchChange={(value) => {
          setComplaintSearch(value);
          setComplaintPage(1);
        }}
        complaintPage={complaintPage}
        onComplaintPageChange={setComplaintPage}
        onStartComplaintAction={(complaint, action) => {
          const activeVerified = listings.filter((item) => item.is_active && item.verification_status === "verified");
          setComplaintActionModal({
            complaint,
            action,
            providerId:
              activeVerified.find((p) => p.id !== complaint.provider_id)?.id ??
              activeVerified[0]?.id ??
              "",
            text: "",
            resolveAfterReassign: true,
            modalError: null,
            submitting: false,
          });
        }}
        headerMeta={<NotificationBell />}
      />

      {reviewModal ? (
        <div className="portal-modal-backdrop" role="dialog" aria-modal="true" aria-label="Confirm application review">
          <form className="portal-modal-card" onSubmit={(event) => void handleConfirmReview(event)}>
            <h3>
              {reviewModal.decision === "approve"
                ? `Approve ${reviewModal.application.organization_name}?`
                : `Reject ${reviewModal.application.organization_name}?`}
            </h3>
            <p className="portal-muted">
              {reviewModal.decision === "approve"
                ? "This creates or activates a verified provider profile, promotes the user role to provider, records an audit log entry, and notifies the applicant immediately."
                : "Rejecting notifies the provider applicant with the reason below so they can correct and resubmit."}
            </p>
            <label>
              {reviewModal.decision === "approve"
                ? "Verification note (optional)"
                : "Rejection reason (required)"}
              <textarea
                rows={3}
                disabled={Boolean(reviewModal.submitting)}
                required={reviewModal.decision === "reject"}
                placeholder={
                  reviewModal.decision === "reject"
                    ? "Explain what needs to be fixed before reapplying…"
                    : "Optional internal approval verification note"
                }
                value={reviewModal.notes}
                onChange={(event) =>
                  setReviewModal((current) =>
                    current ? { ...current, notes: event.target.value, modalError: null } : null,
                  )
                }
              />
            </label>
            {reviewModal.modalError ? (
              <div className="portal-error-banner" role="alert">
                <span>{reviewModal.modalError}</span>
              </div>
            ) : null}
            <div className="portal-modal-actions">
              <button
                type="button"
                className="portal-secondary-button"
                disabled={Boolean(reviewModal.submitting)}
                onClick={() => setReviewModal(null)}
              >
                Cancel
              </button>
              <button
                type="submit"
                className={reviewModal.decision === "approve" ? "portal-primary" : "portal-danger"}
                disabled={
                  Boolean(reviewModal.submitting) ||
                  (reviewModal.decision === "reject" && reviewModal.notes.trim().length < 3)
                }
              >
                {reviewModal.submitting
                  ? "Confirming…"
                  : reviewModal.decision === "approve"
                    ? "Confirm Approval"
                    : "Confirm Rejection"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {detailApplication ? (
        <div className="portal-drawer-backdrop" role="dialog" aria-modal="true" aria-label="Application details">
          <aside className="portal-drawer-card">
            <div className="portal-section-header">
              <div>
                <h3>{detailApplication.organization_name}</h3>
                <span className={`status-tag status-${detailApplication.status}`}>
                  {detailApplication.status.replaceAll("_", " ")}
                </span>
              </div>
              <button
                type="button"
                className="portal-secondary-button"
                onClick={() => setDetailApplication(null)}
              >
                Close
              </button>
            </div>
            <dl className="portal-detail-grid">
              <dt>Contact</dt>
              <dd>
                {detailApplication.contact_name} ({detailApplication.contact_email},{" "}
                {detailApplication.contact_phone})
              </dd>
              <dt>Registration</dt>
              <dd>
                {detailApplication.license_number} — {detailApplication.license_authority}
              </dd>
              <dt>Address</dt>
              <dd>
                {[
                  detailApplication.profile?.address?.street,
                  detailApplication.profile?.address?.city,
                  detailApplication.profile?.address?.state,
                  detailApplication.profile?.address?.postal_code,
                ]
                  .filter(Boolean)
                  .join(", ") || "—"}
              </dd>
              <dt>Service Radius & Pricing</dt>
              <dd>
                {detailApplication.profile?.service_area_km ?? 15} km · ₹
                {(detailApplication.profile?.pricing?.monthly_min ?? 0).toLocaleString()}–₹
                {(detailApplication.profile?.pricing?.monthly_max ?? 0).toLocaleString()}
              </dd>
              <dt>Languages</dt>
              <dd>{(detailApplication.profile?.languages ?? []).join(", ") || "—"}</dd>
              <dt>Submitted</dt>
              <dd>{formatDateTime(detailApplication.created_at)}</dd>
              {detailApplication.reviewed_at ? (
                <>
                  <dt>Reviewed</dt>
                  <dd>{formatDateTime(detailApplication.reviewed_at)}</dd>
                </>
              ) : null}
              {detailApplication.rejection_reason ? (
                <>
                  <dt>Rejection reason</dt>
                  <dd>{detailApplication.rejection_reason}</dd>
                </>
              ) : null}
            </dl>
          </aside>
        </div>
      ) : null}

      {detailRequest ? (
        <div className="portal-drawer-backdrop" role="dialog" aria-modal="true" aria-label="Request timeline details">
          <aside className="portal-drawer-card">
            <div className="portal-section-header">
              <div>
                <h3>Request {detailRequest.request_code ?? detailRequest.tracking_code}</h3>
                <span className={`status-tag status-${detailRequest.status}`}>
                  {formatRequestStatusLabel(detailRequest.status)}
                </span>
              </div>
              <button
                type="button"
                className="portal-secondary-button"
                onClick={() => setDetailRequest(null)}
              >
                Close
              </button>
            </div>
            <dl className="portal-detail-grid">
              <dt>Patient</dt>
              <dd>
                {detailRequest.patient_name} ({detailRequest.patient_phone ?? "—"}
                {detailRequest.patient_email ? `, ${detailRequest.patient_email}` : ""})
              </dd>
              <dt>Provider</dt>
              <dd>{detailRequest.provider_name ?? detailRequest.provider_id}</dd>
              <dt>Dates</dt>
              <dd>
                {detailRequest.care_start_date ?? "Flexible"}
                {detailRequest.care_end_date ? ` – ${detailRequest.care_end_date}` : ""}
              </dd>
              <dt>Summary</dt>
              <dd>{detailRequest.care_summary ?? "—"}</dd>
            </dl>
            <RequestTimeline currentStatus={detailRequest.status} events={detailRequest.events} />
          </aside>
        </div>
      ) : null}

      {requestActionModal ? (
        <div className="portal-modal-backdrop" role="dialog" aria-modal="true" aria-label="Manage care request">
          <form className="portal-modal-card" onSubmit={(ev) => void handleSubmitRequestAction(ev)}>
            <h3>
              {requestActionModal.action === "reject"
                ? `Reject request ${requestActionModal.request.request_code ?? ""}?`
                : `Reassign request ${requestActionModal.request.request_code ?? ""}`}
            </h3>
            {requestActionModal.action === "reassign" ? (
              <label>
                Target verified provider
                <select
                  required
                  value={requestActionModal.providerId}
                  onChange={(event) =>
                    setRequestActionModal((curr) =>
                      curr ? { ...curr, providerId: event.target.value, modalError: null } : null,
                    )
                  }
                >
                  <option value="">Select provider…</option>
                  {listings
                    .filter((item) => item.is_active && item.verification_status === "verified")
                    .map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} ({item.city})
                      </option>
                    ))}
                </select>
              </label>
            ) : null}
            <label>
              {requestActionModal.action === "reject"
                ? "Rejection reason (required)"
                : "Coordinator note (optional)"}
              <textarea
                rows={3}
                required={requestActionModal.action === "reject"}
                value={requestActionModal.text}
                onChange={(event) =>
                  setRequestActionModal((curr) =>
                    curr ? { ...curr, text: event.target.value, modalError: null } : null,
                  )
                }
              />
            </label>
            {requestActionModal.modalError ? (
              <div className="portal-error-banner" role="alert">
                <span>{requestActionModal.modalError}</span>
              </div>
            ) : null}
            <div className="portal-modal-actions">
              <button
                type="button"
                className="portal-secondary-button"
                disabled={requestActionModal.submitting}
                onClick={() => setRequestActionModal(null)}
              >
                Cancel
              </button>
              <button
                type="submit"
                className={requestActionModal.action === "reject" ? "portal-danger" : "portal-primary"}
                disabled={requestActionModal.submitting}
              >
                {requestActionModal.submitting ? "Saving…" : "Confirm"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {complaintActionModal ? (
        <div className="portal-modal-backdrop" role="dialog" aria-modal="true" aria-label="Manage emergency complaint">
          <form className="portal-modal-card" onSubmit={(ev) => void handleSubmitComplaintAction(ev)}>
            <h3>
              {complaintActionModal.action === "contact"
                ? `Message user for ${complaintActionModal.complaint.request_code ?? ""}`
                : complaintActionModal.action === "resolve"
                  ? `Resolve complaint for ${complaintActionModal.complaint.request_code ?? ""}`
                  : `Reassign complaint ${complaintActionModal.complaint.request_code ?? ""}`}
            </h3>
            {complaintActionModal.action === "reassign" ? (
              <>
                <label>
                  Target verified provider
                  <select
                    required
                    value={complaintActionModal.providerId}
                    onChange={(event) =>
                      setComplaintActionModal((curr) =>
                        curr ? { ...curr, providerId: event.target.value, modalError: null } : null,
                      )
                    }
                  >
                    <option value="">Select provider…</option>
                    {listings
                      .filter((item) => item.is_active && item.verification_status === "verified")
                      .map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name} ({item.city})
                        </option>
                      ))}
                  </select>
                </label>
                <label style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                  <input
                    type="checkbox"
                    checked={complaintActionModal.resolveAfterReassign}
                    onChange={(event) =>
                      setComplaintActionModal((curr) =>
                        curr ? { ...curr, resolveAfterReassign: event.target.checked } : null,
                      )
                    }
                  />
                  Mark complaint resolved after reassigning
                </label>
              </>
            ) : null}
            <label>
              {complaintActionModal.action === "contact"
                ? "Message to patient (required)"
                : complaintActionModal.action === "resolve"
                  ? "Resolution note (required)"
                  : "Note (optional)"}
              <textarea
                rows={3}
                required={complaintActionModal.action !== "reassign"}
                value={complaintActionModal.text}
                onChange={(event) =>
                  setComplaintActionModal((curr) =>
                    curr ? { ...curr, text: event.target.value, modalError: null } : null,
                  )
                }
              />
            </label>
            {complaintActionModal.modalError ? (
              <div className="portal-error-banner" role="alert">
                <span>{complaintActionModal.modalError}</span>
              </div>
            ) : null}
            <div className="portal-modal-actions">
              <button
                type="button"
                className="portal-secondary-button"
                disabled={complaintActionModal.submitting}
                onClick={() => setComplaintActionModal(null)}
              >
                Cancel
              </button>
              <button type="submit" className="portal-primary" disabled={complaintActionModal.submitting}>
                {complaintActionModal.submitting ? "Saving…" : "Submit"}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </>
  );
}

export default AdminDashboardPage;
