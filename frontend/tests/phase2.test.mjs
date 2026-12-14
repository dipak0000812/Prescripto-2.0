import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { rolldown } from "rolldown";

const frontendDir = path.resolve(new URL("..", import.meta.url).pathname.replace(/^\/([A-Z]:)/, "$1"));

async function loadFrontendModule(relativeEntry) {
  const tempDir = await mkdtemp(path.join(os.tmpdir(), "zenkai-fe-test-"));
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

test("provider signup, login, and role routing redirect cleanly without leaving users on /", async () => {
  const { mod, cleanup } = await loadFrontendModule("src/routing.ts");
  try {
    assert.equal(mod.parseRoute("/provider", ""), "provider");
    assert.equal(mod.parseRoute("/admin", ""), "admin");
    assert.equal(mod.parseRoute("/track", "?code=ZNK-ABCD1234"), "track");
    assert.equal(mod.parseRoute("/care", ""), "care");
    assert.equal(mod.parseRoute("/", "?portal=provider"), "provider");

    assert.equal(
      mod.routeForAuthenticatedUser({ roles: ["provider_applicant"], permissions: [] }),
      "provider",
    );
    assert.equal(
      mod.routeForAuthenticatedUser({ roles: ["provider"], permissions: [] }),
      "provider",
    );
    assert.equal(
      mod.routeForAuthenticatedUser({
        roles: ["admin"],
        permissions: ["view:admin_dashboard"],
      }),
      "admin",
    );
    assert.equal(
      mod.resolvePostAuthRoute("care", {
        roles: ["provider_applicant"],
        permissions: [],
      }),
      "provider",
    );
    assert.equal(
      mod.resolvePostAuthRoute("landing", {
        roles: ["provider"],
        permissions: [],
      }),
      "provider",
    );

    assert.equal(
      mod.hasRouteAccess("admin", { roles: ["provider"], permissions: [] }),
      false,
    );
    assert.equal(
      mod.hasRouteAccess("provider", {
        roles: ["admin"],
        permissions: ["view:admin_dashboard"],
      }),
      false,
    );
  } finally {
    await cleanup();
  }
});

test("no patient login, patient signup, or patient dashboard UI exists", async () => {
  const [appSource, landingSource, authSource, portalSource] = await Promise.all([
    readFile(path.join(frontendDir, "src/App.tsx"), "utf8"),
    readFile(path.join(frontendDir, "src/LandingPage.tsx"), "utf8"),
    readFile(path.join(frontendDir, "src/auth.tsx"), "utf8"),
    readFile(path.join(frontendDir, "src/PortalPages.tsx"), "utf8"),
  ]);

  const combined = [appSource, landingSource, authSource, portalSource].join("\n");
  assert.doesNotMatch(
    combined,
    /PatientDashboardPage|Create patient account|Patient \/ Family|Looking for elder care|Returning family\? Resume|getPatientProfile|savePatientProfile/,
  );
  assert.match(authSource, /type SignupRole = "provider_applicant"/);
  assert.match(landingSource, /Create provider account/);
  assert.match(landingSource, /Track Request/);
});

test("api calls invoke Phase 1 endpoints for approve, reject, provider response, and tracking", async () => {
  const calls = [];
  const originalFetch = globalThis.fetch;
  globalThis.window = { __ZENKAI_CONFIG__: { apiBaseUrl: "", publicDemo: false } };
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method ?? "GET", body: init.body });
    return new Response(JSON.stringify({ id: "app-1", status: "ok", items: [], total: 0 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };
  const { mod, cleanup } = await loadFrontendModule("src/api.ts");
  try {
    const token = async () => "token-123";
    await mod.submitProviderApplication({ organization_name: "Care" }, token);
    await mod.getMyProviderApplications(token);
    await mod.reviewProviderApplication("app-1", "approve", "Checked MH-123 registration.", token);
    await mod.reviewProviderApplication("app-1", "reject", "License invalid", token);
    await mod.respondToProviderReferral("ref-1", "accept", "Can start tomorrow morning.", token);
    await mod.getAdminAnalytics(token, 30);
    await mod.getRequestStatus("ZNK-ABCD1234");

    assert.equal(calls[0].url, "/providers");
    assert.equal(calls[0].method, "POST");
    assert.equal(calls[1].url, "/providers/mine");
    assert.equal(calls[2].url, "/admin/provider-applications/app-1/approve");
    assert.equal(calls[3].url, "/admin/provider-applications/app-1/reject");
    assert.equal(JSON.parse(calls[3].body).reason, "License invalid");
    assert.equal(calls[4].url, "/provider/referrals/ref-1/respond");
    assert.deepEqual(JSON.parse(calls[4].body), {
      decision: "accept",
      note: "Can start tomorrow morning.",
    });
    assert.equal(calls[5].url, "/admin/analytics?days=30");
    assert.equal(calls[6].url, "/requests/status?code=ZNK-ABCD1234");
  } finally {
    globalThis.fetch = originalFetch;
    delete globalThis.window;
    await cleanup();
  }
});

test("AdminDashboardView renders API data, empty state, error retry state, and demo banner gating", async () => {
  const { mod, cleanup } = await loadFrontendModule("src/AdminDashboard.tsx");
  try {
    const baseProps = {
      onBack: () => {},
      userName: "Zenkai Admin",
      onLogout: () => {},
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
      lastUpdated: "2026-12-14T05:00:00Z",
      savingApplicationId: null,
      loading: false,
      error: null,
      publicDemo: false,
      dashboard: {
        total_users: 4,
        patients: 0,
        providers: 2,
        provider_counts: { verified: 2, active: 2, inactive: 0, demo: 0, total: 2 },
        applications: { pending_review: 1, approved: 2, rejected: 0 },
        referrals: { pending_provider_response: 1, provider_accepted: 3 },
        new_providers_7d: 1,
        new_providers_30d: 2,
        new_referrals_7d: 2,
        new_referrals_30d: 4,
        acceptance_rate: 100.0,
        signups_by_day: [],
        referrals_by_day: [],
      },
      analytics: null,
      applicationsPage: {
        items: [
          {
            id: "app-42",
            organization_name: "Seva Pune Care",
            contact_name: "Dr. Meera",
            contact_email: "meera@seva.in",
            contact_phone: "+919822001122",
            website: null,
            license_number: "MH-9988",
            license_authority: "MNC",
            profile: {
              provider_type: "home_care",
              address: { street: "FC Rd", city: "Pune", state: "MH", postal_code: "411004" },
              service_area_km: 15,
              care_levels: [],
              supports: {},
              pricing: { monthly_min: 18000, monthly_max: 30000 },
              payment_options: [],
              languages: ["Marathi"],
              amenities: [],
              availability: { status: "accepting_referrals" },
            },
            status: "pending_review",
            review_notes: null,
            rejection_reason: null,
            reviewed_by: null,
            reviewed_at: null,
            provider_id: null,
            created_at: "2026-12-14T04:00:00Z",
            updated_at: null,
          },
        ],
        total: 1,
        page: 1,
        page_size: 20,
        total_pages: 1,
      },
      referralsPage: { items: [], total: 0, page: 1, page_size: 20, total_pages: 1 },
      usersPage: { items: [], total: 0, page: 1, page_size: 20, total_pages: 1 },
      listings: [],
    };

    const htmlPopulated = renderToStaticMarkup(
      React.createElement(mod.AdminDashboardView, baseProps),
    );
    assert.match(htmlPopulated, /Seva Pune Care/);
    assert.match(htmlPopulated, /Live/);
    assert.doesNotMatch(htmlPopulated, /Simulated data/);

    const htmlEmptyAndError = renderToStaticMarkup(
      React.createElement(mod.AdminDashboardView, {
        ...baseProps,
        error: "Network error",
        applicationsPage: { items: [], total: 0, page: 1, page_size: 20, total_pages: 1 },
        publicDemo: true,
      }),
    );
    assert.match(htmlEmptyAndError, /No applications yet/);
    assert.match(htmlEmptyAndError, /Retry/);
    assert.doesNotMatch(htmlEmptyAndError, /Simulated data|Evaluation mode is active/);
  } finally {
    await cleanup();
  }
});

test("ProviderDashboardView renders status cards, empty state, and error retry state", async () => {
  const { mod, cleanup } = await loadFrontendModule("src/ProviderDashboard.tsx");
  try {
    const htmlPending = renderToStaticMarkup(
      React.createElement(mod.ProviderDashboardView, {
        applications: [
          {
            id: "app-1",
            organization_name: "Karve Care",
            contact_name: "Kavita",
            contact_email: "k@karve.in",
            contact_phone: "+919822112233",
            website: null,
            license_number: "MH-101",
            license_authority: "MNC",
            profile: {
              provider_type: "home_care",
              address: { street: "Karve", city: "Pune", state: "MH", postal_code: "411052" },
              service_area_km: 10,
              care_levels: [],
              supports: {},
              pricing: { monthly_min: 15000, monthly_max: 25000 },
              payment_options: [],
              languages: ["Marathi"],
              amenities: [],
              availability: { status: "accepting_referrals" },
            },
            status: "rejected",
            review_notes: "License mismatch",
            rejection_reason: "License mismatch",
            reviewed_by: "admin",
            reviewed_at: "2026-12-14T05:00:00Z",
            provider_id: null,
            created_at: "2026-12-14T04:00:00Z",
            updated_at: null,
          },
        ],
        referrals: [],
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
        error: "Unable to sync",
        liveStatus: "live",
        lastUpdated: "2026-12-14T05:00:00Z",
        publicDemo: false,
      }),
    );
    assert.match(htmlPending, /Karve Care/);
    assert.match(htmlPending, /License mismatch/);
    assert.match(htmlPending, /Retry/);
  } finally {
    await cleanup();
  }
});

test("LandingPage hides demo controls when publicDemo is false and TrackRequestView shows timeline", async () => {
  const [{ mod: landingMod, cleanup: cleanLanding }, { mod: trackMod, cleanup: cleanTrack }] =
    await Promise.all([
      loadFrontendModule("src/LandingPage.tsx"),
      loadFrontendModule("src/TrackRequestPage.tsx"),
    ]);
  try {
    const landingLive = renderToStaticMarkup(
      React.createElement(landingMod.LandingPage, {
        onStartCare: () => {},
        onTrackRequest: () => {},
        publicDemo: false,
        onProviderApply: () => {},
        onStaffPortal: () => {},
        onAdminDashboard: () => {},
        onLogin: () => {},
        onProviderSignup: () => {},
        showStaffPortal: false,
        showProviderDashboard: false,
        showAdminDashboard: false,
        showSignOut: false,
        authLoading: false,
        accountError: null,
        userName: null,
        onLogout: () => {},
      }),
    );
    assert.match(landingLive, /Create provider account/);
    assert.match(landingLive, /Track Request/);
    assert.doesNotMatch(landingLive, /Watch Guided Demo|Run Live Demo|Simulated data/);

    const landingDemo = renderToStaticMarkup(
      React.createElement(landingMod.LandingPage, {
        onStartCare: () => {},
        onTrackRequest: () => {},
        onRunDemo: () => {},
        publicDemo: true,
        onProviderApply: () => {},
        onStaffPortal: () => {},
        onAdminDashboard: () => {},
        onLogin: () => {},
        onProviderSignup: () => {},
        showStaffPortal: false,
        showProviderDashboard: false,
        showAdminDashboard: false,
        showSignOut: false,
        authLoading: false,
        accountError: null,
        userName: null,
        onLogout: () => {},
      }),
    );
    assert.doesNotMatch(landingDemo, /Simulated data|Evaluation mode is active|Fictional details/);
    assert.match(landingDemo, /Watch Guided Demo/);

    const trackHtml = renderToStaticMarkup(
      React.createElement(trackMod.TrackRequestView, {
        codeInput: "ZNK-12345678",
        onCodeInputChange: () => {},
        onLookup: () => {},
        onBack: () => {},
        loading: false,
        error: null,
        result: {
          tracking_code: "ZNK-12345678",
          status: "accepted",
          raw_status: "provider_accepted",
          provider_name: "Seva Pune Care",
          submitted_at: "2026-12-14T04:00:00Z",
          updated_at: "2026-12-14T05:00:00Z",
          responded_at: "2026-12-14T05:00:00Z",
          timeline: [{ status: "provider_accepted", timestamp: "2026-12-14T05:00:00Z" }],
        },
      }),
    );
    assert.match(trackHtml, /ZNK-12345678/);
    assert.match(trackHtml, /Accepted by provider/);
    assert.match(trackHtml, /Seva Pune Care/);
  } finally {
    await cleanLanding();
    await cleanTrack();
  }
});

test("AuthModal never pre-populates another email or personal name placeholder and clears state on mode switch", async () => {
  const [{ mod: authMod, cleanup }, authSource] = await Promise.all([
    loadFrontendModule("src/auth.tsx"),
    readFile(path.join(frontendDir, "src/auth.tsx"), "utf8"),
  ]);
  try {
    const loginHtml = renderToStaticMarkup(
      React.createElement(authMod.AuthModal, {
        open: true,
        mode: "login",
        onModeChange: () => {},
        onClose: () => {},
        onSubmitLogin: async () => {},
        onSubmitSignup: async () => {},
      }),
    );
    assert.match(loginHtml, /autoComplete="off"/);
    assert.doesNotMatch(loginHtml, /Dr\. Meera Joshi|meerajoshi|admin@zenkai/);

    const signupHtml = renderToStaticMarkup(
      React.createElement(authMod.AuthModal, {
        open: true,
        mode: "signup",
        onModeChange: () => {},
        onClose: () => {},
        onSubmitLogin: async () => {},
        onSubmitSignup: async () => {},
      }),
    );
    assert.doesNotMatch(signupHtml, /Dr\. Meera Joshi|meerajoshi|admin@zenkai/);
    assert.match(authSource, /key=\{`\$\{modalSessionKey\}-\$\{modalMode\}`\}/);
    assert.match(authSource, /if \(logoutPromiseRef\.current\)/);
    assert.match(authSource, /authEpochRef\.current !== expiredEpoch/);
  } finally {
    await cleanup();
  }
});

test("fetchAuthMe forwards explicit Bearer token to prevent cross-tab cookie overwrite", async () => {
  const capturedHeaders = [];
  const originalFetch = globalThis.fetch;
  globalThis.window = { __ZENKAI_CONFIG__: { apiBaseUrl: "", publicDemo: false } };
  globalThis.fetch = async (_url, init = {}) => {
    capturedHeaders.push(new Headers(init.headers).get("Authorization"));
    return new Response(
      JSON.stringify({
        subject: "local|prov-1",
        email: "prov@zenkai.care",
        name: "Prov",
        roles: ["provider"],
        permissions: ["submit:provider_application"],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };
  const { mod, cleanup } = await loadFrontendModule("src/api.ts");
  try {
    await mod.fetchAuthMe("prov-jwt-token");
    await mod.fetchAuthMe(mod.COOKIE_AUTH_TOKEN);
    assert.equal(capturedHeaders[0], "Bearer prov-jwt-token");
    assert.equal(capturedHeaders[1], null);
  } finally {
    globalThis.fetch = originalFetch;
    delete globalThis.window;
    await cleanup();
  }
});

test("AdminDashboard keeps review modal open with inline error on failure and ProviderDashboard patches SSE updates immediately", async () => {
  const [adminSource, providerSource, liveSource] = await Promise.all([
    readFile(path.join(frontendDir, "src/AdminDashboard.tsx"), "utf8"),
    readFile(path.join(frontendDir, "src/ProviderDashboard.tsx"), "utf8"),
    readFile(path.join(frontendDir, "src/useLiveEvents.ts"), "utf8"),
  ]);

  // AdminDashboard: modalError inline, modal stays open until reviewProviderApplication resolves
  assert.match(adminSource, /modalError/);
  assert.match(adminSource, /submitting/);
  assert.doesNotMatch(adminSource, /Verification note \(optional\)[\s\S]{0,1200}setReviewModal\(null\);\s*\n\s*\/\/ Optimistically/);

  // ProviderDashboard: handles both new_referral and referral_created and patches application_decided immediately
  assert.match(providerSource, /event\.type === "new_referral"\s*\|\|\s*event\.type === "referral_created"/);
  assert.match(providerSource, /setApplications\(/);
  assert.match(providerSource, /silent/);

  // useLiveEvents: responsive polling fallback <= 5000ms
  assert.match(liveSource, /pollIntervalMs = [1-5]000/);
});

test("no page renders evaluation or simulated data warning banners and chat uses server phone-verification flag", async () => {
  const sources = await Promise.all(
    [
      "src/App.tsx",
      "src/LandingPage.tsx",
      "src/PatientDashboard.tsx",
      "src/ProviderDashboard.tsx",
      "src/AdminDashboard.tsx",
      "src/PortalPages.tsx",
    ].map((file) => readFile(path.join(frontendDir, file), "utf8")),
  );
  const combined = sources.join("\n");
  assert.doesNotMatch(
    combined,
    /Simulated data:|Evaluation mode is active|Evaluation deployments may process|no real provider is contacted|fictional demo entries/i,
  );
  assert.doesNotMatch(sources[0], /import\.meta\.env\.PROD && !publicDemo/);
});

