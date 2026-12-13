# Authentication and access boundary

## Browser authentication

The frontend uses `Auth0Provider` and the Auth0 React SDK as its only identity
source. The SDK restores an existing Auth0 session and handles OAuth callbacks;
the application keeps its token cache in memory and does not restore an
authenticated flag, username, access token, or refresh token from browser
storage. Protected API calls acquire an Auth0 access token for the configured
audience and fail before sending the request if no token is available. The
care workspace and provider/staff portal selection is kept in the URL so the
application returns to the selected area after refresh without persisting
identity or credentials. Refreshing care intake starts a new guest session;
account-owned requests are loaded again from the Auth0-protected API.

## Family sessions and care requests

Family intake is guest-first. Creating a session issues a random,
session-specific HttpOnly cookie; only its SHA-256 hash and expiration are
stored in PostgreSQL. Session read/write, provider selection, contact
verification, and referral confirmation require that capability. The default
cookie lifetime is seven days; cookies are Secure in production and
SameSite=Lax. Serve the frontend and API on the same HTTPS site.

Guest intake and provider matching remain available without Auth0. In
production non-demo mode, submitting a provider-sharing confirmation also
requires an Auth0 account with `create:care_requests`; the resulting request
is owned by the immutable Auth0 `sub`. Local development and public demo
confirmations remain simulated. A separate `/family/requests` API uses
`read:own_care_requests` for listing/details and `withdraw:own_care_requests`
for withdrawal. These routes always filter by the authenticated subject; a
different family receives no record. The family API returns request metadata,
not chat messages or transcripts.

Existing guest-created referral records are not backfilled to an Auth0
account. The migration leaves their owner field empty, and they are not visible
through the authenticated family request API. A family may start intake as a
guest, then sign in and explicitly confirm sharing to create an owned request;
login alone never associates or exposes a guest record. There is no flow to
claim an already-submitted unowned request. Public demo mode keeps guest
confirmation simulated and creates no account-owned request. Families can
withdraw a request before provider handoff;
withdrawal is recorded in the referral event history. After provider handoff,
the API rejects self-service withdrawal because a provider may already have
received information.

Production referral submission requires consent to store and contact, an
explicit provider-specific sharing consent, and phone verification. SMS codes
are sent and checked by Twilio Verify. Phone verification establishes control
of a number only; it is not identity or legal-authority verification.

Expired sessions are deleted by the production retention worker after
`TRANSCRIPT_RETENTION_DAYS` (default seven days). Sessions with open referrals
are retained until the referral is closed, then are eligible for the next daily
cleanup run. Child transcripts, intake records, matches, referrals, and audit
events are deleted with the session.

Families may separately opt in to a reusable care profile after verifying
their Indian mobile number. It is encrypted with
`FAMILY_PROFILE_ENCRYPTION_KEY`, indexed using a keyed phone-number digest, and
expires after 90 days. The saved profile omits the conversation transcript,
recipient name, free-text care notes, safety notes, and all prior consent
choices. It retains only matching details and the caller's name, phone, and
relationship. One reusable profile is retained per mobile number; saving again
replaces it and refreshes the 90-day expiry. Returning families must verify by
SMS again; Zenkai creates a
fresh session, asks for fresh consent, and requires a new provider-sharing
consent and phone verification for any referral. A verified family can delete
the saved profile from the resume flow. Losing the encryption key makes
existing saved profiles unreadable; rotate it only after deleting or migrating
those profiles.

## Auth0 roles and permissions

The backend validates Auth0 RS256 access tokens against the configured issuer,
API audience, and JWKS. Protected endpoints fail closed: missing credentials
return 401, an unconfigured Auth0 verifier with a supplied bearer token returns
503, invalid tokens return 401, and valid tokens without the required
permission return 403. Development and test modes do not create a privileged
local identity. Guest-session cookies do not authenticate staff, provider, or
family-account endpoints.

Configure an Auth0 API for Zenkai, enable RBAC and the setting that adds
permissions to access tokens, then create and assign only the required
permissions:

- `create:care_requests` — family submits a consented, account-owned request
- `read:own_care_requests` — family reads requests belonging to its Auth0 `sub`
- `withdraw:own_care_requests` — family withdraws before provider handoff
- `submit:provider_application` — provider applicants
- `manage:providers` — staff who manually review and publish provider listings
- `manage:referrals` — staff who review and update referrals
- `read:operator` — staff who can access the separate operator session endpoint
- `read:provider_referrals` — approved providers read referrals assigned to their own profile
- `respond:provider_referrals` — approved providers accept or decline their own referrals

