# Zenkai Production Readiness Assessment

- **Assessment date:** 2026-12-13
- **Deployment inspected:** https://zenkai-evaluation.onrender.com/
- **Verdict:** **4. BLOCKED — TEST ENVIRONMENT UNAVAILABLE**

The public service is reachable, but it is explicitly an evaluation deployment running demo mode. The full requested production acceptance test cannot be performed against it. No distinct production URL, Render deploy SHA, or dedicated role test accounts were verified.

## Environment and observed behavior

- Render service configuration in `render.yaml` describes an evaluation deployment and sets `PUBLIC_DEMO_MODE=true`.
- Live `/runtime-config.js` reported demo mode enabled and Auth0 configuration present. No secret values were copied into this report.
- The homepage identifies the environment as an evaluation and states that provider listings/referrals are simulated.
- `/health` returned HTTP 200. This is an application health response only; it does not establish database health, migration state, or persistence.
- The browser's existing Auth0 session was restored during a provider sign-in action, but it was not a designated test identity. The provider portal then displayed an insufficient-permissions message. No account data was submitted.
- Six anonymous protected API GET requests returned HTTP 401. This verifies only the no-credential case, not role-specific 403 behavior or data ownership.
- The Render dashboard was not available, so the deployed revision could not be compared with local `fe18be7`.

## Readiness by area

| Area | Assessment |
|---|---|
| Public landing page | Loads; primary content and in-page navigation work. |
| Public demo | Script resource is available. The AI walkthrough and referral simulation were not run because they can create backend state and trigger hosted AI processing. |
| Auth0 | Runtime config is present and an existing browser session restored. Fresh signup, clean-session login, callback, expiry, and logout were not verified. |
| Patient journey | Blocked: no dedicated synthetic patient identity; no profile or request was created. |
| Provider journey | Blocked: no dedicated applicant/approved-provider identity. The existing account lacked application permission; Auth0 permission mapping remains unverified. |
| Staff/admin journey | Blocked: no authorized staff identity; no approvals or administrative changes attempted. |
| RBAC/ownership | Anonymous 401 cases passed; patient/provider cross-ownership and staff permission tests remain blocked. |
| Notifications | Not verified; no notification test sink or test identities were available. No email/SMS was sent. |
| Persistence | Not independently verified; no authorized read-only database access was provided. |
| Responsive behavior | No horizontal overflow at 1440, 1366, 768, 390, and 360 CSS px on the landing page. Role dashboards/forms were not tested. |
| Privacy/support information | Not ready: actionable privacy/terms and support/contact links were not found on the landing page. |

## Automated validation

- Frontend `npm test`: 9 passed.
- Frontend `npm run build`: passed; Vite reported a 516.29 kB chunk-size advisory.
- Focused backend Auth0/RBAC/ownership tests: 29 passed, with one Starlette/httpx deprecation warning.
- Full backend suite, lint, live database persistence, and production deployment verification: not run.

## Required before release

1. Provide a production-like staging deployment with the intended non-demo workflow configuration. Keep the public evaluation deployment clearly labeled and simulated.
2. Provision owner-authorized synthetic accounts: two patients, two providers (including a separately approved provider), one staff account, and one unprivileged account. Do not grant roles during QA without owner authorization.
3. Verify Auth0 role/scope assignments, especially `submit:provider_application`, against those controlled accounts.
4. Configure test-only email/SMS or an outbox sink so notification flows can be verified without contacting unrelated people.
5. Provide an authorized read-only method to verify test records and cross-login persistence.
6. Add approved privacy/terms and support/contact links before collecting real health or care-recipient information.
7. Verify the exact deployed commit in Render's deployment events and confirm the frontend/backend services use the intended repository, branch, and environment settings.
8. Re-run the blocked patient, provider, staff, notification, logout/expiry, ownership, validation, and mobile dashboard cases in staging. Do not approve real applications or alter real user records.

## Deployment statement

This assessment does **not** establish that the live production application is fixed or ready. The only reachable environment tested was the evaluation/demo URL, and its deployed commit SHA was not verified. Do not treat this report as production deployment verification.

