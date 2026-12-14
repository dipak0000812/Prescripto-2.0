# Zenkai Codebase Audit & Request-Flow Mapping Plan (Phase 0)

> Audited on branch `mvp-request-flow` at commit `085327a` (no application code changes made during Phase 0).

---

## 1. Frontend Fake / Sample / Demo / Hardcoded Sources

| File | Line(s) | What it fakes or gates | Trigger condition |
|---|---|---|---|
| `frontend/src/demoMode.ts` | `3–8` | Resolves `isPublicDemoMode()` flag | `window.__ZENKAI_CONFIG__.publicDemo === true` or `VITE_PUBLIC_DEMO === "true"` |
| `frontend/src/LandingPage.tsx` | `51–116`, `326–347`, `404–553`, `711–752` | Evaluation demo wording (`"sample matching"`, `"ILLUSTRATIVE DEMO"`, `"SIMULATED REFERRAL"`), `"Simulated data"` hero notice, `"Watch Guided Demo"` / `"Run Live Demo"` buttons | Gated strictly by `publicDemo === true` |
| `frontend/src/App.tsx` | `109–111`, `422–469`, `620`, `674`, `789–810`, `919–936`, `997–1095` | `handleRunDemo()` replays `/demo/script` with `400ms` `setTimeout`; simulated warning banners; `"Synthetic sample · not verified"` badge; `"Record simulated referral"` / `"mock_complete"` state | `publicDemo === true`, `match.verification_status === "demo"`, or `referralStatus === "mock_complete"` |
| `frontend/src/AdminDashboard.tsx` | `171–175` | `"Simulated data"` evaluation warning banner | `publicDemo === true` |
| `frontend/src/ProviderDashboard.tsx` | `157–161` | `"Simulated data"` evaluation warning banner | `publicDemo === true` |
| `frontend/src/PortalPages.tsx` | `392–395` | `"Simulated data"` banner in `StaffPortalPage` | `publicDemo === true` |
| `frontend/src/LegalPages.tsx` | `53` | Notice reminding users not to enter PII in evaluation mode | Always shown on legal/privacy copy |
| `frontend/public/runtime-config.js` | `1` | Empty `window.__ZENKAI_CONFIG__ = {};` fallback when served without FastAPI runtime injection | Standalone static bundle without `/runtime-config.js` server route |

Notes:
- Existing dashboards (`AdminDashboard.tsx`, `ProviderDashboard.tsx`) already query live API endpoints with loading/empty/error states when `publicDemo === false`.
- `speech.ts` (`72, 104`) and `useLiveEvents.ts` (`72`) use `setTimeout` strictly for TTS voice readiness and SSE reconnect backoff, not simulated data.

---

## 2. Backend Fake / Sample / Demo / Hardcoded Sources

