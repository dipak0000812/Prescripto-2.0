import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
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
  const tempDir = await mkdtemp(path.join(os.tmpdir(), "zenkai-fe-contract-"));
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

test("fetchPatientProfile handles null JSON and updatePatientProfile sends flat backend PatientProfile payload", async () => {
  const calls = [];
  const originalFetch = globalThis.fetch;
  globalThis.window = { __ZENKAI_CONFIG__: { apiBaseUrl: "", publicDemo: false } };
  let getCount = 0;
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method ?? "GET";
    const bodyText = typeof init.body === "string" ? init.body : null;
    calls.push({ url: String(url), method, body: bodyText ? JSON.parse(bodyText) : null });
    if (String(url) === "/account/patient-profile" && method === "GET") {
      getCount += 1;
      if (getCount === 1) {
        return new Response("null", {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({
          display_name: "Dipak Dhangar",
          phone: "+919822001122",
          relationship_to_recipient: "Grandson",
          city: "Pune",
          state: "Maharashtra",
          postal_code: "411004",
          care_recipient_age: 74,
          medical_notes: "Mobility support",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (String(url) === "/account/patient-profile" && method === "PUT") {
      const parsed = JSON.parse(bodyText ?? "{}");
      assert.equal("profile" in parsed, false);
      assert.equal(parsed.display_name, "Dipak Dhangar");
      assert.equal(parsed.relationship_to_recipient, "Grandson");
      assert.equal(parsed.state, "Maharashtra");
      assert.equal(parsed.care_recipient_age, 74);
      return new Response(JSON.stringify(parsed), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  };

  const { mod, cleanup } = await loadFrontendModule("src/api.ts");
  try {
    const token = async () => "tok-patient";
    const emptyProfile = await mod.fetchPatientProfile(token);
    assert.deepEqual(emptyProfile, {});

    const saved = await mod.updatePatientProfile(
      {
        patient_name: "Dipak Dhangar",
        phone: "9822001122",
        relationship: "Grandson",
        city: "Pune",
        state: "Maharashtra",
        postal_code: "411004",
        care_recipient_age: "74",
        medical_notes: "Mobility support",
      },
      token,
    );
    assert.equal(saved.patient_name ?? saved.display_name, "Dipak Dhangar");

    const reloaded = await mod.fetchPatientProfile(token);
    assert.equal(reloaded.patient_name ?? reloaded.display_name, "Dipak Dhangar");
    assert.equal(reloaded.relationship ?? reloaded.relationship_to_recipient, "Grandson");
    assert.equal(reloaded.state, "Maharashtra");
    assert.equal(String(reloaded.care_recipient_age), "74");
  } finally {
    globalThis.fetch = originalFetch;
    delete globalThis.window;
    await cleanup();
  }
});

test("ProviderProfileView renders flat PublicProviderResponse payload without crashing on undefined address or missing verified_badge", async () => {
  const { mod, cleanup } = await loadFrontendModule("src/ProviderDirectoryPage.tsx");
  try {
    const flatBackendProvider = {
      id: "seed-local-provider-approved",
      name: "Sahyadri Elder Care",
      provider_type: "home_care",
      bio: "24x7 home nursing, physiotherapy, and geriatric recovery care.",
      city: "Pune",
      state: "Maharashtra",
      postal_code: "411004",
      street: "14 Law College Road",
      service_area_km: 20,
      service_areas: ["Kothrud", "Deccan"],
      care_levels: ["post_stroke"],
      supports: { mobility: true },
      pricing: { monthly_min: 20000, monthly_max: 34000 },
      payment_options: ["monthly"],
      languages: ["Marathi", "English"],
      amenities: ["Wheelchair accessible"],
      verified: true,
      verification_status: "verified",
      contact_email: "care@sahyadri.local",
      website: null,
      capacity: 1,
      active_bookings: 0,
      availability_status: "available",
      booked_until: null,
      notes: "24x7 home nursing",
    };

    const html = renderToStaticMarkup(
      React.createElement(mod.ProviderProfileView, {
        provider: flatBackendProvider,
        startDate: "2026-12-20",
        endDate: "",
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

    assert.match(html, /Sahyadri Elder Care/);
    assert.match(html, /14 Law College Road, Pune, Maharashtra, 411004/);
    assert.match(html, /Verified/);

    const directoryCardHtml = renderToStaticMarkup(
      React.createElement(mod.ProviderDirectoryCard, {
        provider: flatBackendProvider,
        onSelectProvider: () => {},
      }),
    );
    assert.match(directoryCardHtml, /Sahyadri Elder Care/);
    assert.match(directoryCardHtml, /Pune Maharashtra 411004/);
    assert.match(directoryCardHtml, /Verified/);
  } finally {
    await cleanup();
  }
});

test("index.css does not set dark-mode white heading ink over light cards", async () => {
  const css = await readFile(path.join(frontendDir, "src/index.css"), "utf8");
  assert.doesNotMatch(css, /color-scheme:\s*light\s+dark/);
  assert.doesNotMatch(css, /--text-h:\s*#f3f4f6/i);
});
