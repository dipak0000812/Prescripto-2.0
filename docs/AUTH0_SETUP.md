# Auth0 setup

This application uses Auth0 as its identity provider. The API verifies RS256 access tokens,
issuer, audience, expiry, and signed role/permission claims. Frontend route checks improve the
user experience; backend permission checks remain authoritative.

## 1. Create the SPA and API

1. In **Applications → Applications**, create a **Single Page Application** for Zenkai.
2. In **Applications → APIs**, create or select the Zenkai API. Use its **Identifier** as
   `AUTH0_AUDIENCE` and `VITE_AUTH0_AUDIENCE`.
3. Configure the API signing algorithm as **RS256**.
4. Enable **RBAC** and **Add Permissions in the Access Token** on the API.
5. Add these API permissions (scopes):

   ```text
   create:care_requests
   read:own_care_requests
   withdraw:own_care_requests
   submit:provider_application
   read:provider_referrals
   respond:provider_referrals
   read:operator
   manage:providers
   manage:referrals
   view:admin_dashboard
   read:notifications
   ```

The backend maps the safe `patient` and `provider_applicant` roles to their permissions in
`backend/app/security/auth0.py`. A provider role is derived from a server-side approved provider
application. Do not assign privileged roles from signup metadata.

## 2. Configure Auth0 roles

Create these dashboard-managed roles:

- **Staff**: assign only the specific operations permissions required by that staff member.
  `read:operator`, `manage:providers`, and `manage:referrals` are distinct capabilities.
- **Admin**: assign `view:admin_dashboard` and the management permissions the administrator
  requires.

Assign staff/admin roles manually in the Auth0 Dashboard to vetted accounts. Never add a
staff/admin option to the public signup UI or Action. The Post-Login Action below accepts only
`patient` and `provider_applicant`.

## 3. Add the Post-Login Action

1. Go to **Actions → Library → Build Custom**.
2. Name it **Zenkai safe signup roles**, choose **Login / Post Login**, and create it.
3. Copy the complete contents of [`auth0-action.js`](./auth0-action.js) into the Action editor.
4. Save, deploy, then open **Actions → Flows → Login**.
5. Drag the Action into the **Login** flow and select **Apply**.
6. Test a new patient signup and a new provider signup. The access token should contain
   `https://zenkai.care/roles` with only the corresponding safe role. Provider approval is
   determined by the backend, not by this claim.

The signup choice is passed as `zenkai_signup_role` on the Auth0 redirect. It is intentionally
limited to patient and provider-applicant roles; possession of either role does not grant staff
or admin permissions.

## 4. Configure application URLs and credentials

The SPA uses the site origin as `redirect_uri` and logout `returnTo`. In the SPA's **Settings**
page, add each deployed origin to all three fields:

- **Allowed Callback URLs**
- **Allowed Logout URLs**
- **Allowed Web Origins**

Include local origins during development:

```text
http://localhost:5173
http://127.0.0.1:5173
```

For the evaluation deployment, add:

```text
https://zenkai-evaluation.onrender.com
```

Also add the exact HTTPS origin of each staging and production frontend. Do not add a wildcard
origin. The Render evaluation URL is a demo deployment, not proof that production has been
configured.

Set the following environment values in the frontend/server deployment configuration:

```text
AUTH0_DOMAIN=<tenant domain>
AUTH0_AUDIENCE=<API identifier>
VITE_AUTH0_DOMAIN=<tenant domain>
VITE_AUTH0_CLIENT_ID=<SPA client ID>
VITE_AUTH0_AUDIENCE=<API identifier>
```

The SPA client ID, domain, and API audience are public configuration values. Do not put an
Auth0 client secret in the frontend.

## 5. Refresh token settings

In the SPA's Auth0 settings, enable refresh-token rotation and configure an absolute lifetime
appropriate for the product. The frontend uses the Auth0 React SDK with `useRefreshTokens` and
`cacheLocation="localstorage"` to meet the persistent-session requirement.

**Storage tradeoff:** the Auth0 SDK's local-storage cache contains tokens and is readable by
same-origin JavaScript. Keep the SPA free of third-party scripts, deploy a restrictive Content
Security Policy, prevent XSS, rotate refresh tokens, and use short access-token lifetimes. Do not
add application-managed token storage or authentication flags. For deployments that prioritize
the stronger XSS boundary over browser-restart persistence, change to an in-memory cache only
after a product decision.

## 6. Deployment mode

Set `ZENKAI_DEPLOYMENT_MODE=evaluation` and `PUBLIC_DEMO_MODE=true` only on the evaluation
deployment. Set `ZENKAI_DEPLOYMENT_MODE=staging` or `production` with `PUBLIC_DEMO_MODE=false`
for real deployments. Production-like modes require PostgreSQL and Alembic migrations; the
evaluation mode remains explicitly simulated.
