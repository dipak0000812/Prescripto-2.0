# Zenkai Root-Cause Audit (Phase 0)

> Audited on commit `51d7f41` (+ pending deploy-fix edits in `backend/app/main.py`, `backend/tests/test_health.py`, `frontend/src/LandingPage.tsx`, `render.yaml`). No application feature changes were made during this audit.

---

## Executive Summary

Why live dashboards and referrals appear mocked/broken and why providers land in the wrong view:

1. **Evaluation demo mode is turned on in deployment config:** [`render.yaml`](../render.yaml) sets `ZENKAI_DEPLOYMENT_MODE=evaluation` and `PUBLIC_DEMO_MODE=true`. Because of that flag, the backend seeds synthetic demo providers (`verification_status="demo"`), labels approved applications as `"demo"` instead of `"verified"`, returns `403` when an evaluation-approved provider opens their referral inbox (`provider_referrals.py:70` requires `verification_status == "verified"`), records referrals as `"mock_complete"`, and `ProviderOnboardingPage` explicitly skips `getProviderReferrals` (`PortalPages.tsx:242`).
2. **Routing uses `?portal=` query params instead of URL paths & defaults navbar signup to `patient`:** Navigating to `/provider` or `/admin` is not handled by `App.tsx` (which reads `?portal=...` and only auto-routes when `window.location.pathname === "/"`), leaving users on `/` or `404`. Worse, the navbar `Log in` / `Create account` buttons invoke `handlePatientAuthentication`, defaulting the modal to `role: "patient"`, and opening `?workspace=care` prevents `App.tsx:209` from routing a signed-in provider or admin to their dashboard.
3. **Missing Phase 1 endpoints & models:** There is no `tracking_code` or public `GET /requests/status?code=` endpoint, no `GET /admin/analytics` or `GET /admin/provider-applications/{id}`, no general `audit_log` for both approve and reject/respond decisions, and `NotificationBell` SSE (`GET /notifications/stream`) polls `in_app_notifications` every 10s (no pub/sub `/events` stream updating dashboard KPIs/tables live).
4. **Patient auth UI still permeates the app:** Patient login/signup buttons, `PatientDashboardPage`, `Patient / Family` radio option in `AuthModal`, and gated referral sign-in blocks still exist across `LandingPage.tsx`, `App.tsx`, `auth.tsx`, `PortalPages.tsx`, `api.ts`, and backend `/auth/signup`.

---

## 1. Frontend Fake / Sample / Demo / Simulated Data Sources