| File | Line(s) | What it fakes or gates | Trigger condition |
|---|---|---|---|
| `data/providers.json` + `backend/app/services/provider_loader.py` | `10–49` | Seeds synthetic JSON providers into `providers` with `verification_status="demo"`, `contact_json=None`; `list_provider_records` exposes them only when `include_demo=True` | `settings.should_seed_demo_providers` (`seed_demo_providers and public_demo_mode and not is_real_deployment`) called in `main.py:109` & `sessions.py:79` |
| `data/demo_script.json` + `backend/app/api/demo.py` | `demo.py:5–10` | `GET /demo/script` returns static Pune post-stroke conversation fixture | Unconditional endpoint (should be gated to `public_demo_mode` or `local` if desired, leaving evaluation mode untouched) |
| `backend/app/config.py` | `65–67`, `112–125` | `public_demo_mode`, `seed_demo_providers`, `is_deployed`, `is_real_deployment`, `should_seed_demo_providers` | Driven by `ZENKAI_DEPLOYMENT_MODE` & `PUBLIC_DEMO_MODE` |
| `backend/app/services/conversation.py` | `169`, `567–588`, `619–690` | Includes `"demo"` providers in matching/selection (`169`, `585`, `646`); forces `referral.status = "mock_complete"` and `family_submitted_demo` event (`670–690`) | `public_demo_mode=True` OR (`not is_production` and `verification_status != "verified"`) |
| `backend/app/api/providers.py` | `79–100`, `257–325`, `419–421` | Creates `"demo"` providers (`verified_at=None`) when approving in demo mode; `/admin/providers` lists `"demo"` listings | `settings.public_demo_mode == True` |
| `backend/app/api/sessions.py` | `52`, `79`, `167`, `193`, `240`, `253`, `313`, `355–391` | Demo message cap, `403` phone verification disabled, demo provider fallback | `settings.public_demo_mode` / `not settings.is_real_deployment` |
| `backend/app/api/family_profiles.py` | `72–76` | Blocks saved profile resume (`403`) | `settings.public_demo_mode == True` |
| `backend/app/api/family_requests.py` | `145–149` | Blocks `/family/requests/submit-to-provider` with `409` whenever `not settings.is_real_deployment` (even in local non-demo development!) | `not settings.is_real_deployment` |
| `backend/app/security/auth0.py` | `81–82` | `get_family_request_principal` returns `None` unconditionally | `settings.public_demo_mode == True` |
| `backend/app/services/notifications.py` | `73–74` | Skips outbox email queueing | `settings.public_demo_mode == True` or `enable_email_notifications == False` |
| `backend/app/matching/engine.py`, `models/match.py`, `models/provider.py` | `engine.py:43`, `match.py:15`, `provider.py:50` | Default strings `"sample"` / `"unverified_for_demo"` when lookup map lacks status | Missing `verification_status_by_id` entry |
| `backend/app/demo/walkthrough.py` + `cli.py` | `demo/cli.py`, `cli.py:seed_dev` | CLI evaluation script & `seed_dev` local developer seed (`seed_dev` refuses unless `ZENKAI_DEPLOYMENT_MODE=local`) | Manual CLI invocation |

---

## 3. Current Request / Referral Model, Endpoints & Redirects

### Existing Tables (`backend/app/db/tables.py`, Alembic head `a1b2c3d4e5f6`)
- `users` (`auth0_subject` PK, `email` unique indexed, `display_name`, `roles_json`, `password_hash`, `is_active`, `created_at`)
- `providers` (`id` PK, `name`, `provider_type`, `payload_json`, `verification_status`, `is_active`, `user_id`, `application_id`, `contact_json`, `verified_at`, `verified_by`, `created_at`)
- `provider_applications` (`id`, `auth0_subject`, `organization_name`, `contact_*`, `license_*`, `profile_json`, `status`, `review_notes`, `reviewed_by`, `reviewed_at`, `provider_id`, `created_at`, `updated_at`)
- `referrals` (`id` PK, `session_id` **unique non-null FK -> `sessions.id`**, `provider_id`, `family_auth0_subject`, `tracking_code` unique `ZNK-...`, `status`, `validation_snapshot`, `contact_verified_at`, `share_consent_at`, `responded_at`, `created_at`, `updated_at`)
- `referral_events` (`id`, `referral_id` FK -> `referrals.id`, `event`, `from_status`, `to_status`, `actor_type`, `actor_id`, `notes`, `metadata_json`, `created_at`)
- `in_app_notifications` (`id`, `recipient_subject`, `notification_type`, `title`, `body`, `resource_id`, `read_at`, `created_at`)
- `audit_log` (`id`, `actor_id`, `action`, `target_type`, `target_id`, `notes`, `metadata_json`, `created_at`)
- `patient_profiles` (`auth0_subject` PK/FK, `encrypted_profile`, timestamps)
- `notification_outbox` (`id`, `recipient`, `subject`, `text_body`, `status`, `attempts`, `next_attempt_at`, `claimed_at`, `last_error`, `created_at`, `sent_at`)

