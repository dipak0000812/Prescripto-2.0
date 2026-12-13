# Zenkai User Journey Results

- **Run date:** 2026-12-13
- **URL:** https://zenkai-evaluation.onrender.com/
- **Browser:** VS Code integrated browser via Playwright; engine/version not exposed.
- **Roles available:** Guest and one pre-existing Auth0 browser session of unknown test status. No dedicated patient/provider/staff accounts were provided. Identity details are intentionally omitted.

Status definitions: PASS means the stated result was directly observed; FAIL means a stated acceptance check was not met; BLOCKED means a required environment/account/permission was unavailable; NOT TESTED means the action was intentionally not attempted. Neither BLOCKED nor NOT TESTED is a pass.

| Test ID | User role | Preconditions and actual actions | Expected vs actual result | Status | Severity | Evidence / reproduction |
|---|---|---|---|---|---|---|
| TC-01 | Guest | Opened the deployed root URL and waited for network idle. | Expected a usable page; Zenkai homepage rendered with title and content. | PASS | — | Open the URL; browser snapshot and title confirmed. |
| TC-02 | Guest | Read the hero, demo disclosure, service sections, and footer. | Expected clear service explanation; elder-care navigation and simulated evaluation data are disclosed. | PASS | — | Homepage snapshot. |
| TC-03 | Guest | Collected rendered anchors and checked in-page target IDs; clicked “How It Works.” | Expected in-page links to resolve; all discovered hash targets existed and the URL changed to `#how-it-works`. | PASS | — | Browser link inventory and navigation action. |
| TC-04 | Guest | Opened `/?portal=provider` before initiating sign-in. | Expected protected portal to require identity; provider secure sign-in prompt appeared. | PASS | — | Open the provider URL; inspect the initial pre-sign-in view. |
| TC-05 | Guest | Opened `/?portal=staff` before sign-in. | Expected staff access to require identity; staff sign-in prompt appeared, with no management data shown. | PASS | — | Open the staff URL in a clean browser context. |
| TC-06 | Guest | Requested `/health` and `/runtime-config.js` read-only. | Expected reachable service/config; health returned 200 and runtime configuration showed Auth0 configured and demo mode enabled. | PASS | — | Open the two same-origin endpoints; values other than mode/status omitted. |
| TC-07 | Guest | Fetched `GET /demo/script`; did not execute the script. | Expected the read-only scripted demo resource; returned 200 with 12 messages. | PASS | — | Browser same-origin GET; no chat messages were sent to the AI. |
| TC-08 | Guest | Sent credential-free GET requests to six protected API routes. | Expected no anonymous access; all six returned 401. | PASS | — | Paths: `/family/requests`, `/provider-applications/mine`, `/provider/referrals`, `/admin/access`, `/admin/provider-applications`, `/admin/referrals`; `credentials: omit`, empty Authorization. |
| TC-09 | Existing browser session; not a test identity | Clicked “Continue with secure sign-in” on provider portal; no credentials were entered. | Expected Auth0-controlled session handling; an existing session was restored and the provider account view rendered. This does not verify new registration or fresh login. | PASS (limited observation) | — | Provider portal browser snapshot; identity not retained. |
| TC-10 | Existing browser session; not a test identity | Observed provider portal load after the restored session. | Expected permission-based access; portal displayed “Insufficient permissions” and a 403 resource error. The account was not known to be a provider applicant, so provider onboarding acceptance remains unresolved. | BLOCKED | High-priority verification blocker | Reproduce only with dedicated applicant and unprivileged accounts; no form was submitted. |
| TC-11 | Guest | Reloaded homepage while collecting page exceptions, failed requests, and HTTP error responses. | Expected clean boot; no page exceptions, failed requests, or HTTP errors were observed on initial load. | PASS | — | Playwright reload observation. Later deliberate 401 checks are expected authorization responses. |
| TC-12 | Guest | Checked horizontal overflow at widths 1440, 1366, 768, 390, and 360 CSS px. | Expected no horizontal overflow; none detected at the five widths. Role dashboards/forms were not available for this check. | PASS (limited) | — | `documentElement.scrollWidth` did not exceed client width at each width. |
| TC-13 | Guest / automated | Ran frontend tests, frontend production build, and focused backend authorization tests. | Expected tests/build to complete; 9 frontend tests and 29 backend tests passed; build succeeded with a chunk-size advisory. | PASS | — | Exact commands/results in [ZENKAI_MANUAL_QA_MASTER_REPORT.md](./ZENKAI_MANUAL_QA_MASTER_REPORT.md). |
| TC-14 | Guest | Inspected the public footer and all rendered link targets for privacy, terms, and support/contact. | Expected actionable data-use/terms and support route; only static data-use wording and in-page links were found. | FAIL | Medium | Open homepage and inspect footer/link inventory; see QA-001 in [ZENKAI_BUGS_AND_DEFECTS.md](./ZENKAI_BUGS_AND_DEFECTS.md). |
| TC-15 | Patient | No dedicated synthetic patient identity or clean authorized test account was available. | Expected sign-up, callback, and patient identity flow; not exercised. | BLOCKED | — | Requires owner-provisioned test identity and permitted email verification. |
| TC-16 | Patient | No patient account was used to edit or persist a profile. | Expected profile persistence after refresh and new login; not exercised. | BLOCKED | — | Requires dedicated synthetic patient account and authorized persistence verification. |
| TC-17 | Patient | No patient account or non-demo production-like environment was available. | Expected consented request, provider association, status, and patient history; not exercised. | BLOCKED | — | Public configuration is demo mode; no request was submitted. |
| TC-18 | Guest / patient | Did not start the AI recommendation walkthrough. | Expected real recommendations to be assessed; intentionally not run because it would create a backend session and send messages to the configured hosted AI provider. | NOT TESTED | — | No AI messages or synthetic conversation data were sent. |
| TC-19 | Guest / patient | Did not run the referral simulation or submit a referral. | Expected simulation outcome to be observed; intentionally not run because it would create backend state in the deployed service. | NOT TESTED | — | Only the read-only script endpoint was requested. |
| TC-20 | Provider applicant | No dedicated applicant with `submit:provider_application` was supplied. | Expected application submission and pending status to persist; not exercised. Existing non-test browser identity received insufficient-permission response. | BLOCKED | High-priority verification blocker | Requires owner-provisioned applicant account; no form data submitted. |
| TC-21 | Approved provider | No approved synthetic provider account was supplied. | Expected application status restoration and provider dashboard; not exercised. | BLOCKED | — | Requires dedicated provider account and authorized test application. |
| TC-22 | Provider | No assigned synthetic provider referrals were available; no provider response was submitted. | Expected provider-scoped inbox and accept/reject status changes; not exercised. | BLOCKED | — | Requires patient/provider test pair and seeded test referral. |
| TC-23 | Authorized staff | No staff account or approval authorization was supplied. | Expected staff queue, applications, referrals, analytics, and filters; not exercised. | BLOCKED | — | No staff actions or provider approvals were attempted. |
| TC-24 | Patient/provider/staff | No controlled identities/tokens for each role were supplied. | Expected 401/403 and ownership matrix; only anonymous 401s were tested. Cross-role and ownership cases remain unresolved. | BLOCKED | — | Requires separate authorized synthetic identities; no token manipulation attempted. |
| TC-25 | Patient/provider | No test account, contact-verification sandbox, or notification test sink was available. | Expected verification and status notifications; not exercised. | BLOCKED | — | No SMS/email was sent and no verification code was requested. |
| TC-26 | Existing browser session | Did not log out or force expiry because the active account was not identified as disposable. | Expected logout/expiry and stale-state behavior; not exercised. | BLOCKED | — | Requires an authorized disposable test identity and explicit safe session. |
| TC-27 | Test operator | No authorized read-only database access or test record was provided. | Expected persistence to be independently verified; not exercised. | BLOCKED | — | No database contents were queried. |
| TC-28 | Guest / patient | Did not submit invalid forms, interrupt network, or create duplicate requests. | Expected validation and recovery behavior; not exercised because no safe test session/data scope was established. | NOT TESTED | — | Requires staging and synthetic test identities. |
| TC-29 | Patient/provider/staff | Checked only page-level overflow; role dashboards/forms/tables were unavailable. | Expected detailed responsive workflow review at target sizes; not exercised. | NOT TESTED | — | Requires test accounts for each dashboard. |

## Count reconciliation

- **PASS:** 12 (TC-01–TC-09, TC-11–TC-13)
- **FAIL:** 1 (TC-14)
- **BLOCKED:** 12 (TC-10, TC-15–TC-17, TC-20–TC-27)
- **NOT TESTED:** 4 (TC-18, TC-19, TC-28, TC-29)