| File | Line(s) | What it fakes or gates | Condition that triggers it |
|---|---|---|---|
| `frontend/src/LandingPage.tsx` | `59–78`, `106–116` | Copy describing `"sample matching"`, `"INR sample price ranges"`, `"public demo records a simulation"` | Always rendered on landing page |
| `frontend/src/LandingPage.tsx` | `416–420` | Evaluation banner stating `"provider listings and referrals are simulated"` | Always rendered on landing page hero |
| `frontend/src/LandingPage.tsx` | `426–429`, `651–654`, `670` | `"Watch Guided Demo"`, `"Run Live Demo"`, `"Guided Demo"` buttons calling `onRunDemo` | Always rendered on landing page |
| `frontend/src/LandingPage.tsx` | `485–550` | Hardcoded MacBook preview mockup: `"ILLUSTRATIVE DEMO"`, `"76-year-old father"`, `"Kothrud, Pune · 411038"`, `"₹35,000"`, `["Post-Stroke Home Nursing", "Geriatric Neuro-Rehab", "Marathi Physiotherapy"]`, `"SIMULATED REFERRAL · NO PROVIDER CONTACTED"` | Always rendered on landing page |
| `frontend/src/LandingPage.tsx` | `644–646`, `663` | `"match sample elder-care options"`, `"sample provider matching"` | Always rendered on landing page |
| `frontend/src/App.tsx` | `168–171` | `publicDemo = isPublicDemoMode()`, `simulatedReferral = publicDemo \|\| referralStatus === "mock_complete"`, disables auth/phone verification (`requireFamilyAuth`, `requirePhoneVerification`) | `runtimeConfig.publicDemo === true` or `VITE_PUBLIC_DEMO === "true"` |
| `frontend/src/App.tsx` | `515–562`, `828–834`, `1034–1043` | `handleRunDemo()` fetches `GET /demo/script` and replays scripted messages with `400ms` `window.setTimeout` pauses | User clicks Demo / Watch Guided Demo / Run demo (any mode) |
| `frontend/src/App.tsx` | `1048–1056` | `"Demonstration only ... Providers shown are fictional sample data ... Referrals and follow-up actions are simulated."` banner | `publicDemo === true` |
| `frontend/src/App.tsx` | `1167–1182` | `"Selecting a provider records a simulated referral"`, `"Synthetic sample · not verified"` card badge | `publicDemo === true` or `match.verification_status === "demo"` |
| `frontend/src/App.tsx` | `656–660`, `1315–1316`, `1410`, `1433–1457` | `"Record simulated referral"` CTA, `"Simulated referral"` result card, `"Simulation reference"` | `publicDemo === true` or `referralStatus === "mock_complete"` |
| `frontend/src/App.tsx` | `939`, `986`, `1236`, `1470` | Hides saved-profile resume, phone link, and `"My care requests"` | `publicDemo === true` |
| `frontend/src/PortalPages.tsx` | `213`, `242–246`, `448–450` | **Provider dashboard hides real referrals:** skips calling `getProviderReferrals`, forces `providerReferrals = []`, displays `"Demo listings are synthetic and cannot receive referrals."` | `isPublicDemoMode() === true` |
| `frontend/src/PortalPages.tsx` | `790`, `858–859`, `979–980`, `1029–1030`, `1040`, `1068–1069` | **Staff portal switches to demo wording:** `"Evaluation demo only: approval simulates the workflow"`, `"Approve demo listing"`, `"Synthetic sample · not verified"` badge | `isPublicDemoMode() === true` or `provider.verification_status === "demo"` |
| `frontend/src/PortalPages.tsx` | `1465–1492` | `DailyChart` enforces minimum bar height `3%` even when count is `0` (`style={{ height: Math.max(3, ...) }}`), uses simple `<span>` bars | Always in `AdminDashboardPage` |
| `frontend/public/runtime-config.js` | `1` | Empty `window.__ZENKAI_CONFIG__ = {};` fallback | Static builds without FastAPI `/runtime-config.js` |
| `frontend/src/demoMode.ts` | `3–5` | Reads `getRuntimeConfig().publicDemo ?? import.meta.env.VITE_PUBLIC_DEMO === "true"` | All pages using demo flags |
| `frontend/src/NotificationBell.tsx` | `58–59` | SSE `/notifications/stream` + 30s polling interval (does not refresh Admin/Provider dashboard state or KPIs) | Signed-in users with `read:notifications` |

*(No `faker`, mock API interceptors, or fake `setTimeout` dashboard data loaders were found in `PortalPages.tsx` — `speech.ts:72,104` uses `setTimeout` strictly for browser TTS polling.)*

---

## 2. Backend Fake / Demo / Simulated / Seeding Sources