### Existing Endpoints
- **Auth & Account (`accounts.py`):** `POST /auth/signup` (currently restricts `role` to `Literal["provider_applicant"]`), `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `GET /account/me`, `POST /account/sync`, `GET/PUT /account/patient-profile`.
- **Sessions & Intake (`sessions.py`):** `POST /sessions`, `GET /sessions/{id}`, `POST /sessions/{id}/messages`, `POST /sessions/{id}/messages/stream`, `POST /sessions/{id}/select-provider`, `POST /sessions/{id}/contact-verification/start|check`, `POST /sessions/{id}/confirm-referral`.
- **Requests & Tracking:** `GET /requests/status?code=` (`requests_status.py`), `GET/POST /family/requests*` (`family_requests.py`).
- **Admin (`admin_dashboard.py`, `providers.py`, `referrals.py`):** `GET /admin/dashboard`, `GET /admin/analytics`, `GET /admin/users`, `GET /admin/provider-applications`, `GET /admin/provider-applications/{id}`, `POST .../approve|reject`, `GET /admin/providers`, `POST /admin/providers/{id}/deactivate`, `GET /admin/referrals`, `POST /admin/referrals/{id}/assign|send|status`, `GET /admin/referrals/{id}/events`.
- **Provider (`providers.py`, `provider_referrals.py`):** `POST /providers`, `GET /providers/mine`, `GET /provider/referrals`, `GET /provider/referrals/{id}`, `POST /provider/referrals/{id}/respond`.
- **Notifications & SSE (`notifications.py`, `events.py`):** `GET /notifications`, `PATCH /notifications/{id}/read`, `GET /notifications/stream`, `GET /events`.

### Current Redirects (`frontend/src/routing.ts`, `frontend/src/App.tsx`)
- `AppRoute` (`routing.ts:1-8`): `"landing" | "care" | "track" | "provider" | "staff" | "admin" | "legal"` (**no `/dashboard` route** for patients).
- `routeForAuthenticatedUser` (`routing.ts:60-71`): returns `"admin"` for admin, `"staff"` for staff, `"provider"` for `provider`/`provider_applicant`, and **`null` for `patient`** (so logged-in patients stay on `/`).
- `resolvePostAuthRoute` (`routing.ts:90-95`): preserves `"provider"|"staff"|"admin"` paths; otherwise redirects using `routeForAuthenticatedUser`.
- `App.tsx:159-168`: runs redirect when `auth.subject` changes (after login/signup). Because `/care` has no pending selection return mechanism for patients, patient signup/login flow needs return-to-selection preservation on `/care` or `/providers/:id`.

### Existing Patient-Auth Removal Inventory
- **Backend already retains patient capability:** `PATIENT_ROLE` (`security/auth0.py:23`), `PatientProfileRecordORM` (`tables.py:353`), `GET/PUT /account/patient-profile` (`accounts.py:343-386`), `/family/requests*` (`family_requests.py`), CLI `patient` role (`cli.py:28`). Only `SignupRequest.role` (`accounts.py:56`) currently restricts public signup to `"provider_applicant"`.
- **Frontend removed patient auth & UI in commit `5a7ebfd`:**
  - `frontend/src/auth.tsx:27` (`SignupRole = "provider_applicant"`), no patient signup toggle in `AuthModal`.
  - `frontend/src/LandingPage.tsx:69,113,275-303,696` ("Create provider account" only, copy explicitly states no patient login).
  - `frontend/src/App.tsx`: no `/dashboard` route, no `PatientDashboard`, provider selection does not require patient sign-in.
  - `frontend/tests/phase2.test.mjs:94-110`: asserts `type SignupRole = "provider_applicant"` and absence of `PatientDashboardPage` / `"Create patient account"`. *(In Phase 2/8, we will preserve compatibility while updating/adding tests without deleting existing behavioral coverage—explicitly keeping provider signup, admin/provider isolation, and guest tracking intact.)*

---

## 4. Additive Mapping Plan (Reuse/Extend Existing Models)

We will **extend `referrals` (`ReferralRecordORM`), `referral_events` (`ReferralEventRecordORM`), and `providers` (`ProviderRecordORM`)** instead of duplicating the referral subsystem:

1. **Phase 1 — Data Layer (`tables.py` + Alembic migration `b2c3d4e5f6a7` reversible with `downgrade()`):**
   - `providers`: add `capacity` (`Integer`, default `1`, nullable=False) + nullable `bio` (`Text`), `service_areas_json` (`JSON`, nullable).
   - `referrals`: add unique `request_code` (`ZK-YYYY-NNNNNN`, indexed, backfilled cleanly for existing rows alongside `tracking_code` `ZNK-...`), `care_start_date` (`Date`, nullable), `care_end_date` (`Date`, nullable), `care_summary` (`Text`, nullable), `patient_name` / `patient_phone` / `patient_email` (nullable), `seen_by_admin_at`, `admin_decided_at`, `admin_decision_reason`, `seen_by_provider_at`, `flagged_overdue_at`.
   - When creating standalone/multiple requests outside `/sessions` or selecting multiple providers from `/care`, each `referrals` row creates a dedicated backing `SessionRecord` + `IntakeRecordORM` so the existing unique `referrals.session_id` FK and all existing single-session endpoints keep working untouched (**additive compatibility**).
   - `referral_events`: add nullable `actor_role` (`String(32)`); keep existing rows intact (`backfill` from `actor_type`). Create model/alias `RequestEventRecordORM` or keep `ReferralEventRecordORM` shared.
   - New tables:
     - `request_code_sequences` (`year` PK, `last_value` Integer) — guarantees unique, monotonic, non-reusable `ZK-YYYY-NNNNNN` codes across SQLite & Postgres.
     - `complaints` (`id`, `referral_id` FK, `user_subject`, `reason`, `status` `[open|reassigned|resolved]`, `resolution_note`, `resolved_by`, `resolved_at`, `created_at`).
     - `waitlists` (`id`, `provider_id`, `user_subject`, `referral_id` nullable FK, `care_start_date`, `care_end_date`, `status` `[waiting|notified|converted|cancelled]`, `notified_at`, `created_at`).

2. **Phase 2 — Patient Auth & User Request Flow:**
   - Extend `SignupRequest.role` to `Literal["patient", "provider_applicant"]` (preserving `"provider_applicant"` default!).
   - Public provider directory & profile endpoints: `GET /providers/public` and `GET /providers/{id}/public` (verified, active providers with bio, services, area, capacity, current availability `"available"` vs `"booked_until"`).
   - Patient request creation endpoint `POST /requests` (or `/family/requests`): requires `patient` auth, validates dates/consent/summary, assigns `ZK-YYYY-NNNNNN` + `tracking_code`, logs `submitted` event, puts request in **admin-first queue** (`status="submitted"`, backward-compatible with admin/provider filters), notifies admins via in-app notification + SSE, plus `GET /requests/mine`, `GET /requests/{id}`, `POST /requests/{id}/withdraw`, and extended `GET /requests/status?code=` supporting both `ZK-...` and `ZNK-...` without leaking PII.

3. **Phase 3 — Admin Request Queue:**
   - Endpoints under `/admin/requests`: list/filter/detail, `POST /admin/requests/{id}/seen`, `approve`, `reject` (`reason` required), `reassign` (writes `audit_log` + `referral_events`, notifies patient and, on approval, provider via in-app + SSE). Existing `/admin/referrals` continues working cleanly.

4. **Phase 4 — Provider Request Inbox:**
   - Endpoints under `/provider/requests` (plus compatibility on `/provider/referrals`): show **only** requests approved by admin / sent to provider (`approved_by_admin`, `sent_to_provider`, `seen_by_provider`, `accepted_by_provider`, `rejected_by_provider`, `submitted_to_provider`, `pending_provider_response`, `provider_accepted`, `provider_declined`, `completed`). `POST /provider/requests/{id}/seen`, `POST /provider/requests/{id}/respond` (`accept` | `reject`, optional note). Ownership & role enforced (`401`/`403`/`404`).

5. **Phase 5 — Availability, Overlap Locking & Waitlist (`ENABLE_AVAILABILITY_CHECKS`):**
   - Config flag `enable_availability_checks: bool = True` (documented default `true` in staging/prod; configurable).
   - Availability calculation counts overlapping `[care_start_date, care_end_date]` bookings in active/approved-pending states against `provider.capacity`.
   - Re-checks at (a) request creation (soft warning + waitlist option), (b) admin approval, (c) provider acceptance inside a DB transaction using row locking (`SELECT ... FOR UPDATE` on Postgres; serialized connection/transaction lock on SQLite tests). On conflict → `409`, marks status `provider_unavailable`, notifies patient + admin.
   - Waitlist endpoints `POST /providers/{id}/waitlist`, `GET /waitlists/mine`; automatically notifies next waitlisted user when booking ends, is cancelled, or is rejected; includes concurrency test.

6. **Phase 6 — Emergency Complaints (`COMPLAINT_AFTER_HOURS=72`):**
   - Configurable `complaint_after_hours: int = 72`.
   - Patient `POST /requests/{id}/complaint`: allowed only when request has not reached `accepted_by_provider`/`provider_accepted` after `COMPLAINT_AFTER_HOURS` hours; sets `complaint_raised` timeline event + complaint record + admin notification/SSE.
   - Background worker helper (`_flag_overdue_requests` integrated in `main.py` lifespan + callable in tests) flags unaccepted requests past threshold to admins once (`flagged_overdue_at`).
   - Admin endpoints: `GET /admin/complaints`, `POST /admin/complaints/{id}/reassign|contact|resolve`.

7. **Phase 7 — Real Time & Email:**
   - Extend `/events` (`events.py`) and notification helpers for all MVP events (`request_created`, `request_admin_seen`, `request_admin_decided`, `request_provider_seen`, `request_provider_responded`, `request_unavailable`, `complaint_raised`, `waitlist_opening`) scoped strictly by role/user. Reuse transactional email outbox when `enable_email_notifications=True`.

8. **Phase 8 — Frontend UI & Role Redirects:**
   - Update `routing.ts` to add `/dashboard` (patient) and `/providers/:id` (public profile); `routeForAuthenticatedUser` redirects `patient -> /dashboard`, `provider/provider_applicant -> /provider`, `staff/admin -> /admin`, plus return-to-selection after patient auth from `/care` or `/providers/:id`.
   - Build/extend components: public provider profile card + detail page with `"Available"` / `"Booked until ..."` & `"Contact provider"` `mailto:` link + booking modal + waitlist button, `PatientDashboard.tsx` (editable profile, requests with copyable `ZK-...` ID, timeline component, complaint CTA when unlocked, notifications), `AdminDashboard.tsx` (requests queue with Seen/Approve/Reject/Reassign, complaints tab, updated analytics KPIs including complaints), `ProviderDashboard.tsx` (Seen/Accept/Reject incoming requests), friendly `NoAccessPrompt` on wrong-role routes. Keep evaluation demo strictly gated behind `publicDemo`.

9. **Phase 9 — Seed, E2E & Deployment Docs:**
   - Update `python -m app.cli seed-dev` (still refuses unless `ZENKAI_DEPLOYMENT_MODE=local`) to seed patient + provider + admin + multi-day requests/events/complaints/waitlist across 30 days.
   - Add full live E2E test covering the two-user concurrency/waitlist flow and update deployment env docs.
