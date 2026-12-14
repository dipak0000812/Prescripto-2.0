import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { rolldown } from "rolldown";

const frontendDir = path.resolve(
  new URL("..", import.meta.url).pathname.replace(/^\/([A-Z]:)/, "$1"),
);

async function loadFrontendModule(relativeEntry) {
  const tempDir = await mkdtemp(path.join(os.tmpdir(), "zenkai-fe-p8-test-"));
  const outFile = path.join(tempDir, "bundle.mjs");
  const bundle = await rolldown({
    input: path.join(frontendDir, relativeEntry),
    external: ["react", "react-dom", "react-dom/client", "react/jsx-runtime"],
    moduleTypes: { ".css": "empty" },
  });
  await bundle.write({
    file: outFile,
    format: "esm",
    codeSplitting: false,
    paths: {
      react: import.meta.resolve("react"),
      "react/jsx-runtime": import.meta.resolve("react/jsx-runtime"),
      "react-dom": import.meta.resolve("react-dom"),
      "react-dom/client": import.meta.resolve("react-dom/client"),
    },
  });
  await bundle.close();
  const mod = await import(`file:///${outFile.replaceAll("\\", "/")}`);
  return {
    mod,
    cleanup: () => rm(tempDir, { recursive: true, force: true }),
  };
}

test("Phase 8 routing supports patient dashboard, public provider profiles, role isolation, and selection return", async () => {
  const { mod, cleanup } = await loadFrontendModule("src/routing.ts");
  try {
    assert.equal(mod.parseRoute("/dashboard", ""), "dashboard");
    assert.equal(mod.parseRoute("/providers", ""), "providers");
    assert.equal(mod.parseRoute("/providers/prov-123", ""), "providerProfile");
    assert.equal(mod.parseProviderIdFromPath("/providers/prov-123"), "prov-123");
    assert.equal(
      mod.routeToPath("providerProfile", { providerId: "prov-123" }),
      "/providers/prov-123",
    );

    assert.equal(
      mod.routeForAuthenticatedUser({
        roles: ["patient"],
        permissions: ["create:care_requests", "read:own_care_requests"],
      }),
      "dashboard",
    );
    assert.equal(
      mod.resolvePostAuthRoute(
        "providerProfile",
        { roles: ["patient"], permissions: ["create:care_requests"] },
        { preserveSelectionRoute: true },
      ),
      "providerProfile",
    );
    assert.equal(
      mod.resolvePostAuthRoute("landing", {
        roles: ["patient"],
        permissions: ["create:care_requests"],
      }),
      "dashboard",
    );

    assert.equal(
      mod.hasRouteAccess("dashboard", { roles: ["patient"], permissions: [] }),
      true,
    );
    assert.equal(
      mod.hasRouteAccess("dashboard", { roles: ["provider"], permissions: [] }),
      false,
    );
    assert.equal(
      mod.hasRouteAccess("provider", { roles: ["patient"], permissions: [] }),
      false,
    );
    assert.equal(
      mod.hasRouteAccess("admin", { roles: ["patient"], permissions: [] }),
      false,
    );
  } finally {
    await cleanup();
  }
});

