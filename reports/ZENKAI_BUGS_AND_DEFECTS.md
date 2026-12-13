# Zenkai Bugs and Defects

- **Run date:** 2026-12-13
- **Environment:** https://zenkai-evaluation.onrender.com/ (Render evaluation/demo deployment)
- **Code changes:** None.

## Confirmed defects

### QA-001 — No actionable privacy/terms or support/contact links

- **Severity:** Medium
- **Status:** Confirmed on the tested landing page
- **Role:** Guest
- **Preconditions:** Open the public homepage.
- **Steps to reproduce:**
  1. Open https://zenkai-evaluation.onrender.com/.
  2. Inspect the footer and all rendered links.
  3. Look for privacy policy, terms, and contact/support actions.
- **Expected:** Users can open the applicable privacy/data-use and terms information and find a support/contact route before entering potentially sensitive care information.
- **Actual:** The footer displays “Review the data-use notice” as plain text; the rendered links are only in-page navigation. No privacy/terms destination or support/contact link is exposed. Runtime configuration also has no contact phone value.
- **Evidence:** Read-only browser link inventory and landing-page snapshot; no account or personal data included.
- **Impact:** A visitor cannot readily review formal data-use/terms information or find support from the public landing page. This is a production-readiness issue, especially before collecting health-related information.
- **Recommended follow-up:** Product owner to provide approved privacy, terms, and support destinations, then add accessible links. Not changed during this initial QA run.

## Blockers / concerns (not confirmed application defects)

### QA-BLOCK-001 — The tested deployment is demo-only

- **Severity:** Release blocker
- **Status:** Confirmed environment limitation
- **Evidence:** `render.yaml` identifies the service as an evaluation deployment and configures `PUBLIC_DEMO_MODE=true`; live `/runtime-config.js` also reports `publicDemo: true`. The live site labels listings/referrals as simulated.
- **Impact:** This environment cannot prove real persisted patient requests, provider inbox delivery, or staff coordination. It must not be presented as evidence that production workflows are working.
- **Follow-up:** Run the full role journeys in a separate production-like staging environment with demo mode disabled and safe test integrations.

### QA-BLOCK-002 — Provider self-service permission mapping not verified

- **Severity:** High-priority verification blocker (not a confirmed defect)
- **Status:** Blocked pending a dedicated provider applicant identity
- **Steps observed:** From the provider portal, the secure sign-in action reused an already-authenticated browser session. The portal then showed “Insufficient permissions” and a 403 resource error. No provider form was submitted.
- **Expected for this test:** A dedicated account intended to apply as a provider should be able to access the application flow; an account without provider permissions should remain denied.
- **Actual:** The existing browser identity was not a known test applicant and lacked the necessary permission. The API requires `submit:provider_application`; whether Auth0 grants it to new provider applicants was not verifiable here.
- **Impact:** Provider registration cannot be marked PASS. Do not weaken backend permission checks to work around this result.
- **Follow-up:** Verify Auth0 permission/role assignment with a dedicated provider applicant account and confirm an unprivileged account remains denied.

### QA-BLOCK-003 — Auth0 popup policy warnings need controlled retest

- **Severity:** Low / unconfirmed
- **Status:** Observed; user impact not established
- **Actual:** Cross-Origin-Opener-Policy console warnings referenced `window.closed` during the popup/session interaction. The page subsequently rendered the provider account view, but no controlled fresh login was performed.
- **Follow-up:** Retest on a clean browser profile with an authorized synthetic account and inspect the Auth0 callback and popup outcome. Do not infer a login failure from the warnings alone.

## No other defects confirmed

Patient/provider/staff authorization, ownership boundaries, notifications, and real referral persistence could not be fully exercised without authorized role accounts and a non-demo staging environment. Anonymous requests to six protected GET endpoints returned the expected HTTP 401; that limited check is not a substitute for the full role matrix.