| File | Line(s) | What it fakes or gates | Condition that triggers it |
|---|---|---|---|
| `data/providers.json` + `backend/app/services/provider_loader.py` | `10–37`, `39–50` | Loads static JSON providers into `providers` table with `verification_status="demo"`, `is_active=True`, `contact_json=None`; includes `"demo"` providers in matcher | `settings.should_seed_demo_providers` (`seed_demo_providers and not is_real_deployment`), triggered at startup (`main.py:104-105`), session creation (`sessions.py:78-79`), and CLI walkthrough (`walkthrough.py:36`) |
| `data/demo_script.json` + `backend/app/api/demo.py` + `backend/app/demo/` | `demo.py:5–10`, `walkthrough.py:26–60` | Serves scripted Pune post-stroke messages via `GET /demo/script` | Unconditional (not gated to evaluation/local mode) |
| `backend/app/config.py` | `65–67`, `105–125`, `146–195` | `is_real_deployment` is `False` whenever `PUBLIC_DEMO_MODE=true` OR `ZENKAI_DEPLOYMENT_MODE` is `development`/`evaluation` OR `APP_ENV=development`; default `seed_demo_providers=True` | `PUBLIC_DEMO_MODE`, `ZENKAI_DEPLOYMENT_MODE`, `APP_ENV`, `SEED_DEMO_PROVIDERS` |
| `backend/app/services/conversation.py` | `167`, `544–563`, `591–660` | Includes `demo` providers in matching (`167`); allows selecting `demo` providers (`562`); sets `referral.status = "mock_complete"` and logs `"family_submitted_demo"` (`641–660`) | `not is_real_deployment` / `is_demo` / unauthenticated non-production session (`real_referral_allowed == False`) |
| `backend/app/api/providers.py` | `70`, `90`, `200–255`, `311–313` | Approving a provider application creates a `ProviderRecordORM` with `verification_status="demo"`, `verified_at=None`, `verified_by=None`, `license_status="demo_not_verified"`, logs `"demo_application_approved"`, and sets notification `approved=False`; `/admin/providers` returns `"demo"` rows | `settings.public_demo_mode == True` |
| `backend/app/api/provider_referrals.py` | `66–81` | Strictly filters `verification_status == "verified"` — **breaks approved providers whenever `PUBLIC_DEMO_MODE=true` approved them as `"demo"`** (returns `403`) | `PUBLIC_DEMO_MODE=true` during approval |
| `backend/app/api/sessions.py` | `238`, `251–252`, `311–312`, `361–397` | Disables Twilio phone verification (`403`), caps messages (`demo_limits.py`), passes `is_demo=settings.public_demo_mode` to `confirm_referral` | `settings.public_demo_mode` / `not settings.is_real_deployment` |
| `backend/app/api/family_profiles.py` | `74–78` | Blocks saved family profile resume (`403`) | `settings.public_demo_mode == True` |
| `backend/app/api/family_requests.py` | `145–149` | Blocks `/family/requests/submit-to-provider` with `409 "Real provider referrals are unavailable in demo and development modes"` | `not settings.is_real_deployment` (even in local development!) |
| `backend/app/security/auth0.py` | `81–83` | `get_family_request_principal` silently ignores credentials and returns `None` | `settings.public_demo_mode == True` |
| `backend/app/services/notifications.py` | `73–74` | Skips enqueuing outgoing notification emails in `notification_outbox` | `settings.public_demo_mode == True` or `not settings.enable_email_notifications` |
| `backend/app/matching/engine.py` + `models/` | `engine.py:43`, `match.py:15`, `provider.py:50` | Default fallback strings `verification_status="sample"`, `license_status="unverified_for_demo"` | Unmapped provider entries |

---

## 3. Current Dashboard Components & API Calls

### `AdminDashboardPage` (`frontend/src/PortalPages.tsx:1494–1732`)
- **Calls real backend endpoints** (not static):
  - `GET /admin/dashboard?days={7|30|90}` (KPI totals + `signups_by_day`, `referrals_by_day`)
  - `GET /admin/provider-applications?status=pending_review` (called 3 times for `pending_review`, `approved`, `rejected`)
  - `POST /admin/provider-applications/{id}/approve` and `POST /admin/provider-applications/{id}/reject`
  - `GET /admin/referrals?status={filter}`
  - `GET /admin/users?role=patient` and `GET /admin/users?role=provider`
  - `GET /admin/providers`
  - `NotificationBell` (`PortalHeader:133`) calls `GET /notifications` + `GET /notifications/stream` (30s polling).
- **Current gaps vs Phase 1 & 2 requirements:**
  - No `GET /admin/analytics` or chart series for provider signups, applications submitted, referrals accepted, referrals rejected.
  - No `GET /admin/provider-applications/{id}`, no search/pagination/detail drawer, no confirmation modal on approve/reject, no optimistic UI rollback.
  - No general `audit_log` written when an admin **rejects** an application (`ProviderAuditEventORM` is only written on `approve`/`deactivate` because `provider_id` is `NOT NULL` and FK to `providers.id`).
  - Does not subscribe to live SSE `/events` (neither KPIs nor tables auto-update when an application arrives or provider responds).
  - Dashboard code is lazy-loaded (`App.tsx:58`), charts are inline CSS divs without a lazy chart component or "Live" / "Last updated" indicator or loading skeletons.

