# Zenkai Manual QA Master Report

- **Run date:** 2026-12-13
- **Tested URL:** https://zenkai-evaluation.onrender.com/
- **Environment:** Render service `zenkai-evaluation`; explicitly an evaluation/demo deployment, not verified production.
- **Local source revision at test start:** `fe18be7` (`main`, aligned with `origin/main`).
- **Render deployed revision:** Not exposed by the public application and not verified.
- **Browser:** VS Code integrated browser controlled through Playwright; browser engine/version not exposed.
- **Viewport widths checked:** 1440, 1366, 768, 390, and 360 CSS px.
- **Code changes:** None. Only QA reports were added.

## Executive result

**Verdict: BLOCKED — TEST ENVIRONMENT UNAVAILABLE for complete production E2E.**

The public URL is reachable and the anonymous/public surface was exercised. The evaluation configuration explicitly enables `PUBLIC_DEMO_MODE`; the page discloses that provider listings/referrals are simulated. This environment therefore cannot demonstrate the requested real patient-to-provider-to-staff persisted workflow. No dedicated patient, provider, or staff test identities were supplied. The shared browser already had an authenticated Auth0 session; it was not treated as a test account, and no application data was submitted or changed.

| Result | Count |
|---|---:|
| Total tracked test cases | 29 |
| PASS | 12 |
| FAIL | 1 |
| BLOCKED | 12 |
| NOT TESTED | 4 |

`BLOCKED` and `NOT TESTED` are not counted as passes. See [ZENKAI_USER_JOURNEY_RESULTS.md](./ZENKAI_USER_JOURNEY_RESULTS.md) for per-case actions and outcomes.

## Verified observations

- The homepage loaded with the expected Zenkai title and evaluation/demo disclosure.
- `/health` returned HTTP 200 with `{"status":"ok","service":"zenkai"}`. This confirms the health route responds; it does not prove database health.
- `/runtime-config.js` disclosed a configured Auth0 domain/client/audience and `publicDemo: true`. Values are intentionally omitted from this report.
- `GET /demo/script` returned HTTP 200 with 12 scripted user messages. The script was fetched read-only; it was not executed.
- Direct anonymous GET requests to `/family/requests`, `/provider-applications/mine`, `/provider/referrals`, `/admin/access`, `/admin/provider-applications`, and `/admin/referrals` each returned HTTP 401 when sent without credentials.
- Provider and staff portal URLs showed secure sign-in gates before authentication.
- A click on provider sign-in reused the browser's pre-existing Auth0 session. The provider portal then displayed “Insufficient permissions” for that account. The account identity is omitted; it was not a designated test identity. No form was submitted.
- Initial homepage reload produced no page exceptions, failed requests, or HTTP error responses.
- No horizontal overflow was detected at any of the five tested viewport widths.
- Browser `localStorage` had no keys on the anonymous homepage. This is a point-in-time observation, not a complete token-storage audit.
- Auth0 popup interaction emitted Cross-Origin-Opener-Policy `window.closed` console warnings. The observed session reached the provider page, but the warnings need retesting with a controlled account/browser.
- Landing-page link inspection found only in-page navigation links; the data-use footer wording is not an actionable privacy/terms link, and no support/contact link was present.

## Automated checks run locally

| Command | Result |
|---|---|
| `cd frontend; npm test` | PASS — 9 tests |
| `cd frontend; npm run build` | PASS — TypeScript and Vite production build succeeded. Vite emitted an advisory that the 516.29 kB JS chunk exceeds 500 kB. |
| `cd backend; ..\\.venv\\Scripts\\python.exe -m pytest tests\\test_auth0_security.py tests\\test_provider_applications_api.py tests\\test_family_request_access_api.py tests\\test_verified_referrals_api.py tests\\test_operator_api.py -q` | PASS — 29 tests; one Starlette/httpx deprecation warning. |

The first backend pytest invocation from the repository root failed to import `app`; rerunning from the `backend` directory passed. This was a test invocation/cwd issue, not an application test failure. Lint, the full backend suite, external notifications, and a production build/deploy SHA check were not run as part of this manual QA.

## Important safety limits

- No registration, provider application, patient profile, care request, approval, rejection, or referral submission was performed.
- No real or synthetic user content was sent to the configured hosted AI provider. Running the scripted walkthrough would create a backend session and send messages for processing; this was avoided.
- No database contents were inspected. No email, SMS, or notification was sent.
- The browser's existing authenticated session was not logged out because it was not known to be a disposable test identity.
- No screenshot was captured from the authenticated page, to avoid retaining account-identifying information.

## Release blockers

1. Provide a staging deployment with production-like Auth0/RBAC configuration and demo mode disabled, plus a safe notification test sink.
2. Provide dedicated synthetic patient, provider, approved-provider, staff, and unprivileged accounts with documented intended permissions.
3. Verify Render's deployed commit SHA in the service dashboard; the public application does not expose it.
4. Provide an authorized read-only persistence verification method for test records.
5. Add accessible privacy/terms and support/contact links before collecting real care information.

