# Auth0 setup guide

This guide covers the local Zenkai application configuration. It does not
change the production Auth0 tenant or configure any secrets. A tenant
administrator must perform the Auth0 dashboard steps.

## 1. Create the Zenkai API

In the Auth0 dashboard, open **Applications → APIs** and create an API:

- Name: `Zenkai API`
- Identifier: choose one URI and use that exact value as the audience
- Signing algorithm: `RS256`

In the API settings, enable RBAC and **Add Permissions in the Access Token**.
Create these permissions if they are not already present (they are permission
names consumed by the application; do not assume they exist in your tenant):

```text
create:care_requests
read:own_care_requests
withdraw:own_care_requests
submit:provider_application
manage:providers
manage:referrals
read:operator
```

Do not create or assign `read:provider_referrals` and
`respond:provider_referrals` yet. They are planned permission names only; no
provider referral inbox or response endpoint currently consumes them.

## 2. Create the browser application

Create an Auth0 **Single Page Application** for Zenkai. Record its domain and
client ID. Do not create or use a client secret in the browser.

For local Vite development, add the origin(s) actually used by the developer
to the SPA's:

- Allowed Callback URLs
- Allowed Logout URLs
- Allowed Web Origins

Typical local origins are `http://localhost:5173` and
`http://127.0.0.1:5173`. The Zenkai app redirects back to the current
`window.location.origin`. For a hosted service, register its exact HTTPS
origin instead; do not use a wildcard.

The backend's CORS allow-list must also include the frontend origin if the
frontend and API are on different origins. The checked-in default is for
local Vite development.

## 3. Create least-privilege roles

Create roles and assign only the listed permissions:

| Role | Permissions |
|---|---|
| Family | `create:care_requests`, `read:own_care_requests`, `withdraw:own_care_requests` |
| Provider applicant | `submit:provider_application` |
| Provider reviewer | `manage:providers` |
| Referral coordinator | `manage:referrals` |
| Operator | `read:operator` only when transcript access is required |
| Zenkai administrator | The specific reviewer permissions required for the job |

Use separate synthetic accounts for family, provider-applicant, provider
reviewer, referral coordinator, and operator testing. Do not give staff
permissions to ordinary family or provider-applicant accounts. A submitted
provider application is not itself an approved provider profile.

The current application stores provider-applicant ownership using Auth0 `sub`.
It does not yet link an approved provider profile to an Auth0 provider
identity, and no provider referral inbox exists.

## 4. Set local application environment variables

Copy `.env.example` to a local `.env` only if needed, keep the populated file
out of source control, and set:

```text
AUTH0_DOMAIN=<tenant domain>
AUTH0_AUDIENCE=<the exact API identifier>
VITE_AUTH0_DOMAIN=<the same tenant domain>
VITE_AUTH0_CLIENT_ID=<the SPA client ID>
VITE_AUTH0_AUDIENCE=<the exact API identifier>
```

`AUTH0_DOMAIN` accepts the tenant hostname with or without `https://`.
`AUTH0_AUDIENCE` and `VITE_AUTH0_AUDIENCE` must be identical to the API
identifier. The `VITE_` values are public browser configuration; they are not
secrets. Never place a client secret, API secret, or private key in a `VITE_`
variable, source code, or chat.

The new family ownership column is part of the Alembic migration chain. Apply
the migrations to the intended local database with the repository's normal
startup/migration process (`USE_ALEMBIC=true`); do not point local tests at a
production database.

## 5. Verify safely

1. Sign in with each synthetic account and inspect its access token locally.
   Confirm it has the expected `sub`, API audience, issuer, and `permissions`
   claim. Do not paste tokens into chat, tickets, or logs.
2. With no Auth0 settings and no bearer token, a protected endpoint returns
   401. With a bearer token but no Auth0 verifier configuration, it returns
   503. With a valid identity but missing permission, it returns 403.
3. In production non-demo mode, confirm a family can submit only after
   granting `create:care_requests`. Family request reads and withdrawals
   require their separate permissions and are scoped by that account's `sub`.
   In local development and public demo mode, confirmation is intentionally
   simulated and does not create an account-owned request.
4. Confirm a family cannot access admin endpoints. Confirm a reviewer can
   access only the sections matching assigned permissions.
5. Test guest intake separately. Public demo mode stays guest-accessible and
   simulated; it does not create an account-owned request.

The local application does not create Auth0 users, roles, permissions, or
tenant settings. If a dashboard option or claim is missing, ask the tenant
administrator to configure it; do not weaken backend authorization as a
workaround.