### `ProviderOnboardingPage` (`frontend/src/PortalPages.tsx:211–786`)
- **Calls real backend endpoints:**
  - `GET /provider-applications/mine`
  - `POST /provider-applications`
  - `GET /notifications` + `PATCH /notifications/{id}/read` + `NotificationBell` (`GET /notifications/stream`)
  - `GET /provider/referrals` (**ONLY when `!demoMode && approved`** — skipped completely on Render where `PUBLIC_DEMO_MODE=true`!)
  - `POST /provider/referrals/{id}/respond`
- **Current gaps vs Phase 1 & 2 requirements:**
  - Prompt Phase 1 specifies `POST /providers`, `GET /providers/mine` (currently `/provider-applications` & `/provider-applications/mine`).
  - Referrals fetched only when manually loaded or refreshed — no live toast / live status card / auto-refresh when admin approves/rejects or when a new referral arrives.
  - `respondToProviderReferral` uses `"provider_accepted"` / `"provider_declined"` (frontend/backend mismatch to align cleanly with `{decision: "accept" | "reject", note}` or support both).

---

## 4. Provider Redirect Trace (Why Users Land on `/` Instead of `/provider`)

1. **No path-based routing for `/provider` or `/admin` (`frontend/src/App.tsx:78–91`, `213`, `872–885`):**
   - `getInitialPortalPage()` (`App.tsx:78–83`) only inspects query params (`?portal=provider|staff|patient|admin`).
   - `shouldShowLandingPage()` (`App.tsx:85–91`) returns `true` whenever `?portal=` and `?workspace=care` are absent.
   - `App.tsx:213` guards `defaultPortalForAuth` with `else if (window.location.pathname === "/" || window.location.pathname === "/index.html")`. Navigating directly to `/provider` or `/admin`:
     - In **local Vite dev**, skips `defaultPortalForAuth` (because `pathname !== "/"`), leaves `showLanding === true`, and renders **`/` (`LandingPage`)**.
     - In **production Docker (`backend/app/main.py`)**, returns **`404 Not Found`** unless added to SPA fallback routes.
2. **Navbar `Log in` and `Create account` force `role: "patient"` (`LandingPage.tsx:367–382`, `App.tsx:672–678`):**
   - `LandingPage.tsx:370, 377` wire both navbar buttons to `onPatientAuthentication(false/true)` → `App.tsx:675`: `auth.login({ role: "patient", screenHint: signUp ? "signup" : undefined })`.
   - `auth.tsx:356` sets `modalRole = options.role ?? "patient"`, defaulting signup to `Patient / Family`, so providers signing up via the navbar register as `patient` and get routed to `PatientDashboardPage` (or `/`) instead of `/provider`.
3. **Auth effect in `App.tsx:189–229` latches `autoRouted` and stalls on `?workspace=care`:**
   - When `workspace === "care"` (`App.tsx:209–212`), `App.tsx` stays in care workspace instead of redirecting an authenticated provider/admin to their dashboard.
   - Calling `returnHome()` (`App.tsx:864–870`) calls `updateAppRoute(null)` (`/`), `setShowLanding(true)`, without clearing `autoRouted`. Subsequent login/role resolution inside the same mount can fail to redirect if `autoRouted` is already `true` (though `logout` resets `wasAuthenticatedRef` and `autoRouted`).
   - On `App.tsx:194–208`, when a logged-in user visits `?portal=provider` or `?portal=admin` without permission, `App.tsx:201–208` calls `defaultPortalForAuth(auth)` and **silently redirects them away** instead of letting them see a friendly "no access" page.
4. **Live evaluation mode masks the provider dashboard after signup/approval (`PortalPages.tsx:242, 448–455`):**
   - Even when a provider lands on `ProviderOnboardingPage`, `demoMode` (`PUBLIC_DEMO_MODE=true`) hides referrals and prints `"Demo listings are synthetic and cannot receive referrals."`.

---

## 5. Every Occurrence of Patient Auth UI / Routes / Docs / Tests

