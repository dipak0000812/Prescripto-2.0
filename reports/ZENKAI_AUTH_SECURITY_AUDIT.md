# Zenkai Authentication Security Audit

Audit date: 2026-12-13

## Summary

The frontend now takes identity exclusively from the Auth0 React SDK. Auth0
tokens use the SDK's in-memory cache; local browser state cannot restore an
authenticated identity. Protected API requests require an acquired Bearer
token, while the existing public demo referral confirmation remains an
explicitly anonymous, simulated flow.

The backend's JWT validation, permission checks, family ownership filters, and
provider organization filters were inspected and retained. Two authorization
issues were repaired: production session cookies now normalize `APP_ENV`
before setting `Secure`, and provider applicants cannot approve their own
applications.

The working tree already had uncommitted changes in `frontend/src/App.tsx` and
`frontend/src/auth.tsx` before this task. Those changes had removed the active
localStorage authentication fallback and moved `useAuth0()` under
`Auth0Provider`; they were preserved and completed. No commit or push was made.

## Findings

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🟡 MEDIUM | `backend/app/security/session_access.py` | 46 | `Secure` depended on an exact environment string although production validation normalizes case and whitespace. | 8/10 |
| 2 | 🟡 MEDIUM | `backend/app/api/providers.py` | 192-196 | An account with provider-review permission could approve its own application. | 9/10 |

## Original problems and root causes

- The checked-in auth implementation persisted an `authenticated` flag and
  username in `localStorage` and could reconstruct a signed-in UI without an
  Auth0 session. The in-progress working-tree change had removed that active
  path, but an unused `restoreAuthState()` localStorage reader remained in
  `frontend/src/api.ts`; it has now been deleted.
- The previous Auth0 branch called `useAuth0()` outside an `Auth0Provider`.
  The existing uncommitted edit had already corrected the provider nesting;
  the final implementation retains the SDK-backed `AuthContent`.
- Protected API wrappers silently sent requests without an Authorization
  header when token acquisition returned `null` or no callback was supplied.
  That obscured token failures and made accidental anonymous calls easy.
- `App.tsx` manually cleared OAuth callback query parameters and had duplicate
  session-bootstrap effects. Auth0 owns callback processing; the duplicate
  bootstrap could start more than one guest session.
- The backend used an exact `"production"` comparison for a cookie flag even
  though production configuration accepts normalized values.
- Provider approval relied on permission checks but did not separately prevent
  a reviewer from approving their own application.

## Files changed

- `frontend/src/auth.tsx`
- `frontend/src/api.ts`
- `frontend/src/App.tsx`
- `frontend/src/LandingPage.tsx`
- `frontend/src/PortalPages.tsx`
- `frontend/tests/runtime-config-order.test.js`
- `backend/app/security/session_access.py`
- `backend/app/api/providers.py`
- `backend/tests/test_auth0_security.py`
- `backend/tests/test_provider_applications_api.py`
- `backend/tests/test_marketplace_notifications_api.py`
- `docs/auth-and-access.md`

## Auth0 architecture after repair

- `AuthProvider` wraps the application in `Auth0Provider` only when domain,
  client ID, and audience are configured. `AuthContent` is beneath that
  provider and reads `isAuthenticated`, `isLoading`, and `user` from
  `useAuth0()`.
- Auth0 is the only authentication authority. The unconfigured context has
  `authenticated: false`, no username, and no access token.
- `getAccessTokenSilently()` requests a token for the configured audience;
  token acquisition errors and missing tokens are surfaced rather than
  converted to an anonymous request.
- `cacheLocation="memory"` prevents the application from persisting access or
  refresh tokens in localStorage. Auth0 handles its OAuth callback and session
  check. Redirect login carries the current in-app return path in Auth0
  `appState`; the app synchronizes the restored portal/workspace after Auth0
  completes the callback. Provider/staff sign-in uses a popup to retain the
  selected portal.
- Protected frontend API methods require a token callback in their TypeScript
  signatures. The shared request helper strips any caller-supplied
  Authorization header and sets `Authorization: Bearer ...` only from the
  Auth0 token callback. Missing callbacks/tokens fail before `fetch`.
- The provider, staff, and care workspace selection is represented in the URL
  so a refresh returns to the selected application area. The care workspace
  starts a fresh guest intake session after refresh; it does not persist or
  restore a guest session ID as authentication.
- Sign-out controls are available on the landing, care, provider, and staff
  views. Auth0 logout returns to the application origin; a full page
  initialization clears stale React UI state.

## Session restoration and demo mode

- Authenticated session restoration is delegated to the Auth0 SDK's supported
  session check and token management. The application stores no authentication
  flags, usernames, access tokens, refresh tokens, or credentials in browser
  storage.
- Guest intake remains available through the existing random, session-scoped
  HttpOnly cookie. The cookie remains separate from Auth0 identity and does
  not grant staff, provider, or account-level API access.
