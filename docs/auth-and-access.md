# Authentication and access boundary

## Family sessions

Family intake is guest-first. Creating a session issues a random,
session-specific HttpOnly cookie; only its SHA-256 hash and expiration are
stored in PostgreSQL. Session read/write, provider selection, contact
verification, and referral confirmation require that capability. The default
cookie lifetime is seven days; cookies are Secure in production and
SameSite=Lax. Serve the frontend and API on the same HTTPS site.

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

## Auth0 staff and provider permissions

The backend validates Auth0 RS256 access tokens against the configured issuer,
API audience, and JWKS. Configure an Auth0 API for Zenkai, enable RBAC and
permission claims, then assign only the required permissions:

- `submit:provider_application` — provider applicants
- `manage:providers` — staff who manually review and publish provider listings
- `manage:referrals` — staff who review and update referrals
- `read:operator` — staff who can access the separate operator session endpoint

Use separate Auth0 roles and grant least privilege:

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
web-origin URLs to the exact HTTPS site origin.

Provider applications are tied to the Auth0 `sub` claim. Applicants can view
only their own submissions. Only authorized reviewers can access registration
references and contact details. Approval requires written verification notes;
approval creates an active provider listing. Rejected and pending applications
are not eligible for matching.

Staff can take a verified listing offline with a recorded reason. Approval and
deactivation actions are retained in the provider audit table. The current
Staff Operations page can show provider-review and referral sections
independently; only an administrator role should combine both permissions.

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

## Development mode

When `APP_ENV` is `development` or `test` and Auth0 is not configured, staff
and applicant routes use a local-only development principal. This is for
loopback development and tests only. Production startup fails closed unless
Auth0, PostgreSQL, Alembic, local Ollama, Twilio Verify, the family-profile
encryption key, and transactional email are configured.
Never deploy with `APP_ENV=development`.

The seed provider catalogue is synthetic. It is loaded only outside production;
production matching excludes any record not manually verified and active.
