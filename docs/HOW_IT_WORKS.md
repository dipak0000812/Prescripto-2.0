# How Zenkai works

Zenkai uses Auth0 for sign-in, a PostgreSQL-backed FastAPI service for application data, and
React/Vite for the browser experience. Frontend routes and role-aware controls are for navigation
only; the backend validates Auth0 access tokens and enforces permissions and record ownership.

## Patient journey

1. A visitor can explore the care-intake experience and provider matches without signing in.
   Evaluation mode labels referral submissions as simulated and does not contact real providers.
2. A patient signs up or signs in with Auth0. The signup choice can assign only the `patient` role.
3. The patient profile is synchronized through `POST /account/sync` and can be created or edited
   through `GET/PUT /account/patient-profile`.
4. Verified provider match cards may expose a provider email link. It opens the patient's own
   email application; it does not create a Zenkai request or attach care details automatically.
5. A care request is associated with the signed-in subject. Production submissions require
   Auth0 authentication, phone verification, and explicit consent to share.
6. The patient chooses either:
   - **Send to provider**: `POST /sessions/{session_id}/confirm-referral` with
     `send_directly: true`. The selected provider must be active, verified, and linked to an
     approved provider application. The request becomes `pending_provider_response`, appears in
     that provider's authorized dashboard, and creates a provider notification.
   - **Staff coordination**: the same endpoint with `send_directly: false` (the compatibility
     default) places the request in `pending_operator_review`.
7. The patient can view their requests through `GET /family/requests`, review status changes, and
   withdraw eligible requests. The backend filters requests by the authenticated patient subject.
8. Provider decisions create an in-app notification for the patient and an email-outbox item when
   email notifications are enabled and configured.

## Provider journey

1. A provider signs up/signs in with Auth0. Public signup may assign only `provider_applicant`;
   it cannot grant provider, staff, or admin permissions.
2. The applicant submits an application through `POST /providers`. The application is stored with
   `pending_review` status and can be checked with `GET /providers/mine`.
3. An authorized staff member reviews applications through the provider-admin routes. Approval
   creates or activates a verified provider profile and updates the application status; a provider
   cannot approve their own application.
4. Provider dashboard access is derived from approved applications tied to the authenticated
   Auth0 subject. The provider can list and respond to only referrals assigned to one of their
   active, verified provider profiles through `GET /provider/referrals` and
   `POST /provider/referrals/{referral_id}/respond`.
5. Responses update the referral and notify the associated patient. A provider cannot access
   another provider's referrals by changing a frontend identifier.

## Staff and admin journey

- Staff/admin permissions are assigned manually in Auth0. Signup metadata and browser storage do
  not grant privileged permissions.
- Staff referral operations use the staff/referral APIs, including the operator referral queue and
  provider assignment/status actions.
- The admin dashboard and user lists are served by `GET /admin/dashboard` and `GET /admin/users`.
  These routes require `view:admin_dashboard` on a validated API token.
- Provider application approval/rejection routes require the corresponding backend management
  permission. The browser does not determine the reviewer's authority.

## Notifications and account data

- `GET /notifications` returns the signed-in user's notifications;
  `PATCH /notifications/{notification_id}/read` marks an owned notification read.
- `GET /notifications/stream` streams notification updates over SSE. The frontend reconnects and
  also polls as a fallback.
- Email is queued only when email notifications are enabled and deployment credentials/config are
  present. The background worker delivers pending outbox messages.
- User records, patient profiles, provider applications, referrals, and notifications are stored
  in the configured database. Patient profile fields use the application's existing encrypted
  storage helpers.

## Deployment modes

- **Evaluation**: set `ZENKAI_DEPLOYMENT_MODE=evaluation` and
  `PUBLIC_DEMO_MODE=true`. Synthetic provider matching may be enabled. Referral completion is
  explicitly simulated and must not be presented as a real provider contact or persisted care
  handoff.
- **Staging/production**: set the matching `ZENKAI_DEPLOYMENT_MODE` and
  `PUBLIC_DEMO_MODE=false`; configure PostgreSQL and apply Alembic migrations before serving
  traffic. Do not copy evaluation credentials or synthetic data into production.
- Auth0 dashboard setup, Post-Login Action deployment, origins, scopes, and role assignment are
  documented in [`AUTH0_SETUP.md`](./AUTH0_SETUP.md).

## Manual deployment checklist

- [ ] Create/configure the Auth0 SPA and API, enable RBAC and access-token permissions, and add
  the Post-Login Action to the Login flow.
- [ ] Add exact frontend origins to Auth0 callback, logout, and web-origin allowlists.
- [ ] Assign staff/admin permissions manually to vetted Auth0 accounts; do not expose these roles
  in signup.
- [ ] Set `ZENKAI_DEPLOYMENT_MODE`, `PUBLIC_DEMO_MODE`, `DATABASE_URL`, Auth0 domain/audience,
  CORS origins, and frontend Auth0 public configuration for the intended environment.
- [ ] Apply migrations (`alembic upgrade head`) and verify the backend health endpoint and database
  connectivity.
- [ ] Configure SMS verification for production referral submissions.
- [ ] Configure email delivery secrets and `ENABLE_EMAIL_NOTIFICATIONS` if transactional email is
  required. Keep secrets in the hosting provider's secret manager.
- [ ] Validate the staging site using separate synthetic accounts: two patients, two providers
  (one approved and one pending/rejected), and one manually assigned staff/admin account.

## Suggested acceptance test

1. Create/sign in as patient A and submit a phone-verified, consented request directly to approved
   provider A. Confirm it appears only in provider A's dashboard.
2. Sign in as patient B and verify patient A's request is unavailable.
3. Sign in as provider B and verify provider A's request is unavailable and cannot be accepted by
   guessing its reference.
4. Accept or reject provider A's request and verify patient A receives an in-app status
   notification.
5. Submit another request using staff coordination and verify it remains in the staff queue until
   authorized staff action.
6. Submit a provider application, verify the applicant cannot approve it, then approve it using a
   separately authorized staff/admin account.
7. Verify a patient and an applicant receive `403` for admin-only operations and a request without
   a valid token receives `401`.
8. In evaluation mode, submit a simulated referral and verify no real provider dashboard entry or
   transactional notification is created.