### Frontend Source
- `frontend/src/LandingPage.tsx`: props `onPatientDashboard`, `onPatientAuthentication`, `showPatientDashboard` (`16–22, 190–196`); `Patient Dashboard` button (`346–350`); `Log in` / `Create account` calling `onPatientAuthentication` (`367–382`); `"Returning family? Resume a saved profile"` button & dialog (`436–449`, `686–822`).
- `frontend/src/App.tsx`: `PatientDashboardPage` lazy import (`55–57`); `"patient"` in `PortalPage`, `getInitialPortalPage`, `defaultPortalForAuth`, `canAccessPortal` (`63, 80, 106–108, 125`); `requireFamilyAuth` (`170`); patient `familyRequests` effect (`244–287`); `handleFamilySignIn` / `handlePatientAuthentication` (`668–682`); `openPatientDashboard` (`816–820`); `portalPage === "patient"` branch (`912–917`); referral `"Sign in to submit this request"` card with `"Log in securely"` & `"Create patient account"` buttons (`1351–1381`); `"My care requests"` section (`1470–1506`).
- `frontend/src/auth.tsx`: `SignupRole = "patient" | "provider_applicant"` (`26`), `"I am signing up as"` → `"Patient / Family"` / `"Looking for elder care"` radio card (`178–187`), default `"patient"` in `login`/`signup` (`356, 377`).
- `frontend/src/PortalPages.tsx`: `PatientDashboardPage` (`1235–1450`), `emptyPatientProfile` (`1226–1233`); `AdminDashboardPage` `"Patients"` KPI card and `"Patients"` section (`1501, 1520, 1623, 1705–1711`).
- `frontend/src/api.ts`: `PatientProfile` (`217`), `getPatientProfile` (`441–449`), `savePatientProfile` (`451–464`), `"patient"` role in `authSignup` (`340`) and `getAdminUsers` (`575`).

### Backend
- `backend/app/api/accounts.py`: `role: Literal["patient", "provider_applicant"] = "patient"` (`56`), `GET/PUT /account/patient-profile` (`343–386`).
- `backend/app/security/auth0.py`: `PATIENT_ROLE` (`23`), `SAFE_TOKEN_ROLES` (`70`), `CREATE_CARE_REQUESTS` / `READ_OWN_CARE_REQUESTS` / `WITHDRAW_OWN_CARE_REQUESTS` (`37–54`).
- `backend/app/cli.py`: `PATIENT_ROLE` in `ALLOWED_CLI_ROLES` (`10–12`).
- `backend/app/api/family_requests.py`: `/family/requests*` requiring authenticated patient account (`60–280`).
- `backend/app/db/tables.py`: `PatientProfileRecordORM` (`326–340`), `ReferralRecordORM.family_auth0_subject` (`195`), `SavedFamilyProfileRecordORM` (`248–282`).

### Tests & Documentation
- `frontend/tests/runtime-config-order.test.js`: assertions on `"patient"` portal routing (`105`), navbar `Log in` (`111`), patient referral flow (`134–148`).
- `backend/tests/test_simple_auth.py`, `test_account_notifications_api.py`, `test_auth0_security.py`, `test_verified_referrals_api.py`, `test_dev_tools.py`: patient role/signup/profile/referral tests.
- `docs/HOW_IT_WORKS.md`, `docs/AUTH0_SETUP.md`, `docs/auth0-action.js`, `docs/api.md`, `docs/auth-and-access.md`: documented patient signup/login flows.

---

## 6. Readiness Check for Phase 1

- **Existing tables (`backend/app/db/tables.py`):** `users` (`auth0_subject` PK, `email`, `password_hash`, `roles_json`, `is_active`, `created_at`), `provider_applications` (`id`, `auth0_subject`, `status` indexed, `reviewed_by`, `reviewed_at`, `provider_id`, `created_at` — lacks `created_at` index), `providers` (`id`, `verification_status`, `is_active` — lacks `user_id`/`application_id`), `referrals` (`id`, `session_id`, `provider_id`, `status`, `created_at` — lacks `tracking_code` unique column, `responded_at`, `status`/`created_at` indexes, and currently enforces `session_id` unique & non-null FK), `in_app_notifications` (`recipient_subject` indexed, `read_at`, `created_at` indexed), `provider_audit_events` (`provider_id` NOT NULL FK — cannot audit rejected applications or referral responses).
- **Alembic heads:** Latest migration in repo is `f9a2c4d8e1b0_local_user_auth.py`. Phase 1 will add a clean additive migration for schema extensions and indexes.