test("Phase 8 api client targets patient, provider profile, waitlist, complaint, and queue endpoints", async () => {
  const calls = [];
  const originalFetch = globalThis.fetch;
  globalThis.window = { __ZENKAI_CONFIG__: { apiBaseUrl: "", publicDemo: false } };
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method ?? "GET", body: init.body });
    return new Response(
      JSON.stringify({ id: "req-1", items: [], total: 0, page: 1, page_size: 20, total_pages: 1 }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };
  const { mod, cleanup } = await loadFrontendModule("src/api.ts");
  try {
    const token = async () => "tok-p8";
    await mod.authPatientSignup({
      email: "family@example.in",
      password: "StrongPassword123!",
      full_name: "Meera Nair",
    });
    await mod.listPublicProviders({ city: "Pune", q: "Nursing" });
    await mod.getPublicProviderProfile("prov-1", { start_date: "2026-12-20" });
    await mod.createCareRequest(
      {
        provider_id: "prov-1",
        care_start_date: "2026-12-20",
        care_summary: "Daily post-stroke care",
        consent_to_share: true,
        patient_name: "Ramesh Nair",
        patient_phone: "+919822001122",
      },
      token,
    );
    await mod.raiseCareRequestComplaint("req-1", "Delayed response beyond 72h", token);
    await mod.joinProviderWaitlist("prov-1", { care_start_date: "2026-12-20" }, token);
    await mod.approveAdminRequest("req-1", "Verified", token);
    await mod.resolveAdminComplaint("comp-1", "Reassigned provider", "resolved", token);
    await mod.respondToProviderRequest("req-1", "accept", "Confirmed slot", token);
    await mod.markAllNotificationsRead(token);

    assert.equal(calls[0].url, "/auth/patient/signup");
    assert.equal(calls[1].url, "/providers/public?q=Nursing&city=Pune");
    assert.equal(calls[2].url, "/providers/prov-1/public?start_date=2026-12-20");
    assert.equal(calls[3].url, "/requests");
    assert.equal(calls[3].method, "POST");
    assert.equal(calls[4].url, "/requests/req-1/complaint");
    assert.equal(calls[5].url, "/providers/prov-1/waitlist");
    assert.equal(calls[6].url, "/admin/requests/req-1/approve");
    assert.equal(calls[7].url, "/admin/complaints/comp-1/resolve");
    assert.equal(calls[8].url, "/provider/requests/req-1/respond");
    assert.equal(calls[9].url, "/notifications/read-all");
  } finally {
    globalThis.fetch = originalFetch;
    delete globalThis.window;
    await cleanup();
  }
});

