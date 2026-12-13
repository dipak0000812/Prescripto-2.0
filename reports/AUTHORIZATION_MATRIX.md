# Zenkai authorization matrix

Authorization is enforced by the backend from the Auth0 access token's
validated `sub` and `permissions` claim. Hiding a page or button is not an
authorization boundary.

## Auth0 configuration

The backend requires an RS256 access token with the configured issuer and API
audience. The tenant must enable RBAC and include permissions in access
tokens. The application does not infer a role from email, frontend state, or
development mode.

| Situation | Result |
|---|---|
| No bearer token on protected endpoint | 401 |
| Bearer token supplied while backend Auth0 domain/audience are unset | 503 |
| Invalid/expired token, wrong issuer, or wrong audience | 401 |
| Valid token without endpoint permission | 403 |
| Auth0 not configured in development/test | No local identity; protected endpoint still fails closed |
| Guest session cookie on a protected endpoint | Not authentication; 401 unless a separate bearer token is supplied |

## Current permissions and routes

| Account type | Permission | Current API capability |
|---|---|---|
| Family | `create:care_requests` | `POST /sessions/{session_id}/confirm-referral` in production non-demo mode, after required consent |
| Family | `read:own_care_requests` | `GET /family/requests` and `GET /family/requests/{reference_id}`; query is restricted to the token's `sub` |
| Family | `withdraw:own_care_requests` | `POST /family/requests/{reference_id}/withdraw`, only before provider handoff |
| Provider applicant | `submit:provider_application` | Submit an application and read only their own applications at `/provider-applications` |
| Provider reviewer | `manage:providers` | Review applications and manage provider listings under `/admin` |
| Referral coordinator | `manage:referrals` | Read/update the existing admin referral queue and its events under `/admin/referrals` |
| Operator | `read:operator` | Read the separate operator session view, including its transcript |
| Provider account | `read:provider_referrals` | Planned only; no provider referral inbox endpoint |
| Provider account | `respond:provider_referrals` | Planned only; no provider response endpoint |

The family request API uses the existing `referrals` table; it does not add a
second request model. A request is associated with the authenticated Auth0
`sub` only when the family explicitly confirms provider-sharing consent in
production non-demo mode. Local development and public demo confirmation
remain simulated and ownerless.
Existing guest-created records are left with a null owner and are never
automatically claimed by a newly signed-in account. A guest intake becomes
owned only through a new explicit consented submission after sign-in; there is
no flow to claim an already-submitted unowned record.

Family request responses contain the request reference, preferred provider
identifier, status, and timestamps; they do not return chat messages or
transcripts. Family withdrawals are permitted while the request is
`pending_operator_review` or `contacted_provider`. After `submitted_to_provider`,
self-service withdrawal returns 409 because information may already have been
shared.

## Least-privilege role suggestions

| Auth0 role | Assign |
|---|---|
| Family | The three family permissions above |
| Provider applicant | `submit:provider_application` |
| Provider reviewer | `manage:providers` |
| Referral coordinator | `manage:referrals` |
| Operator | `read:operator` only when operationally required |
| Zenkai administrator | Only the reviewer permissions required for the specific job |

Do not treat a provider applicant as an approved provider. Provider
applications are bound to their applicant's `sub`, but approved provider
profiles are not yet bound to provider login identities. Provider referral
access isolation cannot be exercised until the provider referral endpoints
and profile linking are implemented.

## Guests and demo mode

The family intake session uses a separate random, HttpOnly session capability.
It allows guest chat, matching, and provider selection, but never grants
staff/provider API permissions. In public demo mode and local development,
referral confirmation remains simulated and does not create a real or
account-owned request. Production non-demo request submission requires Auth0
family permission.