Create these permissions in the Auth0 API before enabling the provider inbox.
The backend still requires each provider's Auth0 `sub` to match an approved
provider application linked to an active, verified provider profile.

Use separate Auth0 roles and grant least privilege:

- Family: `create:care_requests`, `read:own_care_requests`, and
  `withdraw:own_care_requests`
- Provider applicant: `submit:provider_application`
- Approved provider: `submit:provider_application`, `read:provider_referrals`,
  and `respond:provider_referrals`
- Provider reviewer: `manage:providers`
- Referral coordinator: `manage:referrals`
- Zenkai administrator: both permissions, and `read:operator` only if transcript
  access is genuinely required

The Staff Operations page shows only the sections allowed by the caller's
permission claims, and the backend independently checks each API permission.
Create users and assign Auth0 roles in the Auth0 dashboard; Zenkai does not
provide an in-app identity or role-management API. There is no separate
administrator profile table.

Set server environment values `AUTH0_DOMAIN` and `AUTH0_AUDIENCE`. The frontend
also needs the public Auth0 SPA settings `VITE_AUTH0_DOMAIN`,
`VITE_AUTH0_CLIENT_ID`, and `VITE_AUTH0_AUDIENCE`. Do not put client secrets in
the frontend or source control. Configure the Auth0 SPA callback, logout, and
web-origin URLs to the exact HTTPS site origin. Locally, use the frontend
origin `http://localhost:5173` for those SPA URLs; use the actual deployed
origin in production. Set `AUTH0_DOMAIN` to the tenant domain (with or without
the `https://` prefix) and set `AUTH0_AUDIENCE` and `VITE_AUTH0_AUDIENCE` to
the exact same API identifier. `VITE_AUTH0_DOMAIN` and
`VITE_AUTH0_CLIENT_ID` are the SPA's public domain and client ID. The
`VITE_AUTH0_*` values are public configuration, not secrets; never expose an
Auth0 client secret or commit a populated environment file.

Configure a **Single Page Application** for the browser and an Auth0 API for
the backend. In the API settings, enable RBAC and permission claims. Set the
SPA callback URL, logout URL, and web origin explicitly. Assign
roles/permissions to synthetic test users from the Auth0 dashboard; do not
grant reviewer permissions to family or provider accounts. No new permissions
beyond the names listed above should be assumed to exist in a tenant until an
administrator creates them.

Provider applications are tied to the Auth0 `sub` claim. Applicants can view
only their own submissions. Only authorized reviewers can access registration
references and contact details. Approval requires written verification notes;
approval creates an active provider listing outside public demo mode. A provider
can access only referrals assigned to its linked profile, and only after the
family has consented and the contact phone is verified. Public demo approvals
remain synthetic and cannot receive real provider referrals. Rejected and
pending applications are not eligible for matching or referral assignment.

Staff can take a verified listing offline with a recorded reason. Approval and
deactivation actions are retained in the provider audit table. The current
Staff Operations page can show provider-review and referral sections
independently; only an administrator role should combine both permissions.
Referral handoff is an in-app inbox action; providers must refresh manually.
It does not send an email, push notification, or phone call.

## Transactional email

Production requires `ENABLE_EMAIL_NOTIFICATIONS=true`, `RESEND_API_KEY`,
`EMAIL_FROM_ADDRESS`, and `STAFF_NOTIFICATION_EMAIL`. Verify the sender address
or domain with Resend before launch. The database outbox sends provider
application receipt/decision messages and staff alerts for new applications
and consented referrals. Referral email alerts contain only a reference ID and
direct staff to the authenticated portal; they contain no family contact or
clinical details. Delivery failures are retried up to five times; terminal
failures remain in `notification_outbox` for up to 30 days for operational
review. The free Resend tier is an
external provider constraint; check its current limits before launch.

## Development and test mode

When Auth0 is not configured, the browser shows no authenticated identity.
Staff, provider, and non-demo care-request endpoints require a valid Auth0
access token and fail closed in every environment. Public demo mode is the
only exception for guest-family request confirmation; it records only a
simulated result and does not create an account-owned referral. Production
startup also requires PostgreSQL, Alembic, local Ollama, Twilio Verify, the
family-profile encryption key, and transactional email to be configured.

The seed provider catalogue is synthetic. It is loaded only outside production;
production matching excludes any record not manually verified and active.