test("Phase 8 views render RequestTimeline, PublicProviderProfile, PatientDashboard, and Admin queues cleanly", async () => {
  const [
    { mod: timelineMod, cleanup: cleanTimeline },
    { mod: dirMod, cleanup: cleanDir },
    { mod: patientMod, cleanup: cleanPatient },
  ] = await Promise.all([
    loadFrontendModule("src/RequestTimeline.tsx"),
    loadFrontendModule("src/ProviderDirectoryPage.tsx"),
    loadFrontendModule("src/PatientDashboard.tsx"),
  ]);
  try {
    const timelineHtml = renderToStaticMarkup(
      React.createElement(timelineMod.RequestTimeline, {
        currentStatus: "approved_by_admin",
        events: [
          {
            id: "ev-1",
            event: "submitted",
            from_status: null,
            to_status: "submitted",
            actor_role: "patient",
            actor_id: "local|p-1",
            notes: "Initial request",
            created_at: "2026-12-10T10:00:00Z",
          },
          {
            id: "ev-2",
            event: "approved_by_admin",
            from_status: "seen_by_admin",
            to_status: "approved_by_admin",
            actor_role: "admin",
            actor_id: "local|adm-1",
            notes: "Verified registration",
            created_at: "2026-12-11T10:00:00Z",
          },
        ],
      }),
    );
    assert.match(timelineHtml, /submitted/);
    assert.match(timelineHtml, /Verified registration/);
    assert.match(timelineHtml, /patient/i);

    const bookedProvider = {
      id: "prov-booked",
      name: "Karve Elder Sanctuary",
      provider_type: "home_care",
      bio: "24x7 trained nurses in Pune.",
      service_areas: ["Kothrud", "Karve Nagar"],
      service_area_km: 15,
      address: { street: "Karve Rd", city: "Pune", state: "MH", postal_code: "411038" },
      care_levels: ["post_stroke"],
      supports: { mobility: true },
      pricing: { monthly_min: 22000, monthly_max: 34000 },
      payment_options: ["monthly"],
      languages: ["Marathi", "English"],
      amenities: ["Wheelchair ramp"],
      availability: { status: "accepting_referrals" },
      contact_email: "care@karve.in",
      verified_badge: true,
      verified_at: "2026-12-01T10:00:00Z",
      capacity: 1,
      active_bookings: 1,
      availability_status: "booked_until",
      booked_until: "2026-12-28",
    };

    const profileHtml = renderToStaticMarkup(
      React.createElement(dirMod.ProviderProfileView, {
        provider: bookedProvider,
        startDate: "2026-12-22",
        endDate: "2026-12-25",
        onStartDateChange: () => {},
        onEndDateChange: () => {},
        careSummary: "",
        onCareSummaryChange: () => {},
        patientName: "",
        onPatientNameChange: () => {},
        patientPhone: "",
        onPatientPhoneChange: () => {},
        patientEmail: "",
        onPatientEmailChange: () => {},
        consentChecked: false,
        onConsentChange: () => {},
        onSubmitRequest: () => {},
        onJoinWaitlist: () => {},
        onBrowseOtherProviders: () => {},
        submitting: false,
        joiningWaitlist: false,
        authenticatedAsPatient: false,
        error: null,
        waitlistSuccess: null,
        createdRequest: null,
        onGoToDashboard: () => {},
        onTrackCode: () => {},
        onBack: () => {},
      }),
    );
    assert.match(profileHtml, /Karve Elder Sanctuary/);
    assert.match(profileHtml, /Verified/);
    assert.match(profileHtml, /Booked until 2026-12-28/);
    assert.match(profileHtml, /mailto:care@karve\.in/);
    assert.match(profileHtml, /Join waitlist/);
    assert.match(profileHtml, /Contact provider/);

    const patientHtml = renderToStaticMarkup(
      React.createElement(patientMod.PatientDashboardView, {
        onBack: () => {},
        onBrowseProviders: () => {},
        onOpenProviderProfile: () => {},
        onTrackCode: () => {},
        userName: "Asha Nair",
        onLogout: () => {},
        liveStatus: "live",
        lastUpdated: "2026-12-14T10:00:00Z",
        loading: false,
        error: null,
        notice: null,
        publicDemo: false,
        requests: [
          {
            id: "req-72h",
            request_code: "ZK-2026-000123",
            tracking_code: "ZNK-AABBCC11",
            provider_id: "prov-1",
            provider_name: "Seva Pune Care",
            provider_email: "seva@example.in",
            status: "sent_to_provider",
            care_start_date: "2026-12-20",
            care_end_date: "2026-12-25",
            care_summary: "Home physiotherapy and nursing",
            patient_name: "Asha Nair",
            patient_phone: "+919822001122",
            patient_email: "asha@example.in",
            availability_warning: null,
            submitted_at: "2026-12-10T10:00:00Z",
            updated_at: "2026-12-10T10:00:00Z",
            responded_at: null,
            seen_by_admin_at: null,
            admin_decided_at: null,
            admin_decision_reason: null,
            seen_by_provider_at: null,
            flagged_overdue_at: null,
            can_withdraw: true,
            can_complain: true,
            events: [],
          },
        ],
        complaints: [],
        waitlists: [],
        notifications: [],
        unreadNotifications: 0,
        profileForm: {
          patient_name: "Asha Nair",
          phone: "+919822001122",
          city: "Pune",
          postal_code: "411004",
          care_recipient_age: "76",
          relationship: "Daughter",
          medical_notes: "Post-stroke recovery",
        },
        onProfileChange: () => {},
        onSaveProfile: () => {},
        savingProfile: false,
        onRefresh: () => {},
        onCopyCode: () => {},
        copiedCode: null,
        onWithdrawRequest: () => {},
        onOpenComplaintModal: () => {},
        onCancelWaitlist: () => {},
        onMarkNotificationRead: () => {},
        onMarkAllNotificationsRead: () => {},
      }),
    );
    assert.match(patientHtml, /ZK-2026-000123/);
    assert.match(patientHtml, /Copy/);
    assert.match(patientHtml, /Raise emergency complaint/);
    assert.doesNotMatch(patientHtml, /Simulated data/);
  } finally {
    await cleanTimeline();
    await cleanDir();
    await cleanPatient();
  }
});