- When Auth0 is unconfigured, public browsing and the configured demo
  experience remain available, but no patient/provider/admin identity is
  created. Provider and staff pages show a configuration/sign-in prompt;
  protected API methods fail without a token.
- Only `confirmReferral()` can opt into an anonymous request, and the caller
  passes that option only when family Auth0 is not required (local
  development/public demo). The backend marks demo and non-production
  confirmations simulated; the public demo hides the direct-to-provider
  operation and labels simulated referrals. Admin/provider APIs remain
  protected by backend permissions.

## Backend security findings

- `backend/app/security/auth0.py` validates RS256 JWTs using the configured
  JWKS, issuer, and audience. PyJWT's default expiration verification remains
  enabled. The authenticated principal is identified by the validated `sub`;
  permission claims are type-checked and required by backend dependencies.
- Family care-request listing, reading, and withdrawal filter on the validated
  Auth0 subject. Production referral creation requires `create:care_requests`
  and records that subject.
- Provider referral access is limited to applications linked to the validated
  provider subject, approved applications, active verified profiles, and
  referrals assigned to those profiles with consent and contact verification.
- Staff/admin endpoints require their server-side permission dependencies.
  Provider application approval/rejection and staff referral operations were
  not weakened. Approval now additionally rejects a reviewer whose subject
  matches the applicant.
- Session access remains based on its separate per-session random token,
  SHA-256 hash, expiry, HttpOnly cookie, and scoped cookie path. The `Secure`
  flag now normalizes the environment value before checking production.

## Test commands and actual results

- `npm ci` — passed; installed the locked frontend dependencies. No dependency
  manifest was changed.
- `npm run build` — passed (`tsc -b` and Vite production build). Vite emitted
  its existing-style advisory that the minified JavaScript chunk is about
  516 kB, above its 500 kB warning threshold.
- `npm test` — passed, 9 tests.
- `npm run lint` — passed.
- `python -m pytest tests\test_auth0_security.py tests\test_provider_applications_api.py tests\test_family_request_access_api.py tests\test_verified_referrals_api.py -q`
  — passed, 27 tests.
- `python -m pytest --ignore=tests\test_telephony_pipeline.py -q` — passed,
  223 tests.
- `python -m ruff check app\api\providers.py app\security\session_access.py tests\test_auth0_security.py tests\test_provider_applications_api.py tests\test_marketplace_notifications_api.py`
  — passed.
- `git diff --check` — passed after the final code and report changes.
- A complete `python -m pytest -q` collection was attempted but is blocked by
  the optional telephony test importing `loguru`, which is not installed in
  this environment. The optional telephony dependency was not added or
  installed for this auth task.

## Verified and tested

- Frontend build, TypeScript checking, frontend tests, and frontend lint.
- No application use of localStorage auth flags or `restoreAuthState`.
- Protected API calls fail before fetch when no Auth0 token is available;
  Bearer headers use the acquired token.
- Secure session-cookie flag for `"production"`, `"Production"`, and
  whitespace-padded production values.
- Provider self-approval is rejected; an independent reviewer can approve;
  a user without reviewer permissions cannot approve.
- Existing backend tests for Auth0 validation, family ownership, provider
  referral authorization, and API permission checks.

## Implemented but not externally tested

- Real Auth0 login/signup, callback processing, silent session restoration,
  token renewal/expiry, and logout against a configured Auth0 tenant.
- Browser-specific session restoration behavior across browsers and privacy
  settings.
- End-to-end user journeys with live Auth0 users and assigned permissions.

## Not implemented or blocked

- No Auth0 tenant, production secrets, authorized synthetic users, live Render
  deployment, or deployment verification were available. The live application
  is therefore **not claimed to be fixed**.
- Twilio, production PostgreSQL, notification delivery, and provider email
  behavior were not exercised against external services.
- The complete backend suite remains blocked by the missing optional
  telephony dependency described above; all other 223 backend tests passed.
- Guest intake conversation state is not restored after a page refresh; the
  application returns to the care workspace and starts a fresh session.

## Deployment instructions

1. Configure the Auth0 API for the backend with RS256, the exact API audience,
   RBAC enabled, and permission claims included in access tokens.
2. Configure the Auth0 SPA with the exact deployed HTTPS origin in its allowed
   callback, logout, and web-origin lists. Assign least-privilege permissions
   to real user roles; do not grant reviewer permissions to patient/provider
   accounts.
3. Set server `AUTH0_DOMAIN` and `AUTH0_AUDIENCE`, and frontend
   `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID`, and `VITE_AUTH0_AUDIENCE`.
   The frontend and backend audience values must match. Do not expose an
   Auth0 client secret to the frontend.
4. Deploy the frontend and backend changes together over HTTPS, with
   `PUBLIC_DEMO_MODE=false` for production workflows. Keep `publicDemo` enabled
   only for an intentionally simulated demo deployment.
5. After deployment, smoke-test callback and logout URLs, valid and expired
   tokens, patient ownership, provider referral isolation, unauthorized staff
   requests, and independent reviewer approval. Verify the deployed service
   before describing it as fixed.