test("Phase 8 Admin/Provider MVP request queues, Complaints UI, Track ZK lookup, and friendly NoAccess render properly", async () => {
  const [
    { mod: adminMod, cleanup: cleanAdmin },
    { mod: provMod, cleanup: cleanProv },
    { mod: portalMod, cleanup: cleanPortal },
    { mod: trackMod, cleanup: cleanTrack },
  ] = await Promise.all([
    loadFrontendModule("src/AdminDashboard.tsx"),
    loadFrontendModule("src/ProviderDashboard.tsx"),
    loadFrontendModule("src/PortalPages.tsx"),
    loadFrontendModule("src/TrackRequestPage.tsx"),
  ]);
  try {
    const emptyPg = { items: [], total: 0, page: 1, page_size: 20, total_pages: 1 };
    const sampleReq = {
      id: "req-999",
      request_code: "ZK-2026-000999",
      tracking_code: "ZNK-99999999",
      provider_id: "prov-1",
      provider_name: "Seva Pune Care",
      provider_email: "seva@example.in",
      status: "submitted",
      care_start_date: "2026-12-20",
      care_end_date: "2026-12-25",
      care_summary: "Daily nurse check-in",
      patient_name: "Meera Nair",
      patient_phone: "+919822001122",
      patient_email: "meera@example.in",
      availability_warning: null,
      submitted_at: "2026-12-14T10:00:00Z",
      updated_at: "2026-12-14T10:00:00Z",
      responded_at: null,
      seen_by_admin_at: null,
      admin_decided_at: null,
      admin_decision_reason: null,
      seen_by_provider_at: null,
      flagged_overdue_at: null,
      can_withdraw: true,
      can_complain: false,
      events: [],
    };
    const adminHtml = renderToStaticMarkup(
      React.createElement(adminMod.AdminDashboardView, {
        onBack: () => {},
        days: 30,
        onDaysChange: () => {},
        analyticsStatusFilter: "all",
        onAnalyticsStatusFilterChange: () => {},
        appStatusFilter: "all",
        onAppStatusFilterChange: () => {},
        appSearch: "",
        onAppSearchChange: () => {},
        appPage: 1,
        onAppPageChange: () => {},
        referralStatusFilter: "all",
        onReferralStatusFilterChange: () => {},
        referralProviderFilter: "",
        onReferralProviderFilterChange: () => {},
        referralPage: 1,
        onReferralPageChange: () => {},
        userRoleFilter: "all",
        onUserRoleFilterChange: () => {},
        userPage: 1,
        onUserPageChange: () => {},
        onRefresh: () => {},
        onOpenDetail: () => {},
        onStartReview: () => {},
        liveStatus: "live",
        lastUpdated: "2026-12-14T10:00:00Z",
        savingApplicationId: null,
        loading: false,
        error: null,
        publicDemo: false,
        dashboard: {
          total_users: 5,
          patients: 2,
          providers: 2,
          provider_counts: { verified: 2, active: 2, inactive: 0, demo: 0, total: 2 },
          applications: { pending_review: 0, approved: 2, rejected: 0 },
          referrals: { submitted: 1 },
          new_providers_7d: 1,
          new_providers_30d: 2,
          new_referrals_7d: 1,
          new_referrals_30d: 1,
          acceptance_rate: 0,
          open_complaints: 1,
          overdue_requests: 1,
          signups_by_day: [],
          referrals_by_day: [],
        },
        analytics: null,
        applicationsPage: emptyPg,
        referralsPage: emptyPg,
        usersPage: emptyPg,
        listings: [],
        requestsPage: { ...emptyPg, items: [sampleReq], total: 1 },
        onApproveRequest: () => {},
        onStartRejectRequest: () => {},
        onStartReassignRequest: () => {},
        complaintsPage: {
          ...emptyPg,
          total: 1,
          items: [
            {
              id: "comp-1",
              referral_id: "req-999",
              request_code: "ZK-2026-000999",
              tracking_code: "ZNK-99999999",
              provider_id: "prov-1",
              provider_name: "Seva Pune Care",
              reassigned_provider_id: null,
              reassigned_provider_name: null,
              user_subject: "local|p-1",
              patient_name: "Meera Nair",
              patient_phone: "+919822001122",
              patient_email: "meera@example.in",
              reason: "Delayed response beyond 72 hours",
              status: "open",
              resolution_note: null,
              resolved_by: null,
              resolved_at: null,
              request_status: "complaint_raised",
              request_submitted_at: "2026-12-10T10:00:00Z",
              care_start_date: "2026-12-20",
              care_end_date: "2026-12-25",
              created_at: "2026-12-13T12:00:00Z",
              updated_at: "2026-12-13T12:00:00Z",
            },
          ],
        },
        onStartComplaintAction: () => {},
      }),
    );
    assert.match(adminHtml, /ZK-2026-000999/);
    assert.match(adminHtml, /Open Complaints/);
    assert.match(adminHtml, /Delayed response beyond 72 hours/);

    const provHtml = renderToStaticMarkup(
      React.createElement(provMod.ProviderDashboardView, {
        applications: [
          {
            id: "app-ok",
            organization_name: "Seva Pune Care",
            contact_name: "Meera",
            contact_email: "seva@example.in",
            contact_phone: "+919822001122",
            website: null,
            license_number: "MH-1",
            license_authority: "MNC",
            profile: {
              provider_type: "home_care",
              address: { street: "FC", city: "Pune", state: "MH", postal_code: "411004" },
              service_area_km: 15,
              care_levels: [],
              supports: {},
              pricing: { monthly_min: 18000, monthly_max: 28000 },
              payment_options: [],
              languages: ["English"],
              amenities: [],
              availability: { status: "accepting_referrals" },
            },
            status: "approved",
            review_notes: null,
            provider_id: "prov-1",
            created_at: "2026-12-10T10:00:00Z",
          },
        ],
        referrals: [],
        careRequests: [{ ...sampleReq, status: "sent_to_provider" }],
        onRespondRequest: () => {},
        onMarkRequestSeen: () => {},
        onRequestNoteChange: () => {},
        notifications: [],
        unreadNotifications: 0,
        referralNotes: {},
        onReferralNoteChange: () => {},
        onRespondReferral: () => {},
        onMarkRead: () => {},
        onRefresh: () => {},
        respondingId: null,
        showForm: false,
        onToggleForm: () => {},
        formContent: null,
        loading: false,
        error: null,
        liveStatus: "live",
        lastUpdated: "2026-12-14T10:00:00Z",
        publicDemo: false,
      }),
    );
    assert.match(provHtml, /Care Requests Queue/);
    assert.match(provHtml, /ZK-2026-000999/);
    assert.match(provHtml, /Accept request/);

    const noAccessHtml = renderToStaticMarkup(
      React.createElement(portalMod.NoAccessPrompt, {
        title: "Patient role required",
        role: "patient",
        onBack: () => {},
      }),
    );
    assert.match(noAccessHtml, /does not have patient access/i);
    assert.doesNotMatch(noAccessHtml, /\b403\b/);

    const trackHtml = renderToStaticMarkup(
      React.createElement(trackMod.TrackRequestView, {
        codeInput: "ZK-2026-000999",
        onCodeInputChange: () => {},
        onLookup: () => {},
        onBack: () => {},
        loading: false,
        error: null,
        result: {
          tracking_code: "ZNK-99999999",
          request_code: "ZK-2026-000999",
          status: "submitted",
          raw_status: "sent_to_provider",
          provider_name: "Seva Pune Care",
          submitted_at: "2026-12-14T10:00:00Z",
          updated_at: "2026-12-14T11:00:00Z",
          responded_at: null,
          timeline: [{ status: "sent_to_provider", actor_role: "admin", timestamp: "2026-12-14T11:00:00Z" }],
        },
      }),
    );
    assert.match(trackHtml, /ZK-2026-000999/);
    assert.match(trackHtml, /Sent to provider/);
  } finally {
    await cleanAdmin();
    await cleanProv();
    await cleanPortal();
    await cleanTrack();
  }
});
